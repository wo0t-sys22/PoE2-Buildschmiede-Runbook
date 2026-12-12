"""Clipboard and price-check controls shared by the item cards."""

import math
import tkinter as tk
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from queue import Empty, SimpleQueue
from threading import Thread
from tkinter import ttk
from types import SimpleNamespace
import webbrowser

from poe2_build_art import build_icon
from poe2_build_import_interface_controls import (PlanLooks, PlanMenu, RoundCard, SteadyLayout, Switch, ground_of,
                                                  photo, surface_grid)
from poe2_build_import_interface_workspace import plan_palette
from poe2_build_interchange import _pob_item
from poe2_build_items import RARITY_HEADER, _display_line, item_card, rarity_color, render_item_card
from poe2_hud_icons import hud_icon
from poe2_item_actions import (AFFIX_LIMITS, TradeFilter, TradeOfferError, crafter_url, fetch_trade_offers,
                               item_clipboard_text,
                               market_affix_choices, market_affix_details, market_search_payload,
                               market_trade_bases, market_trade_bounds, market_trade_filters, market_trade_unmatched,
                               market_level_bounds, market_trade_url,
                               item_levels, trade_item, trade_league_name, trade_leagues)
from poe2_market import market_unit_art
from poe2_overlay_controls import AutoHideScrollbar, FlowRow
from poe2_overlay_theme_art import mix_color, theme_family

SAMPLES = tuple((step + .5) / 4 for step in range(4))


def _plan_theme(theme):
    """The HUD theme with the surfaces the planner's palette reads; older themes lack some of them."""
    field = getattr(theme, "field_color", theme.control)
    return SimpleNamespace(panel=theme.panel, desktop_panel=getattr(theme, "desktop_panel", ""), control=theme.control,
                           field_color=field, edge=getattr(theme, "edge", field),
                           active=getattr(theme, "active", theme.control), text=theme.text, accent=theme.accent)


def _family(app, *, heading=False):
    """The theme's font, as in the Blueprint planner; without a Runbook the neutral sans-serif font."""
    try:
        return theme_family(app, heading=heading) or "Segoe UI"
    except AttributeError:
        return "Segoe UI"


def _distance(x, y, start, end):
    (ax, ay), (bx, by) = start, end
    dx, dy = bx - ax, by - ay
    t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - ax - t * dx, y - ay - t * dy)


@lru_cache(maxsize=None)
def _tick_cover(size):
    """How much of each pixel the tick of a checked box covers."""
    first, middle, last = ((x * size, y * size) for x, y in ((.27, .52), (.44, .69), (.75, .32)))
    half = max(.75, size * .08)
    return tuple(tuple(sum(min(_distance(x + dx, y + dy, first, middle), _distance(x + dx, y + dy, middle, last)) <= half
                           for dx in SAMPLES for dy in SAMPLES) / 16 for x in range(size)) for y in range(size))


def _box_photo(master, size, radius, fill, edge, ground, *, tick=None, gap=0):
    """A rounded check box, ticked in the given colour, with room for its caption on the right."""
    grid = surface_grid(size, size, radius, fill, edge, ground)
    if tick:
        grid = tuple(tuple(mix_color(color, tick, hit) if hit else color for color, hit in zip(row, hits))
                     for row, hits in zip(grid, _tick_cover(size)))
    if gap:
        grid = tuple(row + (ground,) * gap for row in grid)
    return photo(master, grid)


class _LeagueMenu(PlanMenu):
    """The league menu in the planner's look; closing it like a tk.Menu."""

    def destroy(self):
        self.unpost()


def open_trade_dialog(parent, theme, language, px, app=None, *, listing=None, card=None, existing=None,
                      item_text=None, gear=None):
    guide = getattr(app, "current", None)
    if getattr(guide, "window", None) is not parent.winfo_toplevel():
        guide = None
    active = guide.lookup_dialog if guide else existing
    if active and active.winfo_exists():
        active.lift()
        active.focus_force()
        if item_text and (dialog := getattr(active, "trade_dialog", None)):
            dialog.load_item_text(item_text)
        return active
    dialog = TradeDialog(parent, listing, theme, language, px, app, card, guide=guide, gear=gear)
    if item_text:
        dialog.load_item_text(item_text)
    return dialog.window


def render_item_actions(parent, gear, theme, language, px, app=None, *, card=None, footer=False):
    """Copy and trade for an item. footer=True draws them as the website card's footer: small coloured words."""
    def text(de, en):
        return en if language == "en" else de

    clipboard_text = item_clipboard_text(gear)
    listing = trade_item(gear)
    if not clipboard_text and listing is None:
        return None

    if footer:
        from poe2_item_frame import ACTION_COLORS, CARD

        ground = CARD["footer"]
        actions = FlowRow(parent, bg=ground, gap=px(1))
    else:
        actions = FlowRow(parent, bg=theme.control, gap=px(4))
    field = getattr(theme, "field_color", theme.control)
    active = getattr(theme, "active", theme.control)

    def button(label, command, role="copy"):
        if footer:
            ink = ACTION_COLORS[role]
            return tk.Button(actions, text=label, command=command, bg=ground, fg=ink, bd=0, pady=px(4),
                             activebackground=CARD["hover"], activeforeground=ink, relief="flat",
                             highlightthickness=0, cursor="hand2", padx=px(8),
                             font=(getattr(app, "neutral_family", None) or "TkDefaultFont", -px(12), "bold"))
        return tk.Button(actions, text=label, command=command, bg=field, fg=theme.text, bd=0, pady=px(3),
                         activebackground=active, activeforeground=theme.text, relief="flat",
                         highlightthickness=1, highlightbackground=theme.control, highlightcolor=theme.accent,
                         cursor="hand2", padx=px(8))

    if clipboard_text:
        copy_label = text("Item kopieren", "Copy item")
        notice = None

        def reset_caption():
            nonlocal notice
            notice = None
            copied.config(text=copy_label)
            actions.reflow()

        def copy():
            nonlocal notice
            try:
                actions.clipboard_clear()
                actions.clipboard_append(clipboard_text)
            except tk.TclError:
                copied.config(text=text("Kopieren fehlgeschlagen", "Copy failed"))
            else:
                copied.config(text=text("Für PoB kopiert", "Copied for PoB"))
            actions.reflow()
            if notice:
                copied.after_cancel(notice)
            notice = copied.after(1400, reset_caption)

        copied = button(copy_label, copy)
        copied.bind("<Destroy>", lambda _: copied.after_cancel(notice) if notice else None)
    if listing:
        def open_dialog():
            actions.trade_dialog = open_trade_dialog(parent, theme, language, px, app, listing=listing, card=card,
                                                     existing=getattr(actions, "trade_dialog", None), gear=gear)

        button(text("Handel …", "Trade …"), open_dialog, "trade")
    actions.reflow()
    return actions


@dataclass
class _ModifierControls:
    modifier: TradeFilter
    checked: tk.BooleanVar
    minimum: tk.StringVar
    maximum: tk.StringVar
    tolerance: tk.StringVar
    details: ttk.Button
    inputs: list
    lock: ttk.Button | None = None
    roll: int | float | None = None
    saved_bounds: tuple[str, str] | None = None
    manual_bounds: bool = False
    updating: bool = False
    side: str = ""
    added: bool = False
    holder: tk.Frame | None = None


