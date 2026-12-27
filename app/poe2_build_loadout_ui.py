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
from poe2_overlay_controls import FlowRow, RoundButton, RoundedSurface
from poe2_overlay_theme_art import BUILD_TOPIC_ACCENTS, card_color, mix_color
from poe2_round_art import as_font, disc_icon, fit_pill, pill_image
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
    """A section's tile. On a see-through build page it brings its own surface, as the page has none, and no edge
    (Fabi, 22.12.2026: no frames); inside a card it keeps that card's surface and has a line around it."""
    px = window.layout.px
    see_through = getattr(parent, "see_through", False)
    if see_through:
        color = card_color(window.theme)
        surface = window._card_surface(color)
        tile = tk.Frame(parent, bg=surface, padx=px(padx + 1), pady=px(pady + 1), highlightthickness=0)
        tile.card_backdrop_color = color
    else:
        surface = getattr(parent, "guide_card_color", window.theme.control)
        tile = tk.Frame(parent, bg=surface, padx=px(padx), pady=px(pady),
                        highlightbackground=window.theme.edge, highlightthickness=px(1))
    tile.guide_card_color = surface
    return window.round_off(tile)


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


def _gem_entry(window, gem):
    """The tooltip of a gem: its description, else its note; None without either."""
    summary = localized_text((gem.record or {}).get("description"), window.app.language) or gem.note
    if not summary:
        return None
    target = ("gem", gem.id) if gem.record else None
    entry = (gem.name, summary, target) if target else (gem.name, summary)
    return target or gem.name, entry


def _gem_tooltip(window, widget, gem):
    if detail := _gem_entry(window, gem):
        widget.detail_at_point = lambda x, y: detail
        window.app.term_tips.register(widget)


def _gem_group_values(group, language):
    """The HUD keeps a skill short: its level, a disabled group and a single weapon set.

    Quality and "both weapon sets" stay in the Blueprint planner."""
    values = []
    if group.skill.level is not None:
        values.append(f"{'Stufe' if language == 'de' else 'Level'} {group.skill.level}")
    if not group.enabled:
        values.append("Disabled" if language == "en" else "Deaktiviert")
    # Hybrid names them as the client does in English, like the scopes of the passive tree.
    weapon_set = {"1": "I", "2": "II"}.get(group.weapon_set, group.weapon_set)
    if weapon_set in ("I", "II"):
        values.append(f"{'Waffenset' if language == 'de' else 'Weapon Set'} {weapon_set}")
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
        window.round_off(band)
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


SKILL_COLUMN = 100  # points: the narrowest slot of a three-column strip; below it the strip keeps two columns


def _skill_key(group):
    return group.skill.id or group.skill.name


def _icon_size(window, size):
    """The HUD's larger page icons where the window offers them; a plain test window keeps the points."""
    pixels = getattr(window, "_icon_pixels", None)
    return pixels(size) if pixels else window.layout.px(size)


