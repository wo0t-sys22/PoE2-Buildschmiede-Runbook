"""Responsive native cards for the gear and gems of a published build stage."""

from dataclasses import replace
import re
import tkinter as tk
from urllib.parse import urlsplit
import webbrowser

from poe2_build_art import build_icon, gem_icon, item_art_ref
from poe2_build_items import item_card, item_rarity, rarity_color, render_item_card
from poe2_build_loadout import CHARM_SLOTS, GemGroup, resolve_asset, slot_label
from poe2_language import display_label
from poe2_lexicon import GERMAN_ITEM_TYPES
from poe2_overlay_theme_art import BUILD_TOPIC_ACCENTS, mix_color
from poe2_website_content import localized_text


SKILL_COLOR = BUILD_TOPIC_ACCENTS["gem"]
SUPPORT_COLOR = "#c5d9c9"

# Equipment in half-slot cells (row, column, rows, columns), arranged as on the in-game equipment screen.
GEAR_DOLL = {
    "main": (0, 0, 4, 2), "helm": (0, 3, 2, 2), "off": (0, 6, 4, 2),
    "amulet": (2, 5, 1, 1), "body": (2, 3, 3, 2), "ring1": (3, 2, 1, 1), "ring2": (3, 5, 1, 1),
    "gloves": (4, 0, 2, 2), "belt": (5, 3, 1, 2), "boots": (4, 6, 2, 2),
}
# A narrow HUD moves the jewellery below the body, as the narrow build editor does.
NARROW_GEAR_DOLL = {
    "main": (0, 0, 4, 2), "helm": (0, 2, 2, 2), "off": (0, 4, 4, 2),
    "body": (2, 2, 3, 2), "gloves": (4, 0, 2, 2), "belt": (5, 2, 1, 2), "boots": (4, 4, 2, 2),
    "ring1": (6, 0, 1, 2), "amulet": (6, 2, 1, 2), "ring2": (6, 4, 1, 2),
}
# The vertical HUD is wide and low, so its doll lies on its side: one strip four half slots high.
FLAT_GEAR_DOLL = {
    "main": (0, 0, 4, 2), "helm": (0, 2, 2, 2), "gloves": (2, 2, 2, 2), "body": (0, 4, 3, 2), "belt": (3, 4, 1, 2),
    "boots": (0, 6, 2, 2), "amulet": (2, 6.5, 1, 1), "ring1": (3, 6, 1, 1), "ring2": (3, 7, 1, 1),
    "off": (0, 8, 4, 2),
}
FLAT_FLASK_COLUMN = 10.5
NARROW_GEAR_WIDTH = 360  # points at 100 % text size; narrower content uses the narrow doll
FLAT_GEAR_WIDTH = 600  # points at 100 % text size; a vertical HUD at least this wide lays the doll flat
GEAR_CELL_LIMIT = 58  # points per half slot, so wide desktop windows keep a compact doll
FLAT_GEAR_CELL_LIMIT = 44
FLAT_GEAR_SHARE = .62  # of the width; the slot caption and the item details take the rest beside the doll
GEAR_POSITIONS = {"life": ("flask1", "lifeFlask"), "mana": ("flask2", "manaFlask")}
GEAR_SILHOUETTES = {"main": "weapon", "off": "shield", "helm": "helmet", "body": "body_armour", "gloves": "gloves",
                    "amulet": "amulet", "belt": "belt", "boots": "boots", "ring1": "ring_left", "ring2": "ring_right"}
GEAR_EXAMPLES = {"life": "Lesser Life Flask", "mana": "Lesser Mana Flask", "charm": "Staunching Charm"}
WEAPON_SLOT = re.compile(r"(main|off)[12]")


def _wrapping(widget, window, inset):
    def fit(event):
        length = max(20, event.width - window.layout.px(inset))
        if widget.winfo_pixels(widget.cget("wraplength")) != length:
            widget.configure(wraplength=length)

    widget.bind("<Configure>", fit, add="+")