class TradeDialog:
    WIDTH = 710
    MIN_VIEWPORT_HEIGHT = 520
    CURRENCIES = (("exalted", "Exalted Orb", "Erhabene Sphäre"),
                  ("divine", "Divine Orb", "Göttliche Sphäre"),
                  ("chaos", "Chaos Orb", "Chaossphäre"),
                  ("annul", "Orb of Annulment", "Sphäre der Annullierung"))
    # Seller status as on the Trade site; Instant Buyout is what most listings use.
    STATUSES = (("securable", "Sofortkauf", "Instant Buyout"),
                ("available", "Sofortkauf & persönlich", "Instant Buyout and In Person"),
                ("onlineleague", "Persönlich (online in Liga)", "In Person (Online in League)"),
                ("online", "Persönlich (online)", "In Person (Online)"),
                ("any", "Beliebig", "Any"))
    LISTED = (("", "Gelistet: jederzeit", "Listed: any time"),
              ("1hour", "Gelistet: letzte Stunde", "Listed: last hour"),
              ("3hours", "Gelistet: letzte 3 Stunden", "Listed: last 3 hours"),
              ("12hours", "Gelistet: letzte 12 Stunden", "Listed: last 12 hours"),
              ("1day", "Gelistet: letzter Tag", "Listed: last day"),
              ("3days", "Gelistet: letzte 3 Tage", "Listed: last 3 days"),
              ("1week", "Gelistet: letzte Woche", "Listed: last week"),
              ("2weeks", "Gelistet: letzte 2 Wochen", "Listed: last 2 weeks"),
              ("1month", "Gelistet: letzter Monat", "Listed: last month"),
              ("2months", "Gelistet: letzte 2 Monate", "Listed: last 2 months"))
    RARITIES = (("normal", "Normal", "Normal"), ("magic", "Magisch", "Magic"), ("rare", "Selten", "Rare"),
                ("nonunique", "Beliebig", "Any"))
    SECTIONS = (("implicit", "Implizit", "Implicit"), ("Prefix", "Präfixe", "Prefixes"),
                ("Suffix", "Suffixe", "Suffixes"), ("other", "Weitere Mods", "Other modifiers"))
    # Item states as the game prints them; each narrows the search to listings in the same state.
    STATES = (("corrupted", "Verderbt", "Corrupted"), ("twice_corrupted", "Doppelt verderbt", "Twice Corrupted"),
              ("sanctified", "Geheiligt", "Sanctified"))
    CORRUPTED = "#e04848"
    # Tier column for rows the affix database does not rank.
    TIERS = {"implicit": ("Impl.", "Impl."), "corrupted": ("Verd.", "Corr."), "sanctified": ("Heil.", "Sanct.")}

    def __init__(self, parent, listing, theme, language, px, app, card, *, guide=None, gear=None):
        self.listing, self.card = listing, card
        # The item as imported; the website's crafting workbench takes its text.
        self.gear = gear
        self.theme, self.language, self.px, self.app = theme, language, px, app
        # The Blueprint planner's look: its palette, rounded controls and the theme's font.
        self.colors = colors = plan_palette(_plan_theme(theme))
        self.field, self.active, self.edge = colors.field, colors.tones["selected"][0], colors.line
        # Everything sits on cards; the window itself shows the planner's page colour.
        self.panel, self.shell = colors.card, colors.shell
        self.family, self.heading_family = _family(app), _family(app, heading=True)
        prefs = getattr(app, "prefs", {})
        self.previous_league = trade_league_name(prefs.get("item_trade_league"))
        # The first league of GGG's list when the league was saved; a new season puts its own league first.
        self.previous_season = trade_league_name(prefs.get("item_trade_season"))
        self.league_job = None
        self.request_job = None
        self.fit_job = None
        self.centered_at = None
        self.generation = 0
        self.league_touched = False
        self.next_cursor = None
        self.preview = None
        self.preview_card = None
        self.filter_rows = []
        self.show_empty = tk.BooleanVar(parent, value=bool(getattr(app, "prefs", {}).get("item_check_empty_affixes")))

        owner = parent.winfo_toplevel()
        window = self.window = tk.Toplevel(parent)
        window.trade_dialog = self
        window.withdraw()
        window.title(self.text("Ähnliches Item finden", "Find a similar item") if listing else
                     self.text("Item prüfen", "Check item"))
        if owner.winfo_viewable():
            window.transient(owner)
        if guide:
            window.attributes("-topmost", True)
        window.bind("<Escape>", lambda _: window.destroy())
        window.bind("<Destroy>", self._on_destroy, add="+")
        window.configure(bg=colors.shell)
        self.looks = PlanLooks.of(window, colors, self.family, max(1.0, px(100) / 100),
                                  heading_family=self.heading_family, native=getattr(app, "native", None))
        self._styles()

        self.available, pending = trade_leagues.snapshot(refresh=bool(getattr(app, "website_enabled", True)))
        season_league = None if pending else self._retire_previous_league()
        item_league = trade_league_name(listing.league) if listing else None
        default = item_league or self.previous_league or season_league or (self.available or ("Standard",))[0]
        self.league = tk.StringVar(window, value=default)
        self.league_draft = tk.StringVar(window)

        content = self.content = tk.Frame(window, bg=colors.shell)
        header = tk.Frame(content, bg=colors.bar, padx=px(16), pady=px(9))
        header.pack(fill="x")
        tk.Frame(content, bg=self.looks.edge_soft(colors.bar), height=max(1, px(1))).pack(fill="x")
        title = self._label(header, self.text("Item prüfen", "Check item"), bold=True, points=12)
        title.configure(font=(self.heading_family, 12, "bold"))
        title.pack(side="left")
        self._league_link(header)
        self.change_item = self._button(header, self.text("Item wechseln", "Change item"), self._toggle_import)

        self.actions = tk.Frame(content, bg=colors.bar)
        viewport = self.viewport = tk.Frame(content, bg=colors.shell)
        viewport.pack(fill="both", expand=True)
        viewport.columnconfigure(0, weight=1)
        viewport.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(viewport, bg=colors.shell, width=1, height=1, bd=0, highlightthickness=0,
                                yscrollincrement=px(18))
        self.canvas.grid(sticky="nsew")
        scroll = AutoHideScrollbar(viewport, orient="vertical", command=self.canvas.yview,
                                   style=self.looks.scrollbar(colors.shell))
        scroll.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=scroll.set)
        self.body = tk.Frame(self.canvas, bg=colors.shell, padx=px(12), pady=px(12))
        self.contents = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._body_configured)
        self.canvas.bind("<Configure>", self._canvas_configured)
        window.bind("<MouseWheel>", lambda e: self._scroll(e, -1 if e.delta > 0 else 1))
        window.bind("<Button-4>", lambda e: self._scroll(e, -1))
        window.bind("<Button-5>", lambda e: self._scroll(e, 1))
        window.bind("<KeyPress-Alt_L>", self._inspect_hovered, add="+")
        window.bind("<KeyPress-Alt_R>", self._inspect_hovered, add="+")

        self._item_import()
        self.form = tk.Frame(self.body, bg=colors.shell)
        self.form.pack(fill="x")
        # Dragging or resizing with the mouse lays the content out once on release.
        self.steady = SteadyLayout(window, content, getattr(app, "native", None))
        window.bind("<Configure>", self._moved_by_hand, add="+")
        if listing:
            self._render_item()
            focus = self.search_button
        else:
            self._toggle_import()
            focus = self.paste
        if pending:
            self.league_job = window.after(150, self._update_league_choices)
        self._show(owner)
        if guide:
            guide.track_lookup_dialog(window, keep_hud_for_item_check=True)
            focus.focus_force()
        else:
            focus.focus_set()

    def text(self, de, en):
        return en if self.language == "en" else de

    def _styles(self):
        """Footer buttons under their own names; everything else takes the planner's styles."""
        bar = self.colors.bar
        self._alias("Primary.Trade.TButton", self.looks.button("primary", bar, size=10))
        self._alias("Outline.Trade.TButton", self.looks.button("manage", bar, size=10))
        self.styles = self.looks.__dict__.setdefault("_trade_styles", {})

    def _alias(self, alias, source):
        style = self.looks.style
        style.layout(alias, style.layout(source))
        style.configure(alias, **style.configure(source))
        for option, states in style.map(source).items():
            style.map(alias, **{option: states})
        return alias

    def _named(self, key, kind):
        name = self.styles.get(key)
        return name, name is None and self.styles.setdefault(key, f"{self.looks.prefix}Trade{len(self.styles)}.{kind}")

    def _check(self, ground, color=None, *, points=10, bold=False, gap=True):
        """A check button with a rounded box that ticks in the accent colour."""
        colors, px = self.colors, self.px
        known, name = self._named(("check", ground, color, points, bold, gap), "TCheckbutton")
        if known:
            return known
        style, root = self.looks.style, self.looks.root
        size, radius, room = max(12, px(16)), max(3, px(4)), px(8) if gap else 0
        edge = mix_color(colors.line, colors.field, .35)
        hover = mix_color(edge, colors.accent, .55)
        ink = colors.tones["primary"][2]
        images = self.styles.setdefault("images", [])
        empty = _box_photo(root, size, radius, colors.field, edge, ground, gap=room)
        lit = _box_photo(root, size, radius, colors.field, hover, ground, gap=room)
        ticked = _box_photo(root, size, radius, colors.accent, colors.accent, ground, tick=ink, gap=room)
        ticked_lit = _box_photo(root, size, radius, mix_color(colors.accent, "#ffffff", .14),
                                mix_color(colors.accent, "#ffffff", .14), ground, tick=ink, gap=room)
        quiet = _box_photo(root, size, radius, mix_color(colors.field, ground, .5), mix_color(edge, ground, .5),
                           ground, gap=room)
        quiet_ticked = _box_photo(root, size, radius, mix_color(colors.accent, ground, .55),
                                  mix_color(colors.accent, ground, .55), ground, tick=mix_color(ink, ground, .3),
                                  gap=room)
        images.extend((empty, lit, ticked, ticked_lit, quiet, quiet_ticked))
        base = name.rsplit(".", 1)[0]
        style.element_create(f"{base}.box", "image", empty, ("disabled", "selected", quiet_ticked),
                             ("disabled", quiet), ("selected", "active", ticked_lit), ("selected", ticked),
                             ("active", lit), sticky="")
        flat, border = self.looks.image(ground, ground, ground, radius=0)
        style.element_create(f"{base}.ground", "image", flat, border=border, sticky="nsew", width=2, height=2)
        style.layout(name, [(f"{base}.ground", {"sticky": "nsew", "children": [
            ("Checkbutton.padding", {"sticky": "nsew", "children": [
                (f"{base}.box", {"side": "left", "sticky": ""}),
                ("Checkbutton.label", {"side": "left", "sticky": "nsew"})]})]})])
        color = color or colors.text
        style.configure(name, background=ground, foreground=color, padding=(0, px(2)),
                        font=(self.family, points, "bold" if bold else "normal"))
        style.map(name, foreground=[("disabled", colors.disabled), ("!disabled", color)],
                  background=[("!disabled", ground)])
        return name

    def _link(self, ground, color=None, *, points=10, bold=True):
        """Text that acts as a button: folding bars and listing titles."""
        colors = self.colors
        known, name = self._named(("link", ground, color, points, bold), "TButton")
        if known:
            return known
        style = self.looks.style
        flat, border = self.looks.image(ground, ground, ground, radius=0)
        base = name.rsplit(".", 1)[0]
        style.element_create(f"{base}.ground", "image", flat, border=border, sticky="nsew", width=2, height=2)
        style.layout(name, [(f"{base}.ground", {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        color = color or colors.text
        style.configure(name, background=ground, foreground=color, padding=0, anchor="w", relief="flat",
                        borderwidth=0, font=(self.family, points, "bold" if bold else "normal"))
        style.map(name, foreground=[("disabled", colors.disabled), ("active", colors.accent), ("!disabled", color)],
                  background=[("!disabled", ground)])
        return name

    def _caret(self, color=None):
        return self.looks.glyph("caret", color or self.colors.text)

    def _label(self, parent, value="", *, color=None, points=10, bold=False):
        return tk.Label(parent, text=value, anchor="w", justify="left", bg=parent.cget("bg"),
                        fg=color or self.theme.text, bd=0, padx=0, pady=0,
                        font=(self.family, points, "bold" if bold else "normal"))

    def _wrap(self, widget, reserve=0):
        def resize(event):
            width = max(1, event.width - reserve)
            if widget.winfo_pixels(widget["wraplength"]) != width:
                widget.configure(wraplength=width)
        widget.bind("<Configure>", resize)

    def _button(self, parent, title, action, *, role="", tone=None, points=9):
        """A rounded button of the planner: plain on the bars, a field-coloured one on cards."""
        ground = ground_of(parent)
        if tone is None:
            tone = {"Primary": "primary", "Outline": "manage"}.get(role) or (
                "plain" if ground in (self.colors.bar, self.colors.shell) else "card")
        return ttk.Button(parent, text=title, command=action, cursor="hand2",
                          style=self.looks.button(tone, ground, size=points),
                          padding=(self.px(10), self.px(3)))

    def _card(self, parent, *, pady=(0, 10)):
        """A section of the dialog: a rounded card on the page colour."""
        card = RoundCard(parent, self.looks, fill=self.colors.card, ground=self.colors.shell, padx=16, pady=13)
        card.pack(fill="x", pady=tuple(self.px(value) for value in pady))
        return card

    def _rule(self, parent, *, pady=0):
        tk.Frame(parent, bg=self.looks.edge_soft(ground_of(parent)), height=max(1, self.px(1))).pack(fill="x", pady=pady)

    def _combo(self, parent, values, *, variable=None, width=10, readonly=True):
        field = ttk.Combobox(parent, textvariable=variable, values=values, width=width,
                             state="readonly" if readonly else "normal", style=self.looks.combobox(ground_of(parent)),
                             font=(self.family, 10))
        if readonly:
            # Choices open the planner's own menu.
            self.looks.dropdown(field)
        else:
            # Typed suggestions stay; the arrow lists every choice in the dialog's colours.
            colors = self.colors
            dropdown = field.tk.call("ttk::combobox::PopdownWindow", field)
            field.tk.call(dropdown + ".f.l", "configure", "-background", colors.card, "-foreground", colors.text,
                          "-selectbackground", self.active, "-selectforeground", colors.accent,
                          "-highlightthickness", 0, "-borderwidth", 0, "-font", (self.family, 10))
        return field

    def _entry(self, parent, variable, *, width=8):
        return ttk.Entry(parent, textvariable=variable, width=width, style=self.looks.entry(ground_of(parent)),
                         font=(self.family, 10))

    def _field(self, label, widget):
        self._label(widget.master, label, color=self.colors.muted, points=9).pack(anchor="w")
        widget.pack(fill="x", pady=(self.px(3), 0))

    def _league_link(self, header):
        """The league reads like a link beside the title; leagues rarely change, so a click opens a short menu."""
        px, muted = self.px, getattr(self.theme, "muted", "#929292")
        self.league_dot = self._label(header, "·", color=muted, points=11)
        self.league_dot.pack(side="left", padx=px(7))
        link = self.league_link = self._label(header, color=self.theme.accent)
        link.configure(cursor="hand2", takefocus=True)
        link.pack(side="left")
        link.bind("<Enter>", lambda _: link.configure(font=(self.family, 10, "underline")))
        link.bind("<Leave>", lambda _: link.configure(font=(self.family, 10)))
        link.bind("<Button-1>", self._choose_league)
        link.bind("<Return>", self._choose_league)
        link.bind("<space>", self._choose_league)
        self.league_entry = self._entry(header, self.league_draft, width=22)
        self.league_entry.bind("<Return>", lambda _: self._finish_league(True))
        self.league_entry.bind("<Escape>", lambda _: self._finish_league(False))
        self.league_entry.bind("<FocusOut>", lambda _: self._finish_league(True))
        self.league.trace_add("write", self._show_league)
        self._show_league()

    def _show_league(self, *_):
        self.league_link.configure(text=self.league.get() or self.text("Liga wählen", "Choose league"))

    def _league_menu(self):
        menu = _LeagueMenu(self.window, self.looks, max_rows=12)
        choices = self._league_choices()
        for name in choices:
            menu.add_command(label=name, command=lambda name=name: self._pick_league(name))
        menu.current = choices.index(self.league.get()) if self.league.get() in choices else None
        menu.add_separator()
        menu.add_command(label=self.text("Andere Liga eingeben …", "Enter another league …"), command=self._edit_league)
        return menu

    def _pick_league(self, name):
        self.league.set(name)
        self._league_changed()

    def _choose_league(self, _=None):
        menu = self._league_menu()
        link = self.league_link
        try:
            menu.tk_popup(link.winfo_rootx(), link.winfo_rooty() + link.winfo_height() + self.px(4))
        finally:
            menu.grab_release()
        return "break"

    def _edit_league(self):
        self.league_draft.set(self.league.get())
        self.league_link.pack_forget()
        self.league_entry.pack(side="left", after=self.league_dot)
        self.league_entry.focus_set()
        self.league_entry.select_range(0, "end")

    def _finish_league(self, keep):
        if not self.league_entry.winfo_manager():
            return "break"
        name = trade_league_name(self.league_draft.get())
        self.league_entry.pack_forget()
        self.league_link.pack(side="left", after=self.league_dot)
        if keep and name and name != self.league.get():
            self.league.set(name)
            self._league_changed()
        return "break"

    def _league_changed(self):
        self.league_touched = True
        if self.listing and getattr(self, "results", None) is not None:
            self._invalidate_results()

    def _item_import(self):
        px, colors = self.px, self.colors
        self.importbox = RoundCard(self.body, self.looks, fill=colors.card, ground=colors.shell, padx=16, pady=13)
        box = self.importbox.body
        self._label(box, self.text("Gegenstand aus dem Spiel", "Item from game"), bold=True).pack(anchor="w")
        well = RoundCard(box, self.looks, fill=colors.field, ground=colors.card, padx=8, pady=6)
        well.pack(fill="x", pady=(px(6), 0))
        self.paste = tk.Text(well.body, bg=colors.field, fg=colors.text, insertbackground=colors.text,
                             height=3, width=1, wrap="word", highlightthickness=0, bd=0, relief="flat",
                             selectbackground=mix_color(colors.field, colors.accent, .35),
                             selectforeground=colors.text, font=(self.family, 9), padx=0, pady=0)
        self.paste.pack(fill="x")
        self._button(box, self.text("Aus Zwischenablage einfügen", "Paste from clipboard"),
                     self._paste_item).pack(anchor="w", pady=(px(8), 0))
        self.import_message = self._label(box, color=colors.muted, points=9)
        self.import_message.pack(fill="x", pady=(px(6), 0))
        self._wrap(self.import_message)
        self.paste.bind("<<Modified>>", self._accept_item)
        self.paste.bind("<<Paste>>", self._paste_item)

    def _paste_item(self, _=None):
        try:
            raw = self.paste.clipboard_get()
        except tk.TclError:
            self.import_message.configure(text=self.text("Die Zwischenablage enthält keinen Itemtext.",
                                                           "There is no item text on the clipboard."))
        else:
            self.paste.delete("1.0", "end")
            self.paste.insert("1.0", raw)
        return "break"

    def _toggle_import(self):
        if self.importbox.winfo_manager():
            self.importbox.pack_forget()
            return
        self.import_message.configure(text=self.text("Item im Spiel mit Strg+C kopieren und hier mit Strg+V einfügen.",
                                                       "Copy the item in game and paste it here."))
        self.paste.delete("1.0", "end")
        self.paste.edit_modified(False)
        self.importbox.pack(fill="x", before=self.form, pady=(0, self.px(10)))
        self.paste.focus_set()

    def _accept_item(self, _):
        if not self.paste.edit_modified():
            return
        self.paste.edit_modified(False)
        raw = self.paste.get("1.0", "end-1c").strip()
        if not raw:
            return
        gear = self._copied_gear(raw)
        listing = trade_item(gear) if gear else None
        if not listing:
            self.import_message.configure(text=self.text("Itemtext nicht erkannt. Kopiere das vollständige Item im Spiel.",
                                                           "Item text not recognized. Copy the full item in game."))
            return
        self.listing, self.gear = listing, gear
        self.card = item_card(gear, self.language)
        if league := trade_league_name(listing.league):
            self.league.set(league)
        self.importbox.pack_forget()
        self._render_item()
        self.canvas.yview_moveto(0)

    def load_item_text(self, raw):
        """Take an item the game just copied, as if it had been pasted, and search its price right away."""
        if not self.importbox.winfo_manager():
            self._toggle_import()
        self.paste.delete("1.0", "end")
        self.paste.insert("1.0", raw)
        self._accept_item(None)
        if not self.importbox.winfo_manager():
            self.search_button.invoke()

    @staticmethod
    def _copied_gear(raw):
        raw = raw.strip().lstrip("\ufeff").strip()
        if not raw or len(raw) > 32000 or not RARITY_HEADER.search(raw):
            return None
        return _pob_item(SimpleNamespace(text=raw))

    def _render_item(self):
        self.change_item.pack(side="right")
        self.generation += 1
        self._close_preview()
        for child in self.form.winfo_children():
            child.destroy()
        for child in self.actions.winfo_children():
            child.destroy()
        self.filter_rows.clear()
        self.open_bounds = None
        self.seen_offers = set()
        self.next_cursor = None
        self.base_values = market_trade_bases(self.listing, self.language)
        self.availability = tk.StringVar(self.window, value=self._choice_label(self.STATUSES[0]))
        rarity = self.listing.rarity if self.listing.rarity in ("normal", "magic", "rare") else "nonunique"
        self.rarity = tk.StringVar(self.window, value=self._choice_label(dict((row[0], row) for row in self.RARITIES)[rarity]))
        self.listed = tk.StringVar(self.window, value=self._choice_label(self.LISTED[0]))
        self.tolerance = tk.StringVar(self.window, value="10")
        self.currency = ""
        self.price_minimum = tk.StringVar(self.window)
        self.price_maximum = tk.StringVar(self.window)
        self.price_order = tk.StringVar(self.window, value=self.text("Günstigste zuerst", "Cheapest first"))
        item = self._card(self.form)
        self._item_header(item.body)
        self._filters(item.body)
        self._more_filters(self._card(self.form).body)
        self._offer_panel(self._card(self.form, pady=(0, 0)).body)
        self._footer()
        self._refresh_filters()
        self._summarize_more_filters()
        self.tolerance.trace_add("write", self._update_tolerance)
        for variable in (self.price_minimum, self.price_maximum, self.price_order, self.availability, self.listed):
            variable.trace_add("write", self._query_changed)
        self.rarity.trace_add("write", self._rarity_changed)

    def _choice_label(self, choice):
        return self.text(choice[1], choice[2])

    def _choice_key(self, choices, variable):
        label = variable.get()
        return next((choice[0] for choice in choices if label in choice[1:]), choices[0][0])

    def _rarity_key(self):
        return "" if self.listing.unique else self._choice_key(self.RARITIES, self.rarity)

    def _title_color(self):
        rarity = self._rarity_key()
        return rarity_color(rarity if rarity in ("normal", "magic", "rare") else self.listing.rarity or "normal")

    def _rarity_changed(self, *_):
        self.title_label.configure(fg=self._title_color())
        self._render_empty_slots()
        self._query_changed()

    def _item_header(self, parent):
        px = self.px
        hero = tk.Frame(parent, bg=self.panel)
        hero.pack(fill="x", pady=(0, px(8)))
        upper = tk.Frame(hero, bg=self.panel)
        upper.pack(fill="x")
        upper.columnconfigure(1, weight=1)
        card = self.card
        if card and card.icon and (art := build_icon(upper, card.icon, px(46))):
            picture = tk.Label(upper, bg=self.field, image=art, bd=0, padx=px(3), pady=px(3),
                               highlightbackground=self.looks.edge_soft(self.field), highlightthickness=1)
            picture.image = art
            picture.grid(row=0, column=0, rowspan=2, padx=(0, px(9)))
        title = card.base if card and card.base else self.listing.base
        if self.listing.unique and card and card.title and card.title != title:
            title = f"{card.title} · {title}"
        heading = self.title_label = self._label(upper, title, points=16)
        heading.configure(fg=self._title_color(), font=(self.heading_family, 16, "bold"))
        heading.grid(row=0, column=1, sticky="ew")
        self._wrap(heading)
        # The tolerance applies to every selected modifier; it sits beside the name as in the website's price check.
        cell = tk.Frame(upper, bg=self.panel)
        cell.grid(row=0, column=2, sticky="e", padx=(px(12), 0))
        self._field(self.text("Toleranz ± %", "Tolerance ± %"), self._entry(cell, self.tolerance, width=6))

    def _item_states(self, parent):
        """Corrupted or sanctified, only when the item says so; checked, the search keeps to the same state."""
        px, theme = self.px, self.theme
        self.state_filters = {}
        if not self.listing.states:
            return
        badges = tk.Frame(parent, bg=self.panel)
        badges.pack(fill="x", pady=(px(2), 0))
        for key, german, english in self.STATES:
            if key not in self.listing.states:
                continue
            color = theme.accent if key == "sanctified" else self.CORRUPTED
            checked = self.state_filters[key] = tk.BooleanVar(self.window, value=True)
            ttk.Checkbutton(badges, text=self.text(german, english), variable=checked, command=self._query_changed,
                            style=self._check(self.panel, color, points=9, bold=True), cursor="hand2",
                            takefocus=False).pack(side="left", padx=(0, px(14)))

    def _more_filters(self, parent):
        """Base, rarity, status, listing age, levels and item state stay folded, as in the website's price check."""
        px = self.px
        bar = tk.Frame(parent, bg=self.panel)
        bar.pack(fill="x")
        self.more_toggle = ttk.Button(bar, command=self._toggle_more_filters, style=self._link(self.panel),
                                      cursor="hand2", takefocus=False)
        self.more_toggle.pack(side="left")
        self.more_summary = self._label(bar, color=self.colors.muted, points=9)
        self.more_summary.pack(side="left", fill="x", expand=True, padx=(px(10), 0))
        self._wrap(self.more_summary)
        box = self.more_box = tk.Frame(parent, bg=self.panel)
        self.more_bar = bar
        self.base_field = None
        if len(self.base_values) > 1:
            cell = tk.Frame(box, bg=self.panel)
            cell.pack(fill="x", pady=(px(10), 0))
            self.base_field = self._combo(cell, tuple(label for _, label in self.base_values), width=19)
            self.base_field.current(0)
            self._field(self.text("Basis", "Base"), self.base_field)
            self.base_field.bind("<<ComboboxSelected>>", self._query_changed)
        self._scope(box)
        self._levels(box)
        self._item_states(box)
        self.initial_rarity = self.rarity.get()
        self._show_more_filters(bool(getattr(self.app, "prefs", {}).get("item_check_more_filters")))

    def _show_more_filters(self, shown):
        self.more_shown = shown
        caption = self.text("Weitere Filter", "More filters")
        self.more_toggle.configure(text=f"{caption}  {'▾' if shown else '▸'}")
        if shown:
            self.more_box.pack(fill="x", after=self.more_bar)
        else:
            self.more_box.pack_forget()
        self._summarize_more_filters()

    def _toggle_more_filters(self):
        self._show_more_filters(not self.more_shown)
        if hasattr(self.app, "save_preferences"):
            self.app.save_preferences(item_check_more_filters=self.more_shown)

    def _summarize_more_filters(self):
        """While folded, the bar names the filters that still narrow the search."""
        summary = getattr(self, "more_summary", None)
        if summary is None:
            return
        parts = []
        if self.base_field and self.base_field.current() > 0:
            parts.append(self.base_field.get())
        if not self.listing.unique and self.rarity.get() != self.initial_rarity:
            parts.append(self.rarity.get())
        if self._choice_key(self.STATUSES, self.availability) != self.STATUSES[0][0]:
            parts.append(self.availability.get())
        if self._choice_key(self.LISTED, self.listed):
            parts.append(self.listed.get())
        for key, german, english in self.LEVELS:
            checked, lower, upper = self.level_filters[key]
            if checked.get():
                bounds = f"{lower.get().strip() or '…'}–{upper.get().strip() or '…'}"
                parts.append(f"{self.text(german, english)} {bounds}")
        parts.extend(self.text(german, english) for key, german, english in self.STATES
                     if key in self.state_filters and self.state_filters[key].get())
        summary.configure(text="" if self.more_shown else " · ".join(parts))

    def _scope(self, parent):
        px = self.px
        scope = tk.Frame(parent, bg=self.panel)
        scope.pack(fill="x", pady=(px(10), px(10)))
        for column, label in enumerate((self.text("Seltenheit", "Rarity"), "Status",
                                        self.text("Gelistet", "Listed"))):
            scope.columnconfigure(column, weight=1, uniform="scope")
            cell = tk.Frame(scope, bg=self.panel)
            cell.grid(row=0, column=column, sticky="new", padx=(0 if column == 0 else px(10), 0))
            if column == 0:
                if self.listing.unique:
                    # A unique is searched by its name; its rarity stays as it is.
                    fixed = self.text("Relikt", "Relic") if self.listing.rarity == "relic" else self.text("Einzigartig", "Unique")
                    self.rarity.set(fixed)
                    widget = self.rarity_field = self._combo(cell, (fixed,), variable=self.rarity, width=12)
                    widget.configure(state="disabled")
                else:
                    widget = self.rarity_field = self._combo(cell, tuple(map(self._choice_label, self.RARITIES)),
                                                             variable=self.rarity, width=12)
            elif column == 1:
                widget = self._combo(cell, tuple(map(self._choice_label, self.STATUSES)),
                                     variable=self.availability, width=16)
            else:
                widget = self._combo(cell, tuple(map(self._choice_label, self.LISTED)), variable=self.listed,
                                     width=16)
            self._field(label, widget)

    LEVELS = (("item_level", "Gegenstandsstufe", "Item level"),
              ("required_level", "Benötigte Stufe", "Required level"))

    def _levels(self, parent):
        """Detected item and equip levels; each range filters the search once it is turned on or edited."""
        px = self.px
        box = tk.Frame(parent, bg=self.panel)
        box.pack(fill="x", pady=(0, px(8)))
        detected = {"item_level": self.listing.item_level, "required_level": self.listing.required_level}
        self.level_filters = {}
        for column, (key, german, english) in enumerate(self.LEVELS):
            box.columnconfigure(column, weight=1, uniform="levels")
            tile = tk.Frame(box, bg=self.panel)
            tile.grid(row=0, column=column, sticky="new", padx=(0 if column == 0 else px(10), 0))
            value = detected[key]
            caption = self.text(german, english) + (f" ({self.text('Item', 'item')}: {value})" if value else "")
            checked = tk.BooleanVar(self.window, value=False)
            ttk.Checkbutton(tile, text=caption, variable=checked, command=self._query_changed,
                            style=self._check(self.panel), cursor="hand2",
                            takefocus=False).pack(fill="x", pady=(0, px(3)))
            # Comparable listings: at least this item level, equippable no later than this item.
            lower = tk.StringVar(self.window, value=str(value) if value and key == "item_level" else "")
            upper = tk.StringVar(self.window, value=str(value) if value and key == "required_level" else "")
            fields = tk.Frame(tile, bg=self.panel)
            fields.pack(fill="x")
            for label, variable in (("Min", lower), ("Max", upper)):
                cell = tk.Frame(fields, bg=self.panel)
                cell.pack(side="left", padx=(0, px(6)))
                self._field(label, self._entry(cell, variable, width=6))
                variable.trace_add("write", lambda *_, checked=checked: self._level_edited(checked))
            self.level_filters[key] = (checked, lower, upper)

    def _level_edited(self, checked):
        checked.set(True)
        self._query_changed()

    def _level_ranges(self):
        ranges = {key: (lower.get().strip(), upper.get().strip())
                  for key, (checked, lower, upper) in self.level_filters.items() if checked.get()}
        try:
            for levels in ranges.values():
                market_level_bounds(levels)
        except ValueError:
            raise ValueError(self.text("Stufen sind ganze Zahlen von 1 bis 100, Min nicht über Max.",
                                       "Levels are whole numbers from 1 to 100, with min not above max.")) from None
        return ranges

    def _league_choices(self):
        saved = (self.listing.league, self.previous_league, self.league.get())
        names = [name for value in saved if (name := trade_league_name(value))]
        return tuple(dict.fromkeys((*self.available, *names)))

    def _retire_previous_league(self):
        """The saved league gives way to the new season's league once GGG's live list is in: when the saved
        league has ended, or a new league leads the list since it was saved. Hardcore stays Hardcore."""
        previous, available = self.previous_league, self.available
        if not previous or not available or not trade_leagues.live:
            return None
        if previous in available and self.previous_season in ("", available[0]):
            return None
        self.previous_league = None
        hardcore = tuple(name for name in available if name.casefold().startswith(("hc ", "hardcore")))
        return hardcore[0] if hardcore and previous.casefold().startswith(("hc ", "hardcore")) else available[0]

    def _update_league_choices(self):
        self.available, pending = trade_leagues.snapshot()
        self.league_job = self.window.after(150, self._update_league_choices) if pending else None
        if pending:
            return
        season_league = self._retire_previous_league()
        item_league = self.listing.league if self.listing else None
        if not self.previous_league and not item_league and not self.league_touched and self.available:
            self.league.set(season_league or self.available[0])
            if self.listing:
                self._invalidate_results()


    def _filters(self, parent):
        px, theme = self.px, self.theme
        rows = market_trade_filters(self.listing)
        self._rule(parent, pady=(px(10), px(10)))
        heading = tk.Frame(parent, bg=self.panel)
        heading.pack(fill="x")
        self._label(heading, self.text("Modifikatoren", "Modifiers"), bold=True).pack(side="left")
        if not self.listing.unique:
            Switch(heading, self.looks, self.text("Leere Affixe einblenden", "Show empty affixes"), self.show_empty,
                   self._toggle_empty).pack(side="right")
        self.mod_box = tk.Frame(parent, bg=self.panel)
        self.mod_box.pack(fill="x", pady=(px(3), 0))
        self.affix_details = market_affix_details(self.listing)
        self.affix_sections = {}
        for key, german, english in self.SECTIONS:
            section = tk.Frame(self.mod_box, bg=self.panel)
            if key != "implicit":
                # The implicit stands right below the heading; the other groups open with a labelled divider.
                self._rule(section, pady=(px(7), px(5)))
                self._label(section, self.text(german, english).upper(), bold=True, points=8,
                            color=self.colors.muted).pack(anchor="w", pady=(0, px(2)))
            section.rows = tk.Frame(section, bg=self.panel)
            section.rows.pack(fill="x")
            section.empty = tk.Frame(section, bg=self.panel)
            section.empty.pack(fill="x")
            self.affix_sections[key] = section
        for row in rows:
            side = self._section_of(row)
            self._filter_row(self.affix_sections[side].rows, row, side=side)
        self._render_empty_slots()
        count = market_trade_unmatched(self.listing)
        if count:
            unknown = tk.Frame(parent, bg=self.panel)
            unknown.pack(fill="x", pady=(px(8), 0))
            content = tk.Frame(unknown, bg=self.panel)
            toggle = self._button(unknown, self.text(f"Ohne eindeutigen Handelsfilter ({count})",
                                                     f"No verified trade filter ({count})"),
                                  lambda: content.pack_forget() if content.winfo_manager() else content.pack(fill="x"))
            toggle.configure(image=self._caret(), compound="right")
            toggle.pack(anchor="w")
            matched = Counter(row.text for row in rows)
            for _, line in self.listing.market_modifiers or ():
                if matched[line]:
                    matched[line] -= 1
                else:
                    label = self._label(content, _display_line(line, self.language), points=9)
                    label.pack(fill="x")
                    self._wrap(label)

    def _section_of(self, row):
        return self.affix_details.get(row.id, ("other", ""))[0]

    def _tier_text(self, tier):
        muted = self.colors.muted
        if type(tier) is int:
            return f"T{tier}", self.theme.text
        if tier in self.TIERS:
            color = self.CORRUPTED if tier == "corrupted" else self.theme.accent if tier == "sanctified" else muted
            return self.text(*self.TIERS[tier]), color
        return ("–" if tier is None else ""), muted

    def _row_start(self, tile, checked, tier):
        """Checkbox and tier column, shared by modifier rows and free slots so their texts line up."""
        px = self.px
        tile.columnconfigure(1, minsize=px(42))
        tile.columnconfigure(2, weight=1)
        toggle = ttk.Checkbutton(tile, variable=checked, command=self._query_changed,
                                 style=self._check(self.panel, gap=False), cursor="hand2" if checked else "",
                                 state="normal" if checked else "disabled", takefocus=False)
        toggle.grid(row=0, column=0, sticky="w", pady=px(3))
        text, color = self._tier_text(tier)
        tk.Label(tile, text=text, anchor="w", bg=self.panel, fg=color, bd=0, padx=0, pady=0,
                 font=(self.family, 9, "bold")).grid(row=0, column=1, sticky="w", padx=(px(5), px(4)))
        return toggle

    def _arrange_sections(self):
        for key, _, _ in self.SECTIONS:
            section = self.affix_sections[key]
            section.pack_forget()
            if section.rows.winfo_children() or section.empty.winfo_children():
                section.pack(fill="x")

    def _toggle_empty(self):
        self._render_empty_slots()
        if hasattr(self.app, "save_preferences"):
            self.app.save_preferences(item_check_empty_affixes=self.show_empty.get())

    def _render_empty_slots(self):
        """Free prefix and suffix slots up to the chosen rarity, each ready for a modifier from the affix database."""
        if not hasattr(self, "affix_sections"):
            return
        rarity = self._rarity_key()
        limit = AFFIX_LIMITS.get(rarity, 3) if rarity else 0
        for side in ("Prefix", "Suffix"):
            box = self.affix_sections[side].empty
            for child in box.winfo_children():
                child.destroy()
            if not self.show_empty.get():
                continue
            used = sum(controls.side == side for controls in self.filter_rows)
            choices = market_affix_choices(self.listing, side, self.language)
            for _ in range(max(0, limit - used) if choices else 0):
                self._empty_slot(box, side, choices)
        self._arrange_sections()

    def _empty_slot(self, parent, side, choices):
        px, theme = self.px, self.theme
        muted = self.colors.muted
        holder = tk.Frame(parent, bg=self.panel)
        holder.pack(fill="x")
        tile = tk.Frame(holder, bg=self.panel)
        tile.pack(fill="x", pady=px(1))
        self._row_start(tile, None, "")
        caption = self.text("Freies Präfix", "Open prefix") if side == "Prefix" else self.text("Freies Suffix", "Open suffix")
        self._label(tile, caption, color=muted).grid(row=0, column=2, sticky="w")
        labels = tuple(row.text for row in choices)
        hint = self.text("+ Mod hinzufügen …", "+ Add modifier …")
        field = holder.field = self._combo(tile, labels, width=38, readonly=False)
        field.set(hint)
        field.configure(foreground=muted)
        field.grid(row=0, column=3, columnspan=3, sticky="e")
        # Suggestions while typing; the arrow still lists every modifier of this side.
        hints = holder.hints = tk.Frame(tile, bg=self.field, highlightthickness=1,
                                        highlightbackground=self.looks.edge_soft(self.field))
        shown = SimpleNamespace(rows=(), index=0)

        def matching(text):
            words = text.casefold().split()
            rows = [row for row in choices if words and all(word in row.text.casefold() for word in words)]
            # Whole words first, then the shortest text: "leben" lists "+# zu maximalem Leben" before longer lines.
            return sorted(rows, key=lambda row: (sum(f" {word}" not in f" {row.text.casefold()}" for word in words),
                                                 len(row.text)))

        def mark(position):
            shown.index = position
            for index, label in enumerate(hints.winfo_children()):
                label.configure(bg=self.active if index == position else self.field)

        def show(rows):
            if not hints.winfo_exists():
                return
            for child in hints.winfo_children():
                child.destroy()
            shown.rows, shown.index = tuple(rows[:8]), 0
            if not shown.rows:
                hints.grid_remove()
                return
            for position, row in enumerate(shown.rows):
                label = tk.Label(hints, text=row.text, anchor="w", bg=self.field, fg=theme.text, bd=0,
                                 padx=px(7), pady=px(3), font=(self.family, 10), cursor="hand2")
                label.pack(fill="x")
                label.bind("<Button-1>", lambda _, row=row: choose(row))
                label.bind("<Enter>", lambda _, position=position: mark(position))
            mark(0)
            hints.grid(row=1, column=3, columnspan=3, sticky="ew", pady=(px(2), 0))

        def choose(row):
            self.window.after_idle(lambda: self._add_affix(side, row))

        def focus_in(_):
            if field.get() == hint:
                field.set("")
                field.configure(foreground=theme.text)

        def focus_out(_):
            show(())
            if field.winfo_exists() and not field.get().strip():
                field.set(hint)
                field.configure(foreground=muted)

        def typed(event):
            if event.keysym not in ("Up", "Down", "Return", "KP_Enter", "Escape", "Tab"):
                show(matching(field.get()))

        def move(step):
            if not shown.rows:
                return None  # The combobox opens its full list instead.
            mark((shown.index + step) % len(shown.rows))
            return "break"

        def pick(_=None):
            text = field.get().strip()
            row = shown.rows[shown.index] if shown.rows else next(
                (row for row in choices if row.text == text), None) or next(iter(matching(text)), None)
            if row:
                choose(row)
            return "break"

        def close(_):
            if shown.rows:
                show(())
                return "break"
            return None

        field.bind("<FocusIn>", focus_in, add="+")
        field.bind("<FocusOut>", focus_out, add="+")
        field.bind("<KeyRelease>", typed, add="+")
        field.bind("<Down>", lambda _: move(1))
        field.bind("<Up>", lambda _: move(-1))
        field.bind("<Escape>", close)
        field.bind("<<ComboboxSelected>>", pick, add="+")
        field.bind("<Return>", pick, add="+")
        field.bind("<KP_Enter>", pick, add="+")

    def _add_affix(self, side, row):
        known = next((controls for controls in self.filter_rows if controls.modifier.id == row.id), None)
        if known:
            known.checked.set(True)
        else:
            self._filter_row(self.affix_sections[side].rows, row, side=side, added=True)
        self._render_empty_slots()
        self._query_changed()

    def _remove_affix(self, controls):
        if self.open_bounds and self.open_bounds.master.master is controls.holder:
            self.open_bounds = None
        self.filter_rows.remove(controls)
        controls.holder.destroy()
        self._render_empty_slots()
        self._query_changed()

    def _filter_row(self, parent, row, *, side="", added=False):
        theme, px = self.theme, self.px
        holder = tk.Frame(parent, bg=self.panel)
        holder.pack(fill="x")
        tile = tk.Frame(holder, bg=self.panel)
        tile.pack(fill="x", pady=px(1))
        checked = tk.BooleanVar(self.window, value=row.selected)
        toggle = self._row_start(tile, checked, "" if added else self.affix_details.get(row.id, ("other", ""))[1])
        caption = self._label(tile, _display_line(row.text, self.language))
        caption.configure(cursor="hand2")
        caption.grid(row=0, column=2, sticky="ew")
        caption.bind("<Button-1>", lambda _: toggle.invoke())
        self._wrap(caption)
        bounds = RoundCard(tile, self.looks, fill=self.colors.rail, ground=self.panel, padx=10, pady=9)
        lo, hi, override = (tk.StringVar(self.window) for _ in range(3))
        adjust = self._button(tile, "", lambda: self._toggle_bounds(bounds))
        adjust.configure(width=0, image=self._caret(), compound="right", padding=(px(8), px(2)))
        adjust.grid(row=0, column=3, sticky="e", padx=(px(6), 0))
        controls = _ModifierControls(row, checked, lo, hi, override, adjust, [], side=side, added=added, holder=holder)
        self.filter_rows.append(controls)
        if added:
            # Added from the affix database: no roll of this item to lock, but it can go again.
            remove = self._button(tile, "", lambda: self._remove_affix(controls))
            remove.image = hud_icon(remove, "close", px(12), self.colors.text)
            remove.configure(image=remove.image, padding=(px(6), px(4)))
            remove.grid(row=0, column=5, sticky="e", padx=(px(4), 0))
        self._set_bounds(controls)
        if "|" not in row.id:
            for label, variable in (("Min", lo), ("Max", hi), ("± %", override)):
                if variable is override and not (lo.get() or hi.get()):
                    continue
                cell = tk.Frame(bounds.body, bg=self.colors.rail)
                cell.pack(side="left", anchor="s", padx=(0, px(8)))
                entry = self._entry(cell, variable, width=7)
                self._field(label, entry)
                controls.inputs.append(entry)
            exact_low, exact_high = market_trade_bounds(row, 0)
            if exact_low is not None and exact_low == exact_high:
                controls.roll = exact_low
                controls.lock = self._button(tile, "", lambda: self._toggle_lock(controls))
                controls.lock.configure(padding=(px(8), px(2)))
                controls.lock.grid(row=0, column=4, sticky="e", padx=(px(4), 0))
            reset = self._button(bounds.body, self.text("Standard", "Default"), lambda: controls.tolerance.set(""))
            reset.pack(side="left", anchor="s")
            controls.inputs.append(reset)
        only = self._button(bounds.body, self.text("Nur diesen Mod", "Only this modifier"),
                            lambda: self._only_filter(checked))
        only.pack(side="left", anchor="s", padx=(px(6), 0))
        override.trace_add("write", lambda *_: self._update_row_tolerance(controls))
        for value in (lo, hi):
            value.trace_add("write", lambda *_: self._bounds_edited(controls))

    def _toggle_bounds(self, bounds):
        if self.open_bounds:
            self.open_bounds.grid_remove()
        self.open_bounds = None if bounds is self.open_bounds else bounds
        if self.open_bounds:
            self.open_bounds.grid(row=1, column=0, columnspan=6, sticky="ew", pady=(self.px(5), self.px(4)))

    def _only_filter(self, chosen):
        for controls in self.filter_rows:
            controls.checked.set(controls.checked is chosen)
        self._query_changed()

    def _number(self, number):
        if number is None:
            return ""
        value = f"{number:g}"
        return value.replace(".", ",") if self.language != "en" else value

    def _write_bounds(self, controls, lower, upper):
        controls.updating = True
        try:
            controls.minimum.set(lower)
            controls.maximum.set(upper)
        finally:
            controls.updating = False

    def _set_bounds(self, controls):
        percent = controls.tolerance.get().strip() or self.tolerance.get()
        try:
            lower, upper = market_trade_bounds(controls.modifier, percent)
        except ValueError:
            return False
        self._write_bounds(controls, self._number(lower), self._number(upper))
        return True

    def _update_tolerance(self, *_):
        for controls in self.filter_rows:
            if controls.saved_bounds is None and not controls.manual_bounds and not controls.tolerance.get().strip():
                self._set_bounds(controls)
        self._query_changed()

    def _update_row_tolerance(self, controls):
        if controls.updating:
            return
        if self._set_bounds(controls):
            controls.manual_bounds = False
        self._query_changed()

    def _bounds_edited(self, controls):
        if not controls.updating:
            controls.manual_bounds = True
            if controls.tolerance.get():
                controls.updating = True
                try:
                    controls.tolerance.set("")
                finally:
                    controls.updating = False
            self._query_changed()

    def _toggle_lock(self, controls):
        saved = controls.saved_bounds
        if saved is not None:
            controls.saved_bounds = None
            if controls.manual_bounds or not self._set_bounds(controls):
                self._write_bounds(controls, *saved)
        else:
            controls.saved_bounds = controls.minimum.get(), controls.maximum.get()
            roll = self._number(controls.roll)
            self._write_bounds(controls, roll, roll)
        self._query_changed()

    def _refresh_filters(self):
        for controls in self.filter_rows:
            lower, upper = controls.minimum.get(), controls.maximum.get()
            value = lower if lower == upper else f"{lower or '…'}–{upper or '…'}"
            controls.details.configure(text=value or self.text("Optionen", "Options"))
            locked = controls.saved_bounds is not None
            checked = controls.checked.get()
            if lock := controls.lock:
                caption = self.text("Fixiert", "Locked") if locked else self.text("Fix", "Lock")
                symbol = "locked" if locked else "unlocked"
                if getattr(lock, "symbol", "") != symbol:
                    lock.symbol = symbol
                    lock.image = hud_icon(lock, symbol, self.px(14), self.theme.accent if locked else self.theme.text)
                lock.configure(text=caption, image=lock.image, compound="left", width=8,
                               style=self.looks.button("selected" if locked else "card", self.panel, size=9),
                               state="normal" if checked else "disabled")
            for entry in controls.inputs:
                entry.configure(state="normal" if checked and not locked else "disabled")
        selected = sum(controls.checked.get() for controls in self.filter_rows)
        count = f"{selected} / {len(self.filter_rows)}"
        self.count.configure(text=f"{count} " + self.text("Mods gewählt", "mods selected"))

    def _offer_panel(self, parent):
        px = self.px
        self._label(parent, self.text("Passende Angebote", "Matching listings"), bold=True).pack(anchor="w")
        controls = tk.Frame(parent, bg=self.panel)
        controls.pack(fill="x", pady=(px(9), 0))
        units = tk.Frame(controls, bg=self.panel)
        units.pack(side="left", fill="y")
        self.unit_buttons = {}
        kinds = (("", "", ""), *self.CURRENCIES)
        for position, (ident, unit, german) in enumerate(kinds):
            art = build_icon(units, market_unit_art(unit), px(22)) if ident else None
            title = self.text(german, unit) if ident else self.text("Alle", "All")
            segment = "start" if position == 0 else "end" if position == len(kinds) - 1 else "middle"
            button = ttk.Button(units, text=title, image=art or "", compound="image" if art else "text",
                                command=lambda ident=ident: self._pick_currency(ident), cursor="hand2",
                                takefocus=False, style=self._unit_style(not ident, segment),
                                padding=(px(9), px(3)) if art else (px(12), px(3)))
            button.image, button.segment = art, segment
            button.pack(side="left", fill="y")
            self.unit_buttons[ident] = button
        self._combo(controls, (self.text("Günstigste zuerst", "Cheapest first"),
                               self.text("Teuerste zuerst", "Most expensive first")),
                    variable=self.price_order, width=17).pack(side="right")

        self.limits = tk.Frame(parent, bg=self.panel)
        for label, variable in ((self.text("Min. Preis", "Min. price"), self.price_minimum),
                                (self.text("Max. Preis", "Max. price"), self.price_maximum)):
            cell = tk.Frame(self.limits, bg=self.panel)
            cell.pack(side="left", padx=(0, px(10)))
            self._field(label, self._entry(cell, variable))
        status_area = self.status_area = tk.Frame(parent, bg=self.panel)
        status_area.pack(fill="x", pady=(px(10), 0))
        self.results = tk.Frame(status_area, bg=self.panel)
        self.results.pack(fill="x")
        self.message = self._label(status_area, self._initial_message(), color=self.colors.muted)
        self.message.pack(fill="x")
        self._wrap(self.message)
        self.more = self._button(status_area, self.text("Weitere Angebote anzeigen", "Show more listings"),
                                 lambda: self._search_offers(self.next_cursor))

    def _unit_style(self, chosen, segment):
        return self.looks.button("selected" if chosen else "card", self.panel, size=9, segment=segment)

    def _initial_message(self):
        return self.text("Starte die Suche, um Angebote zu laden.", "Start a search to load listings.")

    def _pick_currency(self, ident):
        if ident == self.currency:
            return
        self.currency = ident
        for key, button in self.unit_buttons.items():
            button.configure(style=self._unit_style(key == ident, button.segment))
        if ident:
            self.limits.pack(fill="x", before=self.status_area, pady=(self.px(8), 0))
        else:
            self.limits.pack_forget()
        self.price_minimum.set("")
        self.price_maximum.set("")
        self._query_changed()

    def _footer(self):
        px = self.px
        self.actions.pack(side="bottom", fill="x", before=self.viewport)
        tk.Frame(self.actions, bg=self.looks.edge_soft(self.colors.bar), height=max(1, px(1))).pack(fill="x")
        footer = tk.Frame(self.actions, bg=self.colors.bar, padx=px(16), pady=px(9))
        footer.pack(fill="x")
        padding = (px(14), px(5))
        self.search_button = ttk.Button(footer, text=self.text("Angebote suchen", "Search listings"),
                                        command=self._search_offers, style="Primary.Trade.TButton", cursor="hand2",
                                        padding=padding)
        self.search_button.pack(side="right")
        if self.request_job is not None:
            self.search_button.configure(state="disabled")
        ttk.Button(footer, text=self.text("PoE2 Trade öffnen ↗", "Open PoE2 Trade ↗"), command=self._open_trade,
                   style="Outline.Trade.TButton", cursor="hand2", padding=padding).pack(side="right", padx=(0, px(8)))
        self.crafter_button = None
        if self.gear and crafter_url(self.gear, self.language):
            self.crafter_button = ttk.Button(footer, text=self.text("Im Crafter öffnen ↗", "Open in crafter ↗"),
                                             command=self._open_crafter, style="Outline.Trade.TButton", cursor="hand2",
                                             padding=padding)
            self.crafter_button.pack(side="right", padx=(0, px(8)))
        self.count = self._label(footer, color=self.colors.muted)
        self.count.pack(side="left")

    def _query_changed(self, *_):
        self._refresh_filters()
        self._summarize_more_filters()
        self._invalidate_results()

    def _invalidate_results(self):
        self.generation += 1
        self.next_cursor = None
        self.seen_offers.clear()
        self._close_preview()
        for child in self.results.winfo_children():
            child.destroy()
        self.more.pack_forget()
        self._status(self._initial_message())

    def _criteria(self):
        league = trade_league_name(self.league.get())
        if not league:
            self._edit_league()
            raise ValueError(self.text("Gib den Namen deiner Liga ein.", "Enter the name of your league."))
        enabled = [controls for controls in self.filter_rows if controls.checked.get()]
        if any(controls.saved_bounds is None and not controls.manual_bounds and controls.tolerance.get().strip()
               and not self._valid_tolerance(controls.tolerance.get()) for controls in enabled):
            raise ValueError(self.text("Die Toleranz muss zwischen 0 und 100 liegen.", "Tolerance must be between 0 and 100."))
        selected = {controls.modifier.id for controls in enabled}
        bounds = {controls.modifier.id: (controls.minimum.get(), controls.maximum.get()) for controls in enabled}
        base = self.base_values[self.base_field.current()][0] if self.base_field else None
        levels = self._level_ranges()
        try:
            query = market_search_payload(self.listing, selected, self.tolerance.get(), base=base,
                                          status=self._choice_key(self.STATUSES, self.availability), bounds=bounds,
                                          rarity=self._rarity_key(), listed=self._choice_key(self.LISTED, self.listed),
                                          extra=tuple(controls.modifier for controls in enabled if controls.added),
                                          states=tuple(key for key, checked in self.state_filters.items()
                                                       if checked.get()),
                                          currency=self.currency, minimum=self.price_minimum.get(),
                                          maximum=self.price_maximum.get(),
                                          sort="asc" if self.price_order.get() == self.text("Günstigste zuerst",
                                              "Cheapest first") else "desc",
                                          item_level=levels.get("item_level"),
                                          required_level=levels.get("required_level"))
        except ValueError:
            raise ValueError(self.text("Prüfe Toleranz, Suchfilter und Preisgrenzen.",
                                       "Check tolerance, filters and price limits.")) from None
        return league, query

    @staticmethod
    def _valid_tolerance(value):
        try:
            return 0 <= float(value.replace(",", ".")) <= 100
        except ValueError:
            return False

    def _status(self, message):
        self.message.configure(text=message)
        if message:
            if not self.message.winfo_manager():
                self.message.pack(fill="x", after=self.results)
        else:
            self.message.pack_forget()

    def _open_trade(self):
        try:
            league, query = self._criteria()
            uri = market_trade_url(league, query)
        except ValueError as error:
            self._status(str(error))
            return
        if not self._open_browser(uri):
            return
        season = self.available[0] if trade_leagues.live and self.available else self.previous_season
        if hasattr(self.app, "save_preferences") and (self.previous_league, self.previous_season) != (league, season):
            try:
                self.app.save_preferences(item_trade_league=league, **({"item_trade_season": season} if season else {}))
            except OSError:
                self._status(self.text("Die Liga konnte nicht gespeichert werden.", "Could not save the league."))
            else:
                self.previous_league, self.previous_season = league, season

    def _open_crafter(self):
        """The item in the crafting workbench on buildschmiede.de, as pasted there."""
        if uri := crafter_url(self.gear or {}, self.language):
            self._open_browser(uri)

    def _open_browser(self, uri):
        try:
            opened = webbrowser.open(uri)
        except webbrowser.Error:
            opened = False
        if not opened:
            self._status(self.text("Der Browser konnte nicht geöffnet werden.", "Could not open the browser."))
        return opened


    def _search_offers(self, cursor=None):
        if self.request_job is not None:
            return
        if not getattr(self.app, "website_enabled", True):
            self._status(self.text("Website-Inhalte sind in den Optionen ausgeschaltet.",
                                   "Website content is turned off in settings."))
            return
        try:
            league, query = self._criteria()
        except ValueError as error:
            self._status(str(error))
            return
        if cursor is None:
            self._invalidate_results()
        generation = self.generation
        outcome = SimpleQueue()
        self.more.configure(state="disabled")
        self.search_button.configure(state="disabled")
        self._status(self.text("Angebote werden gesucht …", "Searching listings …"))

        def load():
            # GGG's Trade API, asked from this computer; the website takes no part in it.
            try:
                outcome.put((fetch_trade_offers(league, query, cursor=cursor), None))
            except TradeOfferError as error:
                outcome.put((None, error))
            except (OSError, ValueError):
                outcome.put((None, TradeOfferError("source_unavailable")))

        def poll():
            try:
                result, error = outcome.get_nowait()
            except Empty:
                self.request_job = self.window.after(80, poll)
                return
            self.request_job = None
            self.search_button.configure(state="normal")
            self.more.configure(state="normal")
            if generation != self.generation:
                return
            if error:
                self._offer_error(error.code, error.retry_after)
                return
            page = result
            outside = self._publish_offers(page, self._offer_levels(query))
            self.next_cursor = page.next_cursor if page.next_cursor != cursor else None
            if self.next_cursor:
                self.more.pack(fill="x", pady=(self.px(5), 0))
            else:
                self.more.pack_forget()
            notes = []
            if outside:
                notes.append(self.text(f"{outside} Angebote liegen außerhalb der gewählten Stufen und sind ausgeblendet.",
                                       f"{outside} listings fall outside the chosen levels and are hidden."))
            if not notes and not self.results.winfo_children():
                notes.append(self.text("Die Angebote enthalten keinen lesbaren Itemtext.",
                                       "The listings contain no readable item text.") if page.offers else
                             self.text("Keine Angebote für diese Filter.", "No listings match these filters."))
            self._status(" ".join(notes))

        Thread(target=load, daemon=True, name="item-market-offers").start()
        self.request_job = self.window.after(80, poll)

    def _offer_error(self, code, wait=None):
        if code == "expired":
            self.next_cursor = None
            self.more.pack_forget()
        if code == "busy" and wait:
            busy = self.text(f"GGG lässt gerade keine weitere Suche zu. Versuche es in {wait} s erneut.",
                             f"GGG allows no further search right now. Try again in {wait} s.")
        else:
            busy = self.text("GGG lässt gerade keine weitere Suche zu. Versuche es gleich erneut.",
                             "GGG allows no further search right now. Please try again shortly.")
        messages = {
            "busy": busy,
            "expired": self.text("Die Suche ist abgelaufen. Starte sie erneut.",
                                 "This search expired. Start a new search."),
            "query": self.text("Die Trade-Seite konnte diese Filter nicht verarbeiten.",
                               "The trade site could not process these filters."),
        }
        self._status(messages.get(code, self.text("Angebote konnten nicht geladen werden.",
                                                  "Could not load listings.")))

    @staticmethod
    def _offer_levels(query):
        """Level ranges sent with the search; listings outside them are not shown."""
        filters = query["query"].get("filters", {})
        return (filters.get("type_filters", {}).get("filters", {}).get("ilvl", {}),
                filters.get("req_filters", {}).get("filters", {}).get("lvl", {}))

    def _publish_offers(self, page, levels=({}, {})):
        """Show new listings; returns how many fall outside the levels."""
        px = self.px
        hidden = 0
        for offer in page.offers:
            if offer.id in self.seen_offers:
                continue
            gear = self._copied_gear(offer.text)
            if not gear:
                continue
            self.seen_offers.add(offer.id)
            if any(levels):
                # Kept even where the listing source ignores level filters.
                values = item_levels(gear)
                if any(value is not None and not limits.get("min", value) <= value <= limits.get("max", value)
                       for value, limits in zip(values, levels)):
                    hidden += 1
                    continue
            if offer.sockets:
                gear["socketed"] = [{"name": name} if name else None for name in offer.sockets]
            card = item_card(gear, self.language)
            self._rule(self.results, pady=(px(6), px(6)))
            row = tk.Frame(self.results, bg=self.panel)
            row.pack(fill="x")
            row.columnconfigure(1, weight=1)
            if card.icon and (art := build_icon(row, card.icon, px(36))):
                picture = tk.Label(row, bg=self.field, image=art, bd=0, padx=px(2), pady=px(2))
                picture.image = art
                picture.grid(row=0, column=0, rowspan=2, padx=(0, px(10)))
            label = ttk.Button(row, text=card.title or card.base, style=self._link(self.panel, rarity_color(card.rarity)),
                               command=lambda row=row, card=card: self._inspect_offer(row, card), cursor="hand2",
                               takefocus=False)
            label.grid(row=0, column=1, sticky="ew")
            label.trade_card = card
            details = [card.base] if card.base and card.base != card.title else []
            details.append("Online" if offer.online else "Offline")
            self._label(row, " · ".join(details), color=self.colors.muted, points=8).grid(row=1, column=1, sticky="ew")
            amount = self._label(row, self._number(offer.amount), bold=True)
            if art := build_icon(row, market_unit_art(offer.currency), px(19)):
                amount.configure(image=art, compound="right", padx=px(4))
                amount.image = art
            else:
                amount.configure(text=f"{self._number(offer.amount)} {offer.currency}")
            amount.grid(row=0, column=2, rowspan=2, padx=px(8), sticky="e")
            if offer.trade_url:
                self._button(row, self.text("Zum Trade", "Trade"),
                             lambda url=offer.trade_url: self._open_browser(url)).grid(row=0, column=3, rowspan=2,
                                                                                       sticky="e")
        return hidden

    def _inspect_hovered(self, _):
        widget = self.window.winfo_containing(*self.window.winfo_pointerxy())
        if widget and hasattr(widget, "trade_card"):
            self._inspect_offer(widget, widget.trade_card)
            return "break"

    def _inspect_offer(self, row, card):
        if self.preview and self.preview.winfo_exists() and self.preview_card is card:
            self._close_preview()
            return
        self._close_preview()
        popup = self.preview = tk.Toplevel(self.window)
        self.preview_card = card
        popup.transient(self.window)
        popup.attributes("-topmost", True)  # the trade window it belongs to stays on top, too
        popup.title(card.title)
        popup.bind("<Escape>", lambda _: self._close_preview())
        popup.configure(bg=self.shell)
        rendered = render_item_card(popup, card, self.theme, px=self.px,
                                    font=lambda size, weight: (self.family, size, weight))
        inset = self.px(8)
        rendered.pack(fill="both", expand=True, padx=inset, pady=inset)
        width = self.px(310)
        # The card wraps its lines to its width; tell it that width before measuring its height.
        # Tk delivers the event only to a window that exists, so create it first.
        rendered.winfo_id()
        rendered.event_generate("<Configure>", width=width - 2 * inset)
        popup.update_idletasks()
        height = popup.winfo_reqheight()
        left = row.winfo_rootx() - width - self.px(7)
        if left < 0:
            left = row.winfo_rootx()
        top = min(row.winfo_rooty(), popup.winfo_screenheight() - height - self.px(42))
        popup.geometry(f"{width}x{height}{left:+d}{max(0, top):+d}")
        self.looks.dress(popup, caption=self.colors.bar)

    def _close_preview(self):
        if self.preview and self.preview.winfo_exists():
            self.preview.destroy()
        self.preview, self.preview_card = None, None

    def _scroll(self, event, direction):
        if isinstance(event.widget, (ttk.Combobox, tk.Text)):
            return
        self.canvas.yview_scroll(direction, "units")
        return "break"

    def _canvas_configured(self, event):
        self.canvas.itemconfigure(self.contents, width=event.width)
        self._update_region()

    def _update_region(self):
        """The scroll region is never shorter than the view. A shorter one lets Tk scroll the content down and
        leaves an empty band above it."""
        canvas = self.canvas
        bottom = (canvas.bbox(self.contents) or (0, 0, 0, 0))[3]
        canvas.configure(scrollregion=(0, 0, max(1, canvas.winfo_width()), max(bottom, canvas.winfo_height(), 1)))

    def _body_configured(self, _):
        self._update_region()
        if self.fit_job is None and self.window.winfo_ismapped():
            self.fit_job = self.window.after_idle(self._fit_height)

    def _fit_height(self):
        self.fit_job = None
        window, px = self.window, self.px
        extra = self.body.winfo_reqheight() - self.canvas.winfo_height()
        if extra <= 0:
            return
        x, y = window.winfo_x(), window.winfo_y()
        width, height = window.winfo_width(), window.winfo_height()
        _, top, _, bottom = self._work_area(window)
        fitted = min(height + extra, bottom - top - px(52))
        if fitted > height:
            if self.centered_at is not None:
                # A window the player has not moved stays in the middle of the screen as it grows.
                x, y = self.centered_at[0], self._centered_top(top, bottom, fitted)
                self.centered_at = (x, y)
            else:
                y = max(top, min(y, bottom - fitted - px(40)))
            window.geometry(f"{width}x{fitted}+{x}+{y}")

    def _centered_top(self, top, bottom, height):
        # Centred, but never closer to the bottom than the actions need to stay clear of the taskbar.
        return max(top, min(top + (bottom - top - height) // 2, bottom - height - self.px(40)))

    def _moved_by_hand(self, event):
        # Moving or resizing happens with a mouse button held; from then on the window stays where it was put.
        if event.widget is self.window and self.centered_at is not None and self.steady.held():
            self.centered_at = None

    def _on_destroy(self, event):
        if event.widget is not self.window:
            return
        for job in (self.league_job, self.request_job, self.fit_job):
            if job is not None:
                self.window.after_cancel(job)

    def _work_area(self, anchor):
        native = getattr(self.app, "native", None)
        x, y = anchor.winfo_rootx(), anchor.winfo_rooty()
        w, h = anchor.winfo_width(), anchor.winfo_height()
        workarea = native.work_area(rect=(x, y, x + w, y + h)) if native else None
        return workarea or (0, 0, anchor.winfo_screenwidth(), anchor.winfo_screenheight())

    def _show(self, owner):
        window, px = self.window, self.px
        left, top, right, bottom = self._work_area(owner)
        width = min(px(self.WIDTH), max(1, right - left - px(20)))
        self.canvas.itemconfigure(self.contents, width=max(1, width - 2))
        window.update_idletasks()
        self.canvas.configure(height=max(px(self.MIN_VIEWPORT_HEIGHT), self.body.winfo_reqheight()))
        window.update_idletasks()
        # The content is placed, so the window takes its height from it rather than from Tk's request.
        height = min(self.content.winfo_reqheight(), max(1, bottom - top - px(52)))
        # Always in the middle of the screen the HUD is on, wherever the HUD itself sits.
        x = left + max(0, right - left - width) // 2
        y = self._centered_top(top, bottom, height)
        self.centered_at = (x, y)
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.minsize(min(px(420), width), min(px(305), height))
        window.deiconify()
        self.looks.dress(window, caption=self.colors.bar)