class SkillBar:
    """Skills & Supports as a socket strip (Fabi's choice C, L47, 18.12.2026). Every skill is a round slot with its gem
    large in a dark disc, its name below and its supports as small round sockets, the chosen slot in the theme's blue
    and the others grey, without edges. Each slot is a card surface of its own, so it is as see-through as the HUD's
    cards. Below stands one card for the chosen skill: its level and state as chips, its supports as rows that open
    their description and tags, its note. Tips and notes stand large and bold enough to read beside the game."""

    def __init__(self, window, parent, groups, selected="", on_select=None):
        self.window, self.groups, self.on_select = window, list(groups), on_select
        self.px = px = window.layout.px
        theme = self.theme = window.theme
        self.language = window.app.language
        self.ground = getattr(parent, "guide_card_color", None) or parent.cget("bg")
        # The slots share the cards' grey, as in the draft; on a see-through HUD both are equally visible.
        self.card_fill = card_color(theme)
        self.slot_fill = self.card_fill
        self.slot_hover = mix_color(self.card_fill, theme.text, .06)
        self.active = theme.active
        self.active_lit = getattr(theme, "active_hover", "") or mix_color(theme.active, theme.text, .06)
        keys = [_skill_key(group) for group in self.groups]
        self.index = keys.index(selected) if selected in keys else 0
        self.hovered = None
        self.boxes = []
        self.disc_size, self.socket_size = _icon_size(window, 42), _icon_size(window, 20)
        self.name_font = window.ui_font(11, "bold")
        self.frame = tk.Frame(parent, bg=self.ground)
        self.frame.guide_card_color = self.ground
        self.frame.see_through = getattr(parent, "see_through", False)
        self.frame.bar = self
        self.frame.pack(fill="x", pady=(0, px(6)))
        self.strip = tk.Frame(self.frame, bg=self.ground, height=1)
        self.strip.pack(fill="x")
        self.strip.bind("<Configure>", self._configure, add="+")
        self.slots = [self._slot(index, group) for index, group in enumerate(self.groups)]
        self.holder = tk.Frame(self.frame, bg=self.ground)
        self.holder.guide_card_color = self.ground
        self.holder.see_through = self.frame.see_through
        self.holder.pack(fill="x", pady=(px(6), 0))
        self.width = 0
        self.card = None
        # Each skill's card is built once and swapped in on a later click; the others are laid out out of sight
        # while the page rests. Rebuilding a card on each click made the page reflow several times and flicker
        # (Fabi, 19.12.2026).
        self.cards = {}
        self.prepare_job = None
        self.show_card()

    # ------------------------------------------------------------------ the strip

    def _shell(self, parent, fill, radius):
        """A rounded surface without an edge; the HUD's card surface where the window offers it."""
        px = self.px
        maker = getattr(self.window, "card_shell", None)
        if maker is not None:
            shell = maker(parent, fill=fill, border=fill, radius=px(radius), inset=px(2))
            shell.set_colors(border="")
        else:
            shell = RoundedSurface(parent, bg=parent.cget("bg"), fill=fill, border="", radius=px(radius),
                                   inset=px(2))
        return shell

    def _slot_color(self, index):
        lit = index == self.hovered
        if index == self.index:
            return self.active_lit if lit else self.active
        return self.slot_hover if lit else self.slot_fill

    def _slot(self, index, group):
        shell = self._shell(self.strip, self._slot_color(index), 14)
        canvas = shell.canvas = tk.Canvas(shell.body, bg=shell.fill, highlightthickness=0, bd=0, width=1, height=1,
                                          cursor="hand2")
        canvas.pack(fill="x")
        canvas.skill_bar = self
        shell.name, shell.sockets, shell.pictures = None, [], []
        for widget in (shell, canvas):
            widget.bind("<Enter>", lambda _event: self._hover(index), add="+")
            widget.bind("<Leave>", lambda _event: self._hover(None), add="+")
        canvas.bind("<ButtonRelease-1>", lambda event: self._click(index, event), add="+")
        shell.bind("<ButtonRelease-1>", lambda _event: self.select(index), add="+")
        if any(_gem_entry(self.window, gem) for gem in (group.skill, *group.sockets)):
            canvas.detail_at_point = lambda x, y: self.detail_at_point(index, x, y)
            self.window.app.term_tips.register(canvas)
        return shell

    def arrange(self, width):
        """Slot boxes in rows of two or three; a row's slots share its height, a last short row stands centred."""
        px = self.px
        gap, pad = px(6), px(8)
        # Two columns, three where each slot keeps SKILL_COLUMN points; a single skill keeps a slot's width.
        columns = 3 if len(self.groups) > 2 and (width - 2 * gap) / 3 >= px(SKILL_COLUMN) else 2
        # One size for all names, smaller where a word is wider than its slot: Tk breaks it anywhere
        # („Schrapnellfall/e“, 22.12.2026). Two columns where three have no room for it in any size.
        words = {word for group in self.groups for word in group.skill.name.split()}
        fonts = [self.window.ui_font(points, "bold") for points in (11, 10, 9, 8)]
        for columns in (3, 2) if columns == 3 else (2,):
            slot_width = max(px(60), (width - gap * (columns - 1)) // columns)
            inner = slot_width - 2 * (self.slots[0].inset if self.slots else 0)
            self.text_width = max(px(40), inner - 2 * px(6))
            fitting = next((font for font in fonts
                            if all(font.measure(word) <= self.text_width for word in words)), None)
            self.name_font = fitting or fonts[-1]
            if fitting:
                break
        self.socket_size = _icon_size(self.window, 20)
        self.per_row = max(1, (inner - 2 * pad + px(5)) // (self.socket_size + px(5)))
        # Three supports share one row where a third less of a socket is enough for that.
        three = (inner - 2 * pad + px(5)) // 3 - px(5)
        if self.per_row == 2 and three >= self.socket_size * .7 and any(len(group.sockets) > 2 for group in self.groups):
            self.socket_size, self.per_row = three, 3
        heights = []
        for shell, group in zip(self.slots, self.groups):
            probe = shell.canvas.create_text(0, 0, text=group.skill.name, font=self.name_font, width=self.text_width,
                                             anchor="nw", justify="center")
            x0, y0, x1, y1 = shell.canvas.bbox(probe) or (0, 0, 0, 0)
            shell.canvas.delete(probe)
            sockets = len(group.sockets)
            lines = -(-sockets // self.per_row) if sockets else 0
            shell.content = (pad + self.disc_size + px(5) + (y1 - y0)
                             + (px(6) + lines * self.socket_size + (lines - 1) * px(5) if lines else 0) + pad)
            heights.append(shell.content + 2 * shell.inset)
        self.boxes, y = [], 0
        for start in range(0, len(self.groups), columns):
            row = list(range(start, min(start + columns, len(self.groups))))
            height = max(heights[index] for index in row)
            left = (width - (len(row) * slot_width + (len(row) - 1) * gap)) // 2
            for place, index in enumerate(row):
                x0 = left + place * (slot_width + gap)
                self.boxes.append((x0, y, x0 + slot_width, y + height))
            y += height + gap
        return max(1, y - gap)

    def draw(self, index):
        """One slot: the gem in its disc, the name, the sockets centred in rows."""
        px, shell, group = self.px, self.slots[index], self.groups[index]
        canvas = shell.canvas
        canvas.delete("all")
        shell.pictures, shell.sockets = [], []
        width = int(canvas.cget("width"))
        middle, pad = width // 2, px(8)
        logical = self._slot_color(index)
        shade = 1.0 if group.enabled else .5
        ground = mix_color(logical, "#000000", .35)
        disc = disc_icon(canvas, self.disc_size, art=group.skill.icon or None, glyph="gem", color=self.theme.text,
                         ground=ground, shade=shade)
        shell.pictures.append(disc)
        canvas.create_image(middle, pad, image=disc, anchor="n")
        shell.disc_box = (middle - self.disc_size // 2, pad, middle + self.disc_size // 2, pad + self.disc_size)
        color = (SUPPORT_COLOR if group.skill.kind == "support" else SKILL_COLOR) if group.enabled \
            else mix_color(self.theme.text, logical, .45)
        shell.name = canvas.create_text(middle, pad + self.disc_size + px(5), text=group.skill.name,
                                        font=self.name_font, fill=color, width=self.text_width, anchor="n",
                                        justify="center")
        top = (canvas.bbox(shell.name) or (0, 0, 0, 0))[3] + px(6)
        step = self.socket_size + px(5)
        for start in range(0, len(group.sockets), self.per_row):
            line = group.sockets[start:start + self.per_row]
            left = middle - (len(line) * step - px(5)) // 2
            for place, gem in enumerate(line):
                image = disc_icon(canvas, self.socket_size, art=gem.icon or None, glyph="gem", color=self.theme.text,
                                  ground=ground, shade=shade)
                shell.pictures.append(image)
                x = left + place * step
                canvas.create_image(x, top, image=image, anchor="nw")
                shell.sockets.append((x, top, x + self.socket_size, top + self.socket_size, gem))
            top += step

    def _configure(self, event):
        if event.width <= 1 or event.width == self.width:
            return
        self.width = event.width
        height = self.arrange(event.width)
        if int(self.strip.cget("height")) != height:
            self.strip.configure(height=height)
        for index, (shell, (x0, y0, x1, y1)) in enumerate(zip(self.slots, self.boxes)):
            shell.place(x=x0, y=y0, width=x1 - x0, height=y1 - y0)
            shell.canvas.configure(width=x1 - x0 - 2 * shell.inset, height=shell.content)
            self.draw(index)
        self.window._refit_route()

    def socket_at_point(self, index, x, y):
        return next((gem for x0, y0, x1, y1, gem in self.slots[index].sockets if x0 <= x < x1 and y0 <= y < y1),
                    None)

    def detail_at_point(self, index, x, y):
        """The tooltip of the socket under the pointer, or of the skill over its round picture; none elsewhere on the
        slot, where it only stood in the way (Fabi, 19.12.2026)."""
        gem = self.socket_at_point(index, x, y)
        if gem is None:
            x0, y0, x1, y1 = getattr(self.slots[index], "disc_box", (0, 0, 0, 0))
            if not (x0 <= x < x1 and y0 <= y < y1):
                return None
            gem = self.groups[index].skill
        return _gem_entry(self.window, gem)

    def _repaint(self, index):
        shell, fill = self.slots[index], self._slot_color(index)
        setter = getattr(self.window, "set_card_shell", None)
        if setter is not None:
            setter(shell, fill=fill)
        else:
            shell.set_colors(fill=fill)
        shell.canvas.configure(bg=shell.fill)
        if self.width:
            self.draw(index)

    def _hover(self, index):
        if index != self.hovered:
            previous, self.hovered = self.hovered, index
            for changed in {previous, index} - {None}:
                self._repaint(changed)

    def _click(self, index, event):
        self.select(index, open_gem=self.socket_at_point(index, event.x, event.y))

    def select(self, index, open_gem=None):
        """Choose a skill; a socket also opens its support's row in the card."""
        if index != self.index:
            previous, self.index = self.index, index
            if self.on_select:
                self.on_select(_skill_key(self.groups[index]))
            self._repaint(previous)
            self._repaint(index)
            self.show_card()
        if open_gem is not None:
            row = next((row for row in self.card.rows if row.gem is open_gem), None)
            if row is not None and not row.details.winfo_manager():
                row.toggle()
        self.window._refit_route()
        self.window._schedule_targets()

    # ------------------------------------------------------------------ the chosen skill's card

    def _surface(self):
        """A rounded grey card without an edge, as the gear page's cards."""
        px = self.px
        logical = self.card_fill
        shell = self._shell(self.holder, logical, 12)
        surface = shell.fill
        inner = tk.Frame(shell.body, bg=surface)
        inner.pack(fill="x", padx=px(8), pady=px(6))
        inner.guide_card_color = surface
        # Colours mixed from the card use its own colour, not a see-through HUD's key colour.
        inner.logical = logical
        inner.shell = shell
        return inner

    def _label(self, parent, text, *, points=10, bold=False, color=None, inset=2):
        surface = parent.cget("bg")
        label = tk.Label(parent, text=text, bg=surface, fg=color or self.theme.text, anchor="w", justify="left",
                         font=self.window.ui_font(points, "bold") if bold else self.window.ui_font(points), bd=0)
        _wrapping(label, self.window, inset)
        return label

    def _chip(self, parent, text, logical):
        px = self.px
        surface = parent.cget("bg")
        font = self.window.ui_font(10, "bold")
        fill = mix_color(logical, self.theme.text, .12)
        chip = tk.Label(parent, text=text, compound="center", padx=0, pady=0, font=font, bd=0, bg=surface,
                        fg=self.theme.text, highlightthickness=0)

        def paint(width, height):
            chip.pill = pill_image(chip, max(width, height), height, fill)
            chip.configure(image=chip.pill)

        fit_pill(chip, as_font(chip, font), px(8), px(2), paint)
        return chip

    def show_card(self):
        previous = self.card
        cached = self.cards.get(self.index)
        if cached is not None:
            # The new card stands before the old one leaves, so the page never shrinks in between.
            cached.shell.place_forget()
            cached.shell.pack(fill="x")
            self.card = cached
        else:
            self.card = self._build_card(self.index)
            self.card.shell.pack(fill="x")
        if previous is not None and previous is not self.card:
            previous.shell.pack_forget()
        self._prepare_later()

    def _prepare_later(self, delay=120):
        if self.prepare_job is None and len(self.cards) < len(self.groups):
            self.prepare_job = self.holder.after(delay, self._prepare_next)

    def _prepare_next(self):
        """Lay out one more skill's card out of sight at the shown card's width; one per pause, so the HUD stays
        responsive."""
        self.prepare_job = None
        if not self.holder.winfo_exists():
            return
        if not self.card.shell.winfo_ismapped():
            # The page is still being arranged out of sight, or the HUD is hidden: try again later.
            self._prepare_later(500)
            return
        index = next((index for index in range(len(self.groups)) if index not in self.cards), None)
        if index is None:
            return
        card = self._build_card(index)
        card.shell.place(x=-20 * self.holder.winfo_width() - 1000, y=0, width=self.card.shell.winfo_width())
        self._prepare_later()

    def _build_card(self, index):
        group = self.groups[index]
        skill = group.skill
        language, px = self.language, self.px
        card = self.cards[index] = self._surface()
        card.group, card.rows = group, []
        color = SUPPORT_COLOR if skill.kind == "support" else SKILL_COLOR
        card.head = self._row(card, skill, title=True, color=color)
        card.title = card.head.name
        values = _gem_group_values(group, language)
        card.chips = []
        if values:
            chips = FlowRow(card, bg=card.guide_card_color, gap=px(5))
            chips.pack(fill="x", pady=(px(2), px(4)))
            card.chips = [self._chip(chips, value, card.logical) for value in values]
        for source in group.granted_sources:
            _gem_grant(self.window, card, source)
        if any(gem.kind == "skill" for gem in group.sockets):
            label = display_label(("Eingesetzte Gemmen", "Socketed Gems", "Socketed gems"), language)
            self._label(card, label, points=10, bold=True, color=mix_color(self.theme.text, card.logical, .3)
                        ).pack(fill="x", pady=(px(4), 0))
        for gem in group.sockets:
            card.rows.append(self._row(card, gem))
        card.note = None
        if skill.note:
            card.note = self._label(card, skill.note, points=11, bold=True)
            card.note.pack(fill="x", pady=(px(6), 0))
        return card

    def _row(self, card, gem, *, title=False, color=None):
        """A gem as a row: its picture, its name bold and a short line below; a click opens its description and
        tags. The skill's own row heads the card."""
        px, window, language = self.px, self.window, self.language
        surface, logical = card.guide_card_color, card.logical
        lines, tags = _gem_information(gem, language)
        lines = tuple(line for line in lines if line != gem.note)
        row = tk.Frame(card, bg=surface)
        row.guide_card_color = surface
        row.gem = gem
        row.pack(fill="x", pady=(0 if title else px(3), px(2)))
        top = tk.Frame(row, bg=surface)
        top.pack(fill="x")
        top.columnconfigure(1, weight=1)
        icon = tk.Label(top, bg=surface, bd=0)
        image = disc_icon(icon, _icon_size(window, 28 if title else 24), art=gem.icon or None, glyph="gem",
                          color=self.theme.text, ground=mix_color(logical, "#000000", .35))
        icon.configure(image=image)
        icon.image = image
        icon.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, px(8)))
        _gem_tooltip(window, icon, gem)
        row.icon = icon
        row.name = self._label(top, gem.name, points=12 if title else 11, bold=True, color=color, inset=4)
        # A support says nothing more about itself; a skill among them is named as one.
        sub = "" if title else gem.note or (display_label(("Fertigkeit", "Skill", "Skill"), language)
                                            if gem.kind == "skill" else "")
        row.name.grid(row=0, column=1, rowspan=1 if sub else 2, sticky="ew")
        row.sub = None
        if sub:
            row.sub = self._label(top, sub, points=10, bold=True,
                                  color=mix_color(self.theme.text, logical, .22), inset=4)
            row.sub.grid(row=1, column=1, sticky="ew")
        details = row.details = tk.Frame(row, bg=surface)
        details.guide_card_color = surface
        built = False

        def toggle():
            nonlocal built
            if details.winfo_manager():
                details.pack_forget()
            else:
                if not built:
                    for line in lines:
                        self._label(details, line, points=10).pack(fill="x", pady=(px(1), 0))
                    if tags:
                        details.tags = self._label(details, "  ·  ".join(tags), points=10, bold=True,
                                                   color=self.theme.accent)
                        details.tags.pack(fill="x", pady=(px(3), 0))
                    built = True
                details.pack(fill="x", padx=(image.width() + px(8), 0), pady=(px(3), 0))
            window._refit_route()
            window._schedule_targets()

        row.toggle = toggle
        if lines or tags:
            for widget in (top, icon, row.name, *((row.sub,) if row.sub else ())):
                widget.configure(cursor="hand2")
                widget.bind("<ButtonRelease-1>", lambda _event: toggle(), add="+")
        return row


def render_gems(window, parent, groups, *, selected="", on_select=None):
    """The skills as a socket strip with a card for the chosen one (Fabi's choice C, L47, 18.12.2026). selected names
    the chosen skill by its id or name; on_select hears a new choice, so the companion keeps it per build and
    phase."""
    if not groups:
        return None
    return SkillBar(window, parent, groups, selected, on_select).frame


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
        tile = tk.Frame(parent, bg=surface, padx=px(6), pady=px(4))
        tile.guide_card_color = surface
        tile.pack(fill="x", pady=(0, px(6)))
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
                    tab = RoundButton(self.board, radius=px(6), text="I" if value == "1" else "II", font=font, bd=0,
                                      relief="flat", overrelief="flat", highlightthickness=0, cursor="hand2", padx=0,
                                      pady=0, command=lambda value=value: self.switch(value))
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
            text = display_label(("Platz anklicken für Details", "Platz anklicken für Details",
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