def section_tile(window, parent, *, padx=5, pady=3):
    """A card edged like the gem cards. On a see-through build page it brings its own surface, as the page has none;
    inside a card it keeps that card's surface."""
    px = window.layout.px
    see_through = getattr(parent, "see_through", False)
    surface = window.card_surface if see_through else getattr(parent, "guide_card_color", window.theme.control)
    tile = tk.Frame(parent, bg=surface, padx=px(padx), pady=px(pady),
                    highlightbackground=window.theme.edge, highlightthickness=px(1))
    tile.guide_card_color = surface
    if see_through:
        tile.card_backdrop_color = window.theme.control
    return tile


def _message(window, parent, text, *, tone="text", points=10):
    if text:
        window.pack_message(parent, text, tone=tone, points=points, padding=2)


def _gem_information(asset, language):
    record = asset.record or {}
    tags = (record.get("tagsDe") if language == "de" else None) or record.get("tags")
    weapon = record.get("weapon") or ""
    if weapon and language == "de":
        weapon = ", ".join(GERMAN_ITEM_TYPES.get(part.strip(), part.strip()) for part in weapon.split(","))
    lines = tuple(dict.fromkeys(filter(None, (asset.note, localized_text(record.get("description"), language), weapon))))
    return lines, tuple(tag.strip() for tag in (tags or "").split(",") if tag.strip())


def _gem_tooltip(window, widget, gem):
    summary = localized_text((gem.record or {}).get("description"), window.app.language) or gem.note
    if summary:
        target = ("gem", gem.id) if gem.record else None
        entry = (gem.name, summary, target) if target else (gem.name, summary)
        widget.detail_at_point = lambda x, y: (target or gem.name, entry)
        window.app.term_tips.register(widget)


def _gem_group_values(group, language):
    """The HUD keeps a skill short: its level, a disabled group and a single weapon set.

    Quality and "both weapon sets" stay in the Blueprint planner."""
    english = language == "en"
    values = []
    if group.skill.level is not None:
        values.append(f"{'Level' if english else 'Stufe'} {group.skill.level}")
    if not group.enabled:
        values.append("Disabled" if english else "Deaktiviert")
    weapon_sets = {"I": ("Waffenset I", "Weapon Set I"), "II": ("Waffenset II", "Weapon Set II"),
                   "1": ("Waffenset I", "Weapon Set I"), "2": ("Waffenset II", "Weapon Set II")}
    if group.weapon_set in weapon_sets:
        values.append(weapon_sets[group.weapon_set][english])
    return values


def _gem_grant(window, parent, source):
    language = window.app.language
    category, _, detail = source["source"].partition(":")
    if category == "Tree" and detail:
        name = resolve_asset("passive", {"id": detail}, language).name
    elif category == "Item" and detail:
        name = detail.partition(":")[2] or detail
    else:
        name = source["source"]
    lead = "Granted by" if language == "en" else "Gewährt durch"
    _message(window, parent, f"{lead} · {name}", tone="muted", points=9)


def _gem_detail(window, parent, gem, lines, tags):
    px = window.layout.px
    bg = parent.guide_card_color
    row = tk.Frame(parent, bg=bg)
    row.pack(fill="x", pady=(px(3), px(2)))
    row.columnconfigure(1, weight=1)
    icon = tk.Label(row, bg=bg, bd=0)
    art = build_icon(icon, gem.icon, size=px(24))
    icon.image = art or gem_icon(icon, "", size=px(24))
    icon.configure(image=icon.image)
    icon.grid(row=0, column=0, sticky="nw", padx=(0, px(3)))
    _gem_tooltip(window, icon, gem)
    body = tk.Frame(row, bg=bg)
    body.guide_card_color = bg
    body.grid(row=0, column=1, sticky="ew")
    if art is None:
        _message(window, body, gem.name, tone="gold", points=9)
    for line in lines:
        _message(window, body, line)
    if tags:
        band = tk.Frame(body, bg=bg, highlightbackground=window.theme.edge,
                        highlightthickness=px(1))
        band.guide_card_color = bg
        band.pack(fill="x", pady=(px(2), 0))
        window.pack_message(band, "  ·  ".join(tags), body_color=window.theme.accent,
                            font=window.ui_font(9), points=9, padding=1)


def _gem_header(window, parent, group, row=None, *, compact=False):
    """The skill's title; row holds it beside other values, its details still open below in parent.

    compact is the half-width card of the two-column skill page: a smaller title and symbol."""
    language = window.app.language
    skill = group.skill
    entries = []
    for gem in (skill, *group.sockets):
        lines, tags = _gem_information(gem, language)
        if lines or tags:
            entries.append((gem, lines, tags))
    bg = parent.guide_card_color
    title = skill.name
    color = SUPPORT_COLOR if skill.kind == "support" else SKILL_COLOR

    if entries:
        details = tk.Frame(parent, bg=bg)
        details.guide_card_color = bg

        def toggle():
            if details.winfo_manager():
                details.pack_forget()
                header.configure(text=f"▸ {title}")
            else:
                if not details.winfo_children():
                    for gem, lines, tags in entries:
                        _gem_detail(window, details, gem, lines, tags)
                details.pack(fill="x", pady=(window.layout.px(4), 0), **({"after": row} if row else {}))
                header.configure(text=f"▾ {title}")
            window._refit_route()
            window._schedule_targets()

        header = window.small_button(row or parent, f"▸ {title}", toggle)
        header.configure(relief="flat", overrelief="flat", bd=0, highlightthickness=0, activebackground=bg,
                         activeforeground=color)
    else:
        header = tk.Label(row or parent, text=title)
    header.configure(anchor="w", justify="left", bg=bg, fg=color, font=window.ui_font(10 if compact else 11, "bold"))
    image = gem_icon(header, skill.icon, size=window.layout.px(24 if compact else 28))
    header.configure(image=image, compound="left", padx=window.layout.px(4))
    header.image = image
    header.pack(fill="x")
    _wrapping(header, window, 38)
    _gem_tooltip(window, header, skill)


def render_gems(window, parent, groups):
    """Skills as half-width cards in two columns, so a phase with many skills needs little scrolling.

    Each card shows the skill with its level, state and weapon set on a small line below the name and its supports
    by name below that."""
    px = window.layout.px
    language = window.app.language
    grid = tk.Frame(parent, bg=getattr(parent, "guide_card_color", window.theme.control))
    grid.guide_card_color = grid.cget("bg")
    grid.see_through = getattr(parent, "see_through", False)
    grid.pack(fill="x")
    grid.columnconfigure((0, 1), weight=1, uniform="gems")
    for index, group in enumerate(groups):
        tile = section_tile(window, grid)
        surface = tile.guide_card_color
        column = index % 2
        tile.grid(row=index // 2, column=column, sticky="nsew", pady=(0, px(4)),
                  padx=(0, px(2)) if column == 0 else (px(2), 0))
        head = tk.Frame(tile, bg=surface)
        head.guide_card_color = surface
        head.pack(fill="x")
        _gem_header(window, tile, group, head, compact=True)
        if values := _gem_group_values(group, language):
            # Below the name, aligned with its text: beside it, "Stufe 9 · Deaktiviert · Waffenset I" left a
            # half-width card so little room that long skill names broke into single letters.
            meta = tk.Label(head, text=" · ".join(values), bg=surface, fg=window.theme.text, font=window.ui_font(8),
                            anchor="w", justify="left", padx=0)
            meta.pack(fill="x", padx=(px(28), 0))
            _wrapping(meta, window, 2)
        for source in group.granted_sources:
            _gem_grant(window, tile, source)
        if any(gem.kind == "skill" for gem in group.sockets):
            label = display_label(("Eingesetzte Gemmen", "Socketed Gems", "Socketed gems"), language)
            _message(window, tile, label, tone="muted", points=8)
        for gem in group.sockets:
            # Supports by name only: their level and quality stay in the Blueprint planner.
            skill = gem.kind == "skill"
            prefix = display_label(("Fertigkeit", "Skill", "Skill"), language) + " · " if skill else ""
            badge = tk.Label(tile, text=prefix + gem.name, bg=surface, fg=SKILL_COLOR if skill else SUPPORT_COLOR,
                             font=window.ui_font(8), padx=px(2), anchor="w", justify="left")
            image = gem_icon(badge, gem.icon, size=px(16))
            badge.configure(image=image, compound="left")
            badge.image = image
            badge.pack(fill="x", pady=(px(1), 0))
            badge.bind("<Configure>", lambda event: event.widget.configure(
                wraplength=max(1, event.width - px(22))), add="+")
            _gem_tooltip(window, badge, gem)


def render_gem_references(window, parent, references):
    if not references:
        return
    label = "Gem notes" if window.app.language == "en" else "Gemmenhinweise"
    px = window.layout.px
    if getattr(parent, "see_through", False):
        # One tile holds the heading and its notes, so no text stands on the game behind the HUD.
        parent = section_tile(window, parent, padx=6, pady=4)
        parent.pack(fill="x", pady=(0, px(6)))
    _message(window, parent, label, tone="muted", points=9)
    surface = parent.guide_card_color
    for gem in references:
        tile = tk.Frame(parent, bg=surface, padx=px(6), pady=px(4),
                        highlightbackground=window.theme.edge, highlightthickness=px(1))
        tile.guide_card_color = surface
        tile.pack(fill="x", pady=(0, px(4)))
        _gem_header(window, tile, GemGroup(replace(gem, note=""), ()))
        _message(window, tile, gem.note, tone="muted", points=9)


def _item_caption(slot):
    return slot.item.name if slot.item else slot.goal or slot.base or slot.mod


def _gear_record(slot):
    if slot.imported_gear is not None:
        return slot.imported_gear
    gear = {"goal": slot.goal, "mod": slot.mod, "base": slot.base}
    if slot.item:
        gear["overlayRef"] = {"id": slot.item.id, "name": (slot.item.record or {}).get("name") or slot.item.name,
                              "note": slot.item.note}
    return gear


def gear_layout(narrow, charms, flat=False):
    """Cells of every equipment position and the grid size for a HUD width and the charm slots in use.
    A flat doll puts the flasks beside the off hand instead of below the gear."""
    second_row = charms > 3
    if flat:
        layout, top, flask_rows, life = dict(FLAT_GEAR_DOLL), 1, 2, FLAT_FLASK_COLUMN
    else:
        layout = dict(NARROW_GEAR_DOLL if narrow else GEAR_DOLL)
        top = 7 if narrow else 6
        flask_rows = 2 if second_row or not narrow else 1
        life = 0 if narrow else 1
    layout["life"] = (top, life, flask_rows, 1)
    layout["mana"] = (top, life + 5, flask_rows, 1)
    # Up to six charm slots sit between the flasks, three per row.
    first = top if second_row else top + (flask_rows - 1) / 2
    for index in range(CHARM_SLOTS if second_row else 3):
        row, column = divmod(index, 3)
        layout[f"charm{index + 1}"] = (first + row, life + 4 / 3 + column * 7 / 6, 1, 1)
    if flat:
        return layout, int(life + 6.5), 4
    return layout, 6 if narrow else 8, top + flask_rows


def _fit_caption(font, text, width, lines):
    """Wrap at spaces and hyphens and shorten what does not fit instead of breaking inside a word."""
    rows, line = [], ""
    for word in re.findall(r"\S+?-(?=\S)|\S+", text):
        trial = line + word if not line or line.endswith("-") else f"{line} {word}"
        if line and font.measure(trial) > width:
            rows.append(line)
            line = word
        else:
            line = trial
    rows.append(line)
    if len(rows) > lines:
        rows = rows[:lines]
        rows[-1] = rows[-1].rstrip("-") + "…"
    fitted = []
    for row in rows:
        while font.measure(row) > width and len(row) > 2:
            row = row[:-2].rstrip(" -") + "…"
        fitted.append(row)
    return "\n".join(fitted)


class GearDoll:
    """Gear of a build stage in the arrangement of the in-game equipment screen."""

    def __init__(self, window, parent, slots, selected, on_select):
        self.window, self.on_select = window, on_select
        self.by_key = {slot.slot: slot for slot in slots}
        self.selected = selected
        self.weapon_set = "2" if selected in ("main2", "off2") else "1"
        self.second_set = any(key in self.by_key for key in ("main2", "off2"))
        self.charms = max((int(key[5:]) for key in self.by_key if re.fullmatch(r"charm[1-9]", key)
                           and int(key[5:]) <= CHARM_SLOTS), default=0)
        theme, px = window.theme, window.layout.px
        self.surface = surface = parent.guide_card_color
        self.well = mix_color(surface, "#000000", .35)
        self.frame_color = mix_color(theme.edge, theme.accent, .3)
        self.muted = mix_color(theme.text, surface, .45)
        self.name_font = window.ui_font(8, "bold")
        self.tiles, self.tabs, self.places = {}, [], {}
        self.narrow = self.flat = False
        self.width, self.widths = 0, []
        self.frame = tk.Frame(parent, bg=surface)
        self.frame.pack(fill="x", pady=(0, px(4)))
        self.board = tk.Frame(self.frame, bg=surface, width=1, height=1)
        self.board.pack(anchor="center")
        self.caption = tk.Label(self.frame, bg=surface, anchor="w", justify="left", font=window.ui_font(9, "bold"))
        self.caption.pack(fill="x", pady=(px(4), 0))
        _wrapping(self.caption, window, 4)
        self.details = tk.Frame(self.frame, bg=surface)
        self.details.guide_card_color = surface
        self.frame.bind("<Configure>", lambda event: self.arrange(event.width), add="+")
        self.show_caption()
        self.show_details()

    def key_at(self, position):
        if position in ("main", "off"):
            return position + self.weapon_set
        options = GEAR_POSITIONS.get(position, (position,))
        return next((key for key in options if key in self.by_key), options[0])

    def color(self, key):
        slot = self.by_key[key]
        return rarity_color(item_rarity(_gear_record(slot), slot.item.record)) if slot.item else self.window.theme.text

    def arrange(self, width):
        if width < 40 or width == self.width:
            return
        if len(self.widths) >= 2 and width == self.widths[-2] != self.widths[-1]:
            # A scrollbar that appears and vanishes again with the new height: keep the narrower doll.
            width = min(width, self.widths[-1])
            if width == self.width:
                return
        self.widths = [*self.widths[-3:], width]
        self.width = width
        self._build(width)

    def _build(self, width):
        window, px = self.window, self.window.layout.px
        focused = next((index for index, (_, tab) in enumerate(self.tabs) if tab is self.frame.focus_get()), None)
        for child in self.board.winfo_children():
            child.destroy()
        self.tiles.clear()
        self.tabs.clear()
        self.places.clear()
        zoom = getattr(window.layout, "scale", 100) / 100
        self.flat = bool(getattr(window.layout, "top_bar", False)) and width >= px(round(FLAT_GEAR_WIDTH * zoom))
        self.narrow = not self.flat and width < px(round(NARROW_GEAR_WIDTH * zoom))
        layout, columns, rows = gear_layout(self.narrow, self.charms, self.flat)
        if self.flat:
            cell = min(width * FLAT_GEAR_SHARE / columns, px(round(FLAT_GEAR_CELL_LIMIT * zoom)))
        else:
            cell = min(width / columns, px(round(GEAR_CELL_LIMIT * zoom)))
        # A flat doll keeps its caption and details beside it, an upright one below it.
        beside = px(8) if self.flat else 0
        self.board.pack_configure(side="left" if self.flat else "top", anchor="n" if self.flat else "center")
        self.caption.pack_configure(padx=(beside, 0), pady=(0 if self.flat else px(4), 0))
        if self.details.winfo_manager() == "pack":
            self.details.pack_configure(padx=(beside, 0))
        gap = px(2)
        top = 0
        if self.second_set:
            font = window.ui_font(8, "bold")
            height = font.metrics("linespace") + px(4)
            for position in ("main", "off"):
                _, column, _, span = layout[position]
                each = int(cell * span / 2) - gap
                for index, value in enumerate(("1", "2")):
                    tab = tk.Button(self.board, text="I" if value == "1" else "II", font=font, bd=0, relief="flat",
                                    overrelief="flat", highlightthickness=0, cursor="hand2", padx=0, pady=0,
                                    command=lambda value=value: self.switch(value))
                    tab.place(x=int(column * cell) + gap // 2 + index * (each + gap), y=0, width=each, height=height)
                    self.tabs.append((value, tab))
            top = height + gap
        shown = set()
        for position, (row, column, height, span) in layout.items():
            key = self.key_at(position)
            shown.add(key)
            self._tile(position, key, int(column * cell) + gap // 2, top + int(row * cell) + gap // 2,
                       int(span * cell) - gap, int(height * cell) - gap, cell)
        bottom = top + int(rows * cell)
        extras = [key for key in self.by_key if key not in shown and not WEAPON_SLOT.fullmatch(key)]
        for index, key in enumerate(extras):
            row, column = divmod(index, columns)
            self._tile("extra", key, int(column * cell) + gap // 2, bottom + gap + int(row * cell) + gap // 2,
                       int(cell) - gap, int(cell) - gap, cell)
        if extras:
            bottom += gap + int(-(-len(extras) // columns) * cell)
        self.board.configure(width=int(columns * cell), height=bottom)
        self.paint()
        if focused is not None and focused < len(self.tabs):
            self.tabs[focused][1].focus_set()

    def _tile(self, position, key, x, y, w, h, cell):
        window, theme, px = self.window, self.window.theme, self.window.layout.px
        slot = self.by_key.get(key)
        border = tk.Frame(self.board, bg=self.frame_color)
        border.place(x=x, y=y, width=w, height=h)
        icon = max(px(12), min(int(min(w, h) * .78), 108))
        if slot is None:
            kind = "charm" if position.startswith("charm") else position
            ref = (f"assets/ui/icon_{GEAR_SILHOUETTES[kind]}.png" if kind in GEAR_SILHOUETTES
                   else item_art_ref(GEAR_EXAMPLES.get(kind, "")))
            image = build_icon(self.board, ref, size=int(icon * .8), shade=.35) if ref else None
            widget = tk.Label(self.board, image=image or "", bg=self.well, bd=0)
            border.configure(bg=mix_color(theme.edge, self.surface, .45))
        else:
            name, font = _item_caption(slot), self.name_font
            line = font.metrics("linespace")
            ref = item_art_ref((slot.item.record or {}).get("name") or slot.item.name, slot.base) if slot.item else ""
            ref = ref or (slot.item.icon if slot.item else "")
            text, compound = "", "none"
            if w >= 1.6 * cell and h >= 1.6 * cell:
                lines = max(1, min(3, int((h - icon * .7) // line)))
                icon = max(px(12), min(icon, h - lines * line - px(10)))
                text, compound = _fit_caption(font, name, w - px(8), lines), "top"
            elif w >= 1.6 * cell:
                icon = max(px(12), min(icon, h - px(6)))
                text, compound = _fit_caption(font, name, w - icon - px(12), max(1, min(2, (h - px(4)) // line))), "left"
            image = build_icon(self.board, ref, size=icon) if ref else None
            if image is None:
                text, compound = _fit_caption(font, name, w - px(6), max(1, (h - px(4)) // line)), "none"
            color = self.color(key)
            widget = tk.Button(self.board, text=text, image=image or "", compound=compound, font=font, fg=color,
                               bg=self.well, activebackground=window._card_surface(theme.field_color),
                               activeforeground=color, relief="flat", overrelief="flat", bd=0, highlightthickness=0,
                               cursor="hand2", padx=px(2), pady=px(2), justify="center",
                               command=lambda key=key: self.select(key))
            widget.gear_slot = key
            self.tiles[key] = border, widget
        widget.image = image
        widget.place(x=x + 1, y=y + 1, width=max(1, w - 2), height=max(1, h - 2))
        self.places[key] = border, widget
        for event in ("<Enter>", "<FocusIn>"):
            widget.bind(event, lambda _event, key=key: self.show_caption(key), add="+")
        for event in ("<Leave>", "<FocusOut>"):
            widget.bind(event, lambda _event: self.show_caption(), add="+")
        self._tooltip(widget, key)

    def _tooltip(self, widget, key):
        tips = getattr(self.window.app, "term_tips", None)
        if tips is None:
            return
        language = self.window.app.language
        slot = self.by_key.get(key)

        def detail(_x, _y):
            label = slot_label(key, language)
            if slot is None:
                empty = display_label(("In dieser Phase leer", "Empty in this phase", "Empty in this phase"), language)
                return ("gear", key, ""), (label, empty)
            card = item_card(_gear_record(slot), language, show_targets=True)
            lines = [card.base, *(line for _, entries in card.sections for line in entries)]
            return ("gear", key, _item_caption(slot)), (
                _item_caption(slot), "\n".join(filter(None, (label, *lines[:4]))), None, card.icon)

        widget.detail_at_point = detail
        tips.register(widget)

    def paint(self):
        theme = self.window.theme
        for key, (border, widget) in self.tiles.items():
            active = key == self.selected
            border.configure(bg=theme.accent if active else self.frame_color)
            widget.configure(bg=self.window._card_surface(theme.field_color) if active else self.well)
        for value, tab in self.tabs:
            on = value == self.weapon_set
            tab.configure(bg=self.frame_color if on else self.well, fg=theme.accent if on else self.muted,
                          activebackground=self.frame_color, activeforeground=theme.accent)

    def show_caption(self, key=None):
        language = self.window.app.language
        key = key or (self.selected if self.selected in self.by_key else None)
        if key in self.by_key:
            text, color = f"{slot_label(key, language)}  ·  {_item_caption(self.by_key[key])}", self.color(key)
        elif key:
            empty = display_label(("leer", "empty", "empty"), language)
            text, color = f"{slot_label(key, language)}  ·  {empty}", self.muted
        else:
            text = display_label(("Platz anklicken für Details", "Click a slot for details",
                                  "Click a slot for details"), language)
            color = self.muted
        self.caption.configure(text=text, fg=color)

    def show_details(self):
        for child in self.details.winfo_children():
            child.destroy()
        if self.selected in self.by_key:
            _render_item_details(self.window, self.details, self.by_key[self.selected], self.window.app.language)
            self.details.pack(fill="x", pady=(self.window.layout.px(4), 0),
                              padx=(self.window.layout.px(8) if self.flat else 0, 0))
        else:
            self.details.pack_forget()

    def select(self, key):
        self.selected = "" if key == self.selected else key
        self.on_select(self.selected)
        self.paint()
        self.show_caption()
        self.show_details()
        self.window._refit_route()
        self.window._schedule_targets()

    def switch(self, value):
        if value == self.weapon_set:
            return
        self.weapon_set = value
        self.width, self.widths = 0, []
        self.arrange(self.frame.winfo_width())


def render_items(window, parent, slots, selected, on_select):
    slots = tuple(slot for slot in slots if _item_caption(slot))
    if not slots:
        return None
    return GearDoll(window, parent, slots, selected, on_select)


def _render_item_details(window, parent, slot, language):
    gear = _gear_record(slot)
    card = item_card(gear, language, show_targets=True)
    render_item_card(parent, card, window.theme, px=window.layout.px, font=window.ui_font,
                     gear=gear, language=language, app=window.app).pack(fill="x")


def render_tree_link(window, parent, url):
    try:
        target = urlsplit(url)
    except ValueError:
        return
    if target.scheme != "https" or target.hostname != "buildschmiede.de":
        return
    en = window.app.language == "en"
    label = "Open tree on the website" if en else "Baum auf der Website öffnen"
    window.small_button(parent, label, lambda: webbrowser.open(url)).pack(anchor="w", pady=(2, 4))
