"""The Runbook options: a start page of eight tiles with a search, behind each tile its topics, and on a topic rows
that share the whole height (Fabi's draft of 24.12.2026, L337: "Ja, so bauen"). poe2_settings_catalog says which option
stands on which page and how the search finds it, poe2_settings_tiles draws the large tiles and pictures; this module
builds the window."""

from __future__ import annotations

from collections.abc import Mapping
from functools import wraps
import os
import re
import threading
import tkinter as tk
from tkinter import font as tkfont, ttk
from types import SimpleNamespace

import server
from plattform import IS_LINUX, IS_WINDOWS, drops_title_bar
from poe2_boss_clips import BossClipStore
from poe2_blueprint import fetch_short_link, short_link_key
from poe2_build_import_interface import PAGE_LINK, import_problem
from poe2_build_import_interface_controls import PlanLooks, photo, surface_grid
from poe2_companion_ui import build_class_disc, build_creator, build_entry_class
from poe2_earlier_runs import DELETE, OPEN_AGAIN, TIPS as RUN_TIPS
from poe2_experience import DEFAULT_GUIDE_MODE, EXPERIENCE_LEVELS, PRICE_VIEW, level_shows_tab
from poe2_hotkeys import (HIDEOUT_ACTION, HUD_HOTKEYS, ITEM_CHECK_ACTION, MODIFIER_KEYSYMS, RUNBOOK_KEY_ACTIONS,
                          OWN_BOOK_KEY, RUNESHAPE_ACTION, PadCapture, display_hotkey, hotkey_binding, pad_text,
                          pressed_hotkey, runbook_key_does_all)
from poe2_hud_icons import hud_icon
from poe2_mod_icons import cup_icon
from poe2_language import pair_text, ui_text, without_well
from poe2_overlay_base import (
    CARD_ACCENTS, CARD_BACKGROUNDS, DEFAULT_FONT_STYLE, DEFAULT_THEME, FONT_STYLES,
    HUD_HEIGHT_LIMIT, HUD_QUICK, HUD_TABS, MENU_BACKGROUNDS, MODE_LABELS, PANEL_EDGE, PANEL_VISIBILITY_MODES,
    SEARCH_BAR_SECTIONS,
    THEME_APPEARANCE, THEMES, TOP_BAR_EDGES, VERTICAL_PAGE_HEIGHTS, theme_label,
)
from poe2_overlay_controls import (BRAND_ICON_SIZE, BrassSlider, FlowRow, OneStep, SettingsSwitch, bind_own,
                                   bind_wheel, brand_icon, brand_sand, brand_title, close_window, heavy_font,
                                   hidden_until_drawn, settle_window, title_close, watch)
from poe2_overlay_layout import HUD_MIN_SIZE, TEXT_BOOST, TEXT_SIZES
from poe2_overlay_lookup import game_settings_guide
from poe2_overlay_theme_art import (
    CHRISTMAS_MOTIF, CLASSIC, mix_color, paint_christmas_ornaments, paint_christmas_scene,
)
from poe2_overlay_version import APP_NAME, DISPLAY_LABEL, PACKAGE_CHANNEL
from poe2_problem_report_ui import open_problem_report
from poe2_round_art import disc, disc_icon, pill_image, warm_photo, warm_scene
from poe2_second_character import second_character_summary
import poe2_hud_stream as hud_stream
import poe2_price_modes
import poe2_ssf
from poe2_settings_catalog import (BY_ID, FEATURE_KEYS, HOME, MIRRORED, NO_HUD_KEYS, OLD_PAGES, OPTIONS, PAGES,
                                   QUESTIONS, RUNBOOK_KEY_HELP, RUNBOOK_KEY_NAMES, SECOND_KEY_HELP, TILES, search,
                                   BOOK_KEY_HELP, BOTH_KEYS_HELP, ITEM_KEY_HELP, RITUAL_SIGNS, SECOND_KEY_TIP,
                                   section_name)
from poe2_settings_rules import LEVEL_NEEDS, blocked, reason, still_counts
from poe2_settings_tiles import (PICTURES, SCENES, CanvasButton, Hero, HeroButton, PictureCard, SizeScene, Tile, Topic,
                                 longest_word, margins)

# The three places of the Runbook as small pictures (Fabi's draft of 20.12.2026), in a box of 120 × 68:
# (shape, part, x0, y0, x1, y1). "Zweitmonitor" stands beside the two layouts although the game keeps it as its own
# switch (second_monitor_mode): the layout chosen before stays saved for the way back.
LAYOUT_CHOICES = (("standard", ("Klassisch", "Classic")),
                  ("top_bar", ("Vertikale Symbolleisten", "Vertical icon bars")),
                  ("second_monitor", ("Zweitmonitor", "Second monitor")))
LAYOUT_PICTURES = {
    "standard": (
        ("rect", "g", 0, 0, 120, 68), ("oval", "g2", 42, 24, 102, 56), ("rect", "p", 7, 6, 39, 62),
        ("oval", "l", 9.4, 8.4, 12.6, 11.6), ("rect", "l", 17, 9, 29, 11), ("rect", "a", 9.5, 14, 15.5, 17.5),
        ("rect", "s", 16.5, 14, 22.5, 17.5), ("rect", "s", 23.5, 14, 29.5, 17.5), ("rect", "s", 30.5, 14, 36.5, 17.5),
        ("rect", "f", 9.5, 20, 36.5, 23), ("rect", "f", 9.5, 26, 36.5, 39), ("rect", "l", 11.5, 29, 31.5, 30.6),
        ("rect", "l", 11.5, 32.5, 26.5, 34.1), ("rect", "f", 9.5, 42, 22.5, 47), ("rect", "f", 23.5, 42, 36.5, 47),
        ("rect", "f", 9.5, 49, 22.5, 54), ("rect", "a", 23.5, 49, 36.5, 54)),
    "top_bar": (
        ("rect", "g", 0, 0, 120, 68), ("oval", "g2", 26, 30, 94, 58), ("rect", "p", 31, 4, 89, 23),
        ("rect", "l", 34, 7, 37.4, 10.4), ("rect", "l", 39, 7, 42.4, 10.4), ("rect", "l", 34, 12.5, 37.4, 15.9),
        ("rect", "l", 39, 12.5, 42.4, 15.9), ("rect", "l", 46, 7.5, 60, 9.9), ("rect", "l", 46, 12, 74, 13.6),
        ("rect", "l", 46, 15.5, 68, 17.1), ("rect", "a", 80, 5.5, 86, 8.5), ("rect", "s", 80, 9.7, 86, 12.7),
        ("rect", "s", 80, 13.9, 86, 16.9), ("rect", "s", 80, 18.1, 86, 21.1), ("rect", "d", 31, 25.5, 89, 40.5)),
    "second_monitor": (
        ("rect", "g", 3, 9, 58, 44), ("oval", "g2", 13, 19, 49, 37), ("rect", "s", 27, 44, 34, 49),
        ("rect", "s", 21, 49, 40, 51), ("rect", "p", 62, 9, 117, 44), ("rect", "t", 62.4, 9.4, 116.6, 12.8),
        ("rect", "a", 65, 15, 76, 18.4), ("rect", "s", 77.5, 15, 88.5, 18.4), ("rect", "s", 90, 15, 101, 18.4),
        ("rect", "s", 102.5, 15, 113.5, 18.4), ("rect", "f", 65, 20.5, 113.5, 23.1), ("rect", "f", 65, 25, 113.5, 33),
        ("rect", "l", 67, 27.3, 97, 28.8), ("rect", "l", 67, 30, 89, 31.5), ("rect", "f", 65, 35, 88.8, 38.6),
        ("rect", "a", 89.7, 35, 113.5, 38.6), ("rect", "s", 86, 44, 93, 49), ("rect", "s", 80, 49, 99, 51)),
}
# (fill, outline) of each part, not chosen and chosen: pictures of the HUD, the same in every theme.
LAYOUT_PARTS = {
    "g": (("#262a30", ""), ("#262a30", "")), "g2": (("#2f343b", ""), ("#2f343b", "")),
    "p": (("#1a1d22", "#60666e"), ("#1a1d22", "#9dbbe0")), "l": (("#6a7078", ""), ("#d9dce0", "")),
    "f": (("#2c3036", ""), ("#2c3036", "")), "a": (("#4a5e76", ""), ("#5b86b8", "")),
    "s": (("#4a4e54", ""), ("#4a4e54", "")), "d": (("", "#60666e"), ("", "#9dbbe0")),
    "t": (("#0e0f11", ""), ("#0e0f11", "")),
}
# What a build is, on "Dein Build": (icon, title, one line, more behind the i).
BUILD_HELP = (
    ("learn", ("Was ist ein Build?", "What is a build?"),
     ("Ein Plan für deinen Charakter: Fertigkeiten, Ausrüstung und Passivbaum.",
      "A plan for your character: skills, gear and passive tree."),
     ("Er zeigt dir passend zu deinem Level, was als Nächstes dran ist.", "It shows what comes next for your level.")),
    ("build", ("Wo finde ich ihn im Spiel?", "Where do I find it in game?"),
     ("Oben hinter diesem Zeichen. Das × schließt ihn.", "At the top behind this sign. The × closes it."),
     ("Ist kein Build offen, wählst du dort einen aus.", "With no build open, you choose one there.")),
)
SHOW_BUILD = ("Im Spiel zeigen", "Show in game")
OPTIONS_NAME = ("Optionen", "Settings")
SUPPORT_HINT = ("Website und Runbook sind kostenlos. Wenn du magst, hilf freiwillig über Ko-fi.",
                "The website and the Runbook are free. If you like, you can help out on Ko-fi.")
# The views shown as pictures, each with a few words (Fabi's draft of 24.12.2026); the others stand in the row below.
PRICE_CARDS = {
    "verdict": ("Empfohlen: Verkaufspreis", "Recommended: the price"),
    "classic": ("Alle Mods und Angebote", "All modifiers and listings"),
    "toast": ("Preis neben der Maus", "Price by the mouse"),
}
CAMPAIGN_CARDS = {
    "focus": ("Dein nächstes Ziel", "Your next objective"),
    "modern": ("Ziel und Weg als Bild", "Objective and way as a picture"),
    "veteran": ("Kurze Checkliste", "Short checklist"),
    "basis": ("Mit Erklärungen", "With explanations"),
}
# A page's rows share its height: up to TALKING_ROWS each says a sentence, more than SINGLE_COLUMN stand in two columns.
TALKING_ROWS, SINGLE_COLUMN = 5, 8
WIDE_ROWS = {"map_visibility", "build_open", "build_import", "build_help", "price_only", "price_view", "mode", "layout",
             "scene", "key_help"}
# They stand in the card of the Runbook key and in that of the new run checklist.
CARD_ROWS = {OWN_BOOK_KEY, f"key:{RUNESHAPE_ACTION}", "checklist_runs"}
ROW_WEIGHTS = {"price_view": 4, "mode": 1, "layout": 4, "scene": 6, "key_help": 0}
# Two rows that are no options: the picture under the sliders and how a key is set.
SCENE, KEY_HELP = (SimpleNamespace(id=ident) for ident in ("scene", "key_help"))
RESULT_HEIGHT = 66  # px at 100 %: a hit of the search, seven of them fill the window
CLIPBOARD_SHOWN = 100_000  # characters: Tk's entry takes seconds for a larger code, which is read all the same
# A key on two actions: the field's text turns to this orange (draft: "Diese Taste ist doppelt belegt").
DOUBLED_KEY = "#d39a63"
# Search: the results follow the typing after this pause (ms), so a word typed fast builds its cards once.
SEARCH_DELAY_MS = 90
# What a page's build adds to the scope of the pages; the part a page built later paints and dresses alone.
SCOPE_LISTS = ("texts", "rows", "buttons", "entries", "boxes", "segments", "keys", "sliders", "infos", "thumbs",
               "cards", "scenes", "flows", "refresh", "reasons")


# Tips with a sentence per choice: under the name stands the one of what is chosen.
CHOICE_SENTENCES = {"layout": ("standard", "top_bar", "second_monitor"), "font": ("neutral", "poe2"),
                    "page_height": ("compact", "expanded")}


def sentences(text):
    """The sentences of a tip; "z. B." ends none."""
    return re.split(r"(?<=[\w“”]{2}[.!?])\s+(?=[A-ZÄÖÜ„“/])", text)


class PagedRows(Mapping):
    """The rows or key fields of the options by id, though a page builds only when it first shows (2.2): asking
    for one builds its page, going through all of them builds every page. Tests and the HUD reach single options
    through it, as before the pages were built on demand."""

    def __init__(self, items, page_of, build, build_all, missing=None):
        self._items, self._page_of, self._build, self._build_all = items, page_of, build, build_all
        self._missing = missing

    def __getitem__(self, key):
        if key not in self._items:
            page = self._page_of(key)
            if page is not None:
                self._build(page)
            if key not in self._items and self._missing is not None:
                self._missing(key)
        return self._items[key]

    def __iter__(self):
        self._build_all()
        return iter(dict(self._items))

    def __len__(self):
        self._build_all()
        return len(self._items)


def draw_layout(canvas, choice, selected, width):
    """One of the three places of the Runbook as a small picture `width` pixels wide."""
    scale = width / 120
    canvas.delete("all")
    canvas.configure(width=width, height=round(68 * scale))
    line = max(1, round(.8 * scale))
    for shape, part, *box in LAYOUT_PICTURES[choice]:
        x0, y0, x1, y1 = (round(value * scale) for value in box)
        fill, outline = LAYOUT_PARTS[part][bool(selected)]
        options = {"fill": fill, "outline": outline, "width": line if outline else 0}
        if part == "d":
            options["dash"] = (2, 2)
        draw = canvas.create_oval if shape == "oval" else canvas.create_rectangle
        draw(x0, y0, max(x1, x0 + 1), max(y1, y0 + 1), **options)


def card_corners(widget, fill, edge, ground, radius, cache):
    """Smooth rounded corners over a flat widget with a one-pixel ring: four small images in its corners."""
    key = (fill, edge, ground, radius)
    if key not in cache:
        size = 2 * (radius + 1) + 1
        grid = surface_grid(size, size, radius, fill, edge, ground)
        half = radius + 1
        cache[key] = [photo(widget, tuple(row[x:x + half] for row in grid[y:y + half]))
                      for x, y in ((0, 0), (size - half, 0), (size - half, size - half), (0, size - half))]
    corners = getattr(widget, "plan_corners", None)
    if corners is None:
        corners = widget.plan_corners = [tk.Label(widget, bd=0, highlightthickness=0, padx=0, pady=0)
                                         for _ in range(4)]
    for label, image, (relx, rely, anchor) in zip(corners, cache[key], ((0, 0, "nw"), (1, 0, "ne"), (1, 1, "se"),
                                                                        (0, 1, "sw"))):
        label.configure(image=image, bg=fill)
        label.place(relx=relx, rely=rely, anchor=anchor, bordermode="outside")
        label.lift()


SEGMENT_AIR = 11  # left and right of a word in a row of segments, at 100 %
CONTROLS = (tk.Button, tk.Canvas, tk.Entry, ttk.Button, ttk.Checkbutton, ttk.Combobox, ttk.Scale)


def hint_spot(spots, size, controls):
    """Where a hint of this size covers the least of the controls around it (31.12.2026: in a narrow window it lay on
    the buttons beside it); of two equal places the first."""
    def covered(spot):
        left, top = spot
        share = 0
        for x, y, width, height in controls:
            wide = min(left + size[0], x + width) - max(left, x)
            high = min(top + size[1], y + height) - max(top, y)
            if wide > 0 and high > 0:
                share += wide * high / (width * height)
        return share

    return min(spots, key=covered)


def controls_in(parent):
    """The mapped controls below `parent`."""
    for child in parent.winfo_children():
        if child.winfo_ismapped():
            # The canvas that scrolls the rows is none itself, it holds them.
            if isinstance(child, CONTROLS) and not (isinstance(child, tk.Canvas) and child.winfo_children()):
                yield child
            else:
                yield from controls_in(child)


def wrap_at(label, room):
    """Wraps the label at the room it has. A pixel more changes nothing: of two rows side by side the grid gives the odd
    pixel now to one, now to the other, and following it they changed places without end."""
    if room > 1 and not -3 <= label.winfo_pixels(label.cget("wraplength")) - room <= 0:
        label.configure(wraplength=max(1, room - 1))
        return True
    return False


class OptionSearchField(tk.Frame):
    """The field atop the options: a magnifier, the field with its example, the Ctrl+F hint and a cross that ends
    the search."""

    QUESTION = "Was möchtest du ändern?", "What do you want to change?"

    def __init__(self, parent, px, on_clear):
        super().__init__(parent)
        self.px, self.writing = px, 1.0
        self.english = False
        self.asked = False  # the question stands above the field
        self.query = tk.StringVar(self)
        # A little higher than the search of the other large windows: here it is the first thing to use.
        self.box = tk.Frame(self, bd=0, highlightthickness=1, height=px(48))
        self.box.pack(fill="x")
        self.box.grid_propagate(False)
        self.box.columnconfigure(1, weight=1)
        self.box.rowconfigure(0, weight=1)
        self.icon = tk.Label(self.box, bd=0)
        self.icon.grid(row=0, column=0, sticky="ns", padx=(0, px(11)))  # the round ends are the hero's
        self.entry = tk.Entry(self.box, width=1, textvariable=self.query)
        self.entry.grid(row=0, column=1, sticky="nsew")
        self.prompt = tk.Label(self.box, anchor="w", padx=0, bd=0)
        self.shortcut = tk.Label(self.box, padx=0, pady=0, bd=0, compound="center")
        self.shortcut_ground = None
        self.shortcut.grid(row=0, column=2, padx=(px(8), 0))
        self.clear = tk.Label(self.box, bd=0, cursor="hand2", padx=px(4))
        self.clear.bind("<Button-1>", lambda _event: on_clear())
        self.active = False
        self.border_color = self.box.cget("highlightbackground")
        for widget in (self.icon, self.prompt, self.shortcut):
            widget.bind("<Button-1>", self.focus_search)
        self.entry.bind("<FocusIn>", self.sync, add="+")
        self.entry.bind("<FocusOut>", self.sync, add="+")
        self.entry.bind("<Configure>", self.fit_prompt, add="+")
        self.trace = self.query.trace_add("write", self.sync)

    def focus_search(self, _event=None):
        self.entry.focus_set()
        self.entry.selection_range(0, "end")
        return "break"

    def set_language(self, language):
        self.english = language == "en"
        self.shortcut.configure(text="Ctrl+F" if self.english else "Strg+F")
        self.round_shortcut()
        self.fit_prompt()

    def round_shortcut(self):
        """The key hint as a round chip, as wide as its words."""
        if self.shortcut_ground is not None:
            font = tkfont.Font(root=self, font=self.shortcut.cget("font"))
            self.shortcut.configure(image=pill_image(
                self, font.measure(self.shortcut.cget("text")) + 2 * self.px(7),
                font.metrics("linespace") + 2 * self.px(1), self.shortcut_ground))

    def fit_prompt(self, _event=None):
        """The question with its example, in a narrow window the question alone instead of a cut example."""
        example = "For example: Runbook is too big" if self.english else "Zum Beispiel: Runbook ist zu groß"
        question = self.QUESTION[self.english]
        texts = (example, example) if self.asked else (f"{question} {example}", question)
        width = self.entry.winfo_width()
        measure = tkfont.Font(root=self, font=self.prompt.cget("font")).measure
        self.prompt.configure(text=texts[0] if width <= 1 or measure(texts[0]) <= width else texts[1])

    def set_active(self, active):
        self.active = active
        self.sync()

    def sync(self, *_):
        if not self.winfo_exists():
            return
        focused = self.focus_get() is self.entry
        if self.query.get() or focused:
            self.prompt.place_forget()
        else:
            self.prompt.place(in_=self.entry, relwidth=1, relheight=1)
            self.prompt.lift()
        if self.active:
            self.clear.grid(row=0, column=3, sticky="ns", padx=(self.px(6), 0))
        else:
            self.clear.grid_remove()
        color = self.border_color
        self.box.configure(highlightbackground=color, highlightcolor=color)

    def apply_theme(self, theme, family, icon):
        font = (family, -self.px(16 * self.writing))
        muted = mix_color(theme.text, theme.field_color, 0.30)
        self.border_color = theme.field_color  # no ring (Fabi, 18.12.2026): the caret shows the focus
        self.configure(bg=theme.panel)
        self.box.configure(bg=theme.field_color)
        self.icon.configure(image=icon("lookup", self.px(17), muted), bg=theme.field_color)
        self.clear.configure(image=icon("close", self.px(17), muted), bg=theme.field_color)
        self.prompt.configure(bg=theme.field_color, fg=muted, font=font)
        self.shortcut.configure(bg=theme.field_color, fg=muted, font=(family, -self.px(11 * self.writing), "bold"))
        self.shortcut_ground = theme.control
        self.round_shortcut()
        self.entry.configure(bg=theme.field_color, fg=theme.text, insertbackground=theme.text,
                             relief="flat", bd=0, highlightthickness=0, font=font)
        self.fit_prompt()
        self.sync()

    def destroy(self):
        self.query.trace_remove("write", self.trace)
        super().destroy()


class SettingsDialogMixin:
    """Methods of StandaloneOverlay, kept apart to keep the HUD module readable."""

    def _runbook_key_possible(self):
        """Whether one key can do everything (the Runbook key): only where the game can be made to copy the item under
        the mouse, else the key would never read the book in game (Linux without XTEST)."""
        return self.native is None or bool(getattr(self.native, "game_chat_hotkey", False))

    def _capture_hotkey(self, entry, changed=None):
        """The field takes the key pressed in it instead of typed text. Backspace or Delete alone empties it, Tab
        and Escape keep their usual meaning. A key the Runbook already uses globally never reaches the field: while
        the field has focus, poll_hotkeys hands such a key to it instead of running its action. `changed()` runs
        after the field took a key or was emptied."""
        held = set()
        pad = {"job": None, "capture": None}
        read_pad = getattr(self.native, "controller_buttons", None) if getattr(
            self.native, "controller_hotkeys", False) else None

        def take(text):
            entry.delete(0, "end")
            entry.insert(0, display_hotkey(text, self.language == "en"))
            if changed is not None:
                changed()

        def poll_pad():
            # A controller combination pressed while the field has focus goes into it like a key.
            pad["job"] = None
            buttons = read_pad()
            if buttons is None:
                return
            if pad["capture"] is None:
                pad["capture"] = PadCapture(buttons)
            elif mask := pad["capture"].update(buttons):
                take(pad_text(mask, self.language == "en"))
            pad["job"] = entry.after(40, poll_pad)

        def stop_pad():
            if pad["job"] is not None:
                entry.after_cancel(pad["job"])
            pad["job"] = pad["capture"] = None

        def focus_in(_event=None):
            held.clear()
            self.hotkey_capture = take
            if read_pad is not None and pad["job"] is None:
                poll_pad()

        def focus_out(_event=None):
            held.clear()
            stop_pad()
            if getattr(self, "hotkey_capture", None) is take:
                self.hotkey_capture = None

        def press(event):
            if event.keysym in MODIFIER_KEYSYMS:
                held.add(MODIFIER_KEYSYMS[event.keysym])
                return "break"
            modifiers = set(held)
            if event.state & 0x1:
                modifiers.add("shift")
            if event.state & 0x4:
                modifiers.add("ctrl")
            if event.keysym in ("Tab", "ISO_Left_Tab", "Escape") and not modifiers - {"shift"}:
                return None
            if event.keysym in ("BackSpace", "Delete") and not modifiers:
                entry.delete(0, "end")
                if changed is not None:
                    changed()
                return "break"
            if event.keysym == "Return" and not modifiers:
                return None
            text = pressed_hotkey(event.keysym, event.char, modifiers, self.language == "en",
                                  virtual_key=event.keycode if IS_WINDOWS else None)
            if text:
                entry.delete(0, "end")
                entry.insert(0, text)
                if changed is not None:
                    changed()
            return "break"

        def release(event):
            held.discard(MODIFIER_KEYSYMS.get(event.keysym))

        entry.bind("<KeyPress>", press)
        entry.bind("<KeyRelease>", release, add="+")
        entry.bind("<FocusIn>", focus_in, add="+")
        entry.bind("<FocusOut>", focus_out, add="+")
        entry.bind("<Destroy>", focus_out, add="+")
        # Pasting would bypass the key check; the field shows only what was pressed.
        for sequence in ("<<Paste>>", "<<PasteSelection>>", "<Button-2>"):
            entry.bind(sequence, lambda _event: "break")

    def warm_options(self):
        """Reads the pictures of the options' start page ahead, one at a time: the first opening waited for them."""
        waiting = [PICTURES / "start.png", *(PICTURES / f"tile-{tile}.png" for tile in TILES)]

        def warm():
            if self.closed or self.settings is not None:
                return
            warm_photo(self.root, waiting.pop(0))
            if waiting:
                self.root.after(60, warm)

        warm()

    def open_settings(self, *, page=None):
        if self.welcome is not None:
            self.welcome.lift()
            return
        if self.current.lookup_dialog:
            self.current.lookup_dialog.destroy()
        # Callers from before the rebuild (HUD search, older menus) name the old pages.
        page = OLD_PAGES.get(page, page)
        if self.settings_open():
            if page is not None:
                self.settings.select_page(page)
            if self.settings.state() in {"iconic", "withdrawn"}:
                self.settings.deiconify()
            self.settings.lift()
            self.settings.focus_force()
            return
        # Back from the tutorial or the welcome the options open where they were, else on the start page.
        page = page or getattr(self, "settings_resume_page", None) or HOME
        self.settings_resume_page = None
        # Keep Options independent of HUD remaps and minimization.
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        self.settings = dialog
        style = ttk.Style(dialog)
        from poe2_build_import_interface_workspace import plan_palette

        # The look of the Build Import Interface: its palette, rounded buttons, fields, lists and cards.
        plan = {"looks": None, "palette": None, "family": None, "look": None}
        corner_images, icon_images = {}, {}
        guide = self.current
        layout = guide.layout
        px = layout.px
        english = lambda: self.language == "en"

        def fpx(size):
            # Text in the options a size larger, like the HUD (Fabi, 18.12.2026).
            return px(size * TEXT_BOOST * self.text_size / 100)

        def icon(name, size, color):
            # hud_icon paints a new picture on every call; the dialog keeps one per name, size and colour.
            key = (name, size, color)
            if key not in icon_images:
                icon_images[key] = hud_icon(dialog, name, size, color)
            return icon_images[key]

        # Everything a page or the search view built: its texts, what follows a change, the widgets the theme
        # dresses. The search view gets a fresh scope for each query, so nothing of the old results stays behind.
        def new_scope():
            return SimpleNamespace(texts=[], syncs={}, rows=[], dots={}, buttons=[], entries=[], boxes=[],
                                   segments=[], keys=[], sliders=[], infos=[], thumbs=[], cards=[], scenes=[],
                                   flows=[], refresh=[], reasons=[])

        pages_scope = new_scope()
        results = {"scope": new_scope()}
        scope = [pages_scope]

        def scopes():
            return pages_scope, results["scope"]

        def word(value):
            if isinstance(value, tuple):
                return pair_text(value[0], value[-1], self.language)
            if callable(value):
                return value()
            return ui_text(value, self.language)

        def option_name(option):
            """What word() reads as the option's name."""
            kind, _, name = option.id.partition(":")
            return (lambda: section_name(name, self.language)) if kind == "section" else option.label

        def caption(value):
            variable = tk.StringVar(dialog, word(value))
            scope[-1].texts.append((variable, value))
            return variable

        def on_sync(ident, callback):
            scope[-1].syncs.setdefault(ident, []).append(callback)

        def sync(ident):
            for each in scopes():
                for callback in each.syncs.get(ident, ()):
                    callback()
        dialog.sync_option = sync

        left, top, right, bottom = layout._work_area(layout.x, layout.y, layout.width, layout.height)
        # The draft's size, the same for every page (Fabi, 20.12.2026: no jumping between pages).
        width = min(px(1180), right - left - px(24))
        height = min(px(720), bottom - top - px(40))
        guide._clear_wheel_target()

        def restore_inputs():
            pending_keys = key_job["id"] is not None
            for job in (search_job["id"], key_job["id"], highlight["job"], *pending):
                if job is not None:
                    dialog.after_cancel(job)
            self.settings = None
            if pending_keys and not self.closed:
                # A key pressed just before closing still counts (not while the whole Runbook closes: its
                # windows are gone already). Once the dialog is gone: a refused key opens a message of its own, and
                # drawing inside <Destroy> crashes Tk (_resume_after_welcome).
                self.root.after_idle(lambda: self.closed or flush_keys())
            if not self.closed and self.hud_visible and self.current is guide:
                guide._sync_click_mode()
                guide._schedule_targets()

        # The dialog's own <Destroy> and <Configure> only: bound plainly, each of its widgets would call Python too.
        bind_own(dialog, "<Destroy>", restore_inputs)
        pending = set()

        def later(delay, callback):
            """An after-job that ends with the dialog: closed early, it would call a deleted Tcl command."""
            def run():
                pending.discard(job)
                callback()
            job = dialog.after(delay, run) if delay else dialog.after_idle(run)
            pending.add(job)
            return job

        bind_own(dialog, "<Configure>", guide._schedule_targets)

        dialog.attributes("-topmost", not self.second_monitor_mode)
        dialog.resizable(True, True)
        dialog.configure(bg=PANEL_EDGE, padx=0, pady=0)

        # Experience levels and what this computer offers decide which options show at all (as before the rebuild).
        first_steps = self.experience_level == "first_steps"
        # Linux: the Runbook key does not read the Well of Souls yet, the texts on the key leave it out. Its option is
        # greyed out (poe2_settings_rules).
        reads_well = getattr(self.native, "well_reading", True) is not False
        key_text = (lambda texts: texts) if reads_well else without_well
        appimage_running = False
        if PACKAGE_CHANNEL == "appimage":
            from plattform.companion_update_appimage import has_desktop_entry, running_appimage

            appimage_running = running_appimage()

        def needs_met(option):
            for need in option.needs:
                if need == "not_beginner":
                    met = not first_steps
                elif need == "mirror":
                    met = self.can_mirror_background
                elif need == "appimage":
                    met = appimage_running
                elif need == "hideout_key":
                    met = self._allows_hotkey(HIDEOUT_ACTION)
                elif need == "ssf_card":
                    met = poe2_ssf.CARD_READY
                elif need == "trade_panel":
                    met = IS_WINDOWS  # elsewhere the site opens in the player's own browser
                elif need == "staging":
                    # For the team's own tests: only started with POE2_STAGING=1, or while it is on, to switch it off
                    # (23.12.2026: every player on "Experimentell" was offered the test site).
                    met = os.environ.get("POE2_STAGING") == "1" or self.prefs.get("boss_clips_staging") is True
                else:
                    met = self.allows(need)
                # Set before the switch to a level without it, it would keep its effect and nobody could change it.
                if not met and not (need in LEVEL_NEEDS and still_counts(option.id, self)):
                    return False
            return True

        available = {option.id for option in OPTIONS if needs_met(option)}
        settings_pages = {}
        page_options = {key: [BY_ID[ident] for ident in page.options if ident in available]
                        for key, page in PAGES.items()}
        shown_pages = [key for key in PAGES if page_options[key] or key == "tasten"]

        # The values behind the options -------------------------------------------------------------------------------
        model = {}

        def dimension_ranges():
            if not self.second_monitor_mode and self.hud_layout == "top_bar":
                return layout.top_bar_dimensions()
            height_max = guide.height_limit()
            height_min = min(height_max, layout.px(HUD_MIN_SIZE[1] * layout.scale / 100))
            return {
                "width": layout.standard_width_limits(),
                "height": (height_min, height_max, min(height_max, self.prefs.get(HUD_HEIGHT_LIMIT, height_max))),
            }

        def slider_range(ident):
            if ident == "zoom":
                return 80, 160, layout.scale
            if ident == "text_size":
                return *TEXT_SIZES, self.text_size
            if ident == "transparency":
                return 0, 90, self.prefs.get("transparency", 0)
            return dimension_ranges()[ident]

        def adjust(key, value):
            value = int(float(value))
            if key in ("width", "height") and self.hud_layout == "top_bar" and not self.second_monitor_mode:
                layout.set_top_bar_size(key, value)
                guide._fit_objective_bar()
            elif key == "width":
                layout.set_standard_width(value)
            else:
                self.prefs[HUD_HEIGHT_LIMIT if key == "height" else key] = value
                if self.appearance_save:
                    self.root.after_cancel(self.appearance_save)
                self.appearance_save = self.root.after(220, self.flush_appearance)
                if key == "height":
                    if guide.showing_atlas:
                        guide.endgame._fit()
                    else:
                        guide._refit_route()
                    return
                self.apply_opacity()
                guide._schedule_targets()


        def bind(ident, get, put, default=None, kind=bool, *, coalesce=False):
            make = tk.BooleanVar if kind is bool else tk.IntVar if kind is int else tk.StringVar
            variable = make(dialog, get())
            model[ident] = SimpleNamespace(get=get, put=put, default=default, var=variable, coalesce=coalesce)
            return variable

        def save(**values):
            self.save_preferences(**values)

        def saved_and(key, refresh=None):
            def put(value):
                save(**{key: value})
                if refresh is not None:
                    refresh()
            return put

        def appearance(name):
            return lambda: THEME_APPEARANCE[self.theme_name][("card_background", "card_accents", "intensity")
                                                            .index(name)]

        bind("mode", lambda: self.mode, self.set_mode, DEFAULT_GUIDE_MODE, str)
        bind("context_tips", lambda: self.campaign_context_tips_enabled, self.set_campaign_context_tips_enabled,
             lambda: self.experience_level in {"first_steps", "campaign"})
        bind("campaign_book", lambda: self.prefs.get("campaign_book") is True,
             saved_and("campaign_book", guide.refresh_guide), False)
        dialog.late_act_guides = bind("late_acts", lambda: self.late_act_guides, self.set_late_act_guides, True)
        dialog.second_character = bind("second_character", lambda: self.second_character,
                                       lambda value: self.switch_second_character(value, dialog),
                                       False)
        for name in (option.id.split(":", 1)[1] for option in OPTIONS if option.id.startswith("section:")):
            bind(f"section:{name}", lambda name=name: name not in self.prefs.get("hidden_sections", []),
                 lambda value, name=name: self.set_section_visible(name, value), True)
        bind("checklist", lambda: self.checklist_enabled, self.set_checklist_enabled, True)
        for ident, key, default in (("checklist_detail", "focus_detail_checklist", False),
                                    ("checklist_fold", "checklist_fold_completed", True),
                                    ("checklist_hide", "checklist_hide_completed", False)):
            bind(ident, lambda key=key, default=default: self.prefs.get(key, default) is True,
                 saved_and(key, guide.refresh_guide), default)
        bind("auto_boss", lambda: self.auto_boss, self.set_auto_boss, True)
        dialog.level_visible = bind("level", lambda: self.level_visible, self.set_level_visible, True)
        dialog.timer_visible = bind("timer", lambda: self.timer_visible, self.set_timer, True)
        dialog.timer_view = bind("timer_view", lambda: "compact" if self.speedrun_compact else "full",
                                 lambda value: self.set_speedrun_compact(value == "compact"), "full", str)
        bind("map_tips", lambda: self.prefs.get("map_tip_frequency") != "off",
             lambda value: save(map_tip_frequency="often" if value else "off"), True)
        from poe2_hideout_view import START_PREF, start_choices, start_page

        bind("hideout_start", lambda: start_page(self.prefs), saved_and(START_PREF, guide.refresh_guide), "auto", str)
        bind("map_visibility", lambda: self.endgame_map_visibility, self.set_endgame_map_visibility, "collapse", str)

        from poe2_price_views import DEFAULT_PRICE_STYLE, PRICE_STYLES, price_style, view_choices, view_key

        bind("price_view", lambda: view_key(self), saved_and("item_check_view"), PRICE_VIEW, str)
        bind("ssf_mode", lambda: poe2_ssf.ssf_mode(self.prefs),
             saved_and(poe2_ssf.PREF, lambda: (poe2_ssf.apply_ssf(self.prefs), guide.refresh_guide())), False)
        # Two prices to list for or the old range (Fabi, 20.12.2026); the next search shows it.
        bind("price_style", lambda: price_style(self), saved_and("item_check_price_style"), DEFAULT_PRICE_STYLE, str)
        bind("price_first", lambda: poe2_price_modes.first_mode(self.prefs), saved_and(poe2_price_modes.FIRST_PREF),
             "price", str)
        # Off unless switched on: Escape and × close the window (Fabi, 18.12.2026).
        bind("close_on_leave", lambda: self.prefs.get("item_check_close_on_leave", False) is True,
             saved_and("item_check_close_on_leave"), False)
        # Off: the check picks the modifiers that make the price and searches (Fabi, 24.12.2026).
        from poe2_item_actions import ALL_MODIFIERS_PREF, takes_every_modifier

        bind("all_mods", lambda: takes_every_modifier(self.prefs), saved_and(ALL_MODIFIERS_PREF), False)
        # Off: a check spends one search; on, a second for Exalted and Divine listings (Fabi, 21.12.2026).
        bind("exact_searches", lambda: self.prefs.get("item_check_exact_searches", False) is True,
             saved_and("item_check_exact_searches"), False)
        bind("price_only", lambda: self.price_check_only, self.set_price_check_only, False)
        from poe2_trade_site import DEFAULT_TRADE_SITE, TRADE_SITE_CHOICES, TRADE_SITE_PREF, trade_site_choice

        # The trade site's language for "Trade ↗": automatic follows the game client (Abena_White, 20.12.2026).
        bind("trade_site", lambda: trade_site_choice(self), saved_and(TRADE_SITE_PREF), DEFAULT_TRADE_SITE, str)
        # Off: the book's narrow column of count and price; on, each row's name too (poe2_runeshape_ui.NAMES_PREF),
        # from the next book on (Fabi, 20.12.2026).
        bind("runeshape_names", lambda: self.prefs.get("runeshape_names", False) is True,
             saved_and("runeshape_names"), False)
        bind("stream_trade", lambda: self.prefs.get(hud_stream.TRADE_PREF, False) is True,
             saved_and(hud_stream.TRADE_PREF), False)
        bind("website", lambda: self.website_enabled, self.set_website_enabled, True)
        bind("tooltips", lambda: self.tooltips_enabled, self.set_tooltips_enabled, True)
        bind("clips_staging", lambda: self.prefs.get("boss_clips_staging", False) is True,
             lambda value: select_clip_source(value), False)

        def set_theme(name):
            self.set_theme(name)
            for ident in ("card_background", "card_accents", "vivid"):
                model[ident].var.set(model[ident].get())
                sync(ident)
            color_settings(restyle=True)

        def set_font(style_name):
            self.set_font_style(style_name)
            color_settings(restyle=True)

        def set_text_size(value):
            self.set_text_size(value)
            if not dialog.winfo_exists():
                return  # closed before the last key settled
            color_settings(restyle=True)
            update_labels()

        bind("theme", lambda: self.theme_name, set_theme, DEFAULT_THEME, str)
        bind("font", lambda: self.font_style, set_font, DEFAULT_FONT_STYLE, str)
        bind("zoom", lambda: layout.scale, lambda value: guide.zoom(value - layout.scale), 100, int, coalesce=True)
        bind("text_size", lambda: self.text_size, set_text_size, 100, int, coalesce=True)
        bind("transparency", lambda: self.prefs.get("transparency", 0), lambda value: adjust("transparency", value),
             0, int, coalesce=True)
        bind("width", lambda: dimension_ranges()["width"][2], lambda value: adjust("width", value), None, int,
             coalesce=True)
        bind("height", lambda: dimension_ranges()["height"][2], lambda value: adjust("height", value), None, int,
             coalesce=True)

        def set_card_background(value):
            if value == "off" and self.card_background != "off" and not self._confirm_cards_off(dialog):
                return
            key = "beginner_card_background" if first_steps else "card_background"
            save(**{key: value})
            guide.apply_theme()

        def set_menu_background(value):
            save(menu_background=value)
            guide._style_chrome()
            guide._draw_header()
            guide._sync_click_mode()
            guide._schedule_targets()

        def set_intensity(value):
            save(color_intensity="strong" if value else "soft")
            guide.apply_theme()

        bind("card_background", lambda: self.card_background, set_card_background, appearance("card_background"), str)
        bind("card_accents", lambda: self.card_accents, saved_and("card_accents", guide.refresh_guide),
             appearance("card_accents"), str)
        bind("vivid", lambda: self.color_intensity == "strong", set_intensity,
             lambda: appearance("intensity")() == "strong")
        bind("red_green", lambda: self.red_green_aid, self.set_red_green_aid, False)
        bind("menu_background", lambda: self.menu_background, set_menu_background, "opaque", str)
        bind("solid_background", lambda: self.solid_hud_background, self.set_solid_hud_background, False)
        bind("see_through", lambda: self.prefs.get("linux_transparent", True) is True, self.set_mirrored_background,
             True)

        def set_place(value):
            if value == "second_monitor":
                self.set_second_monitor_mode(True)
                return
            if self.second_monitor_mode:
                self.set_second_monitor_mode(False)
            self.set_hud_layout(value)

        bind("layout", lambda: "second_monitor" if self.second_monitor_mode else self.hud_layout, set_place,
             "standard", str)
        bind("bar_edge", lambda: self.top_bar_edge, self.set_top_bar_edge, "top", str)
        bind("page_height", lambda: self.vertical_page_height, self.set_vertical_page_height, "compact", str)
        # Only over and in PoE2 and the Runbook (plattform.FocusGate): keys on by default, overlays off (see
        # apply_focus_rules); a change applies within a round.
        for ident, default in (("overlays_follow_game", False), ("hotkeys_follow_game", True)):
            bind(ident, lambda ident=ident, default=default: self.prefs.get(ident, default) is True,
                 saved_and(ident, self.apply_focus_rules), default)
        bind("quick", lambda: self.prefs.get("hud_quick_visible", True) is True,
             lambda value: self.set_hud_visibility("hud_quick_visible", visible=value), True)
        for key in HUD_QUICK:
            bind(f"quick:{key}", lambda key=key: key not in self.prefs.get("hidden_hud_quick", ()),
                 lambda value, key=key: self.set_hud_visibility("hidden_hud_quick", names=(key,), visible=value), True)
        bind("icon_labels", lambda: self.hud_icon_labels, self.set_hud_icon_labels, False)
        bind("favorites", lambda: self.favorites_enabled, self.set_favorites_enabled, False)
        mouse_passthrough = bind("mouse_passthrough", lambda: self.prefs.get("mouse_passthrough_when_locked") is True,
                                 self.set_locked_mouse_passthrough, False)
        dialog.sync_mouse_passthrough = lambda: (mouse_passthrough.set(model["mouse_passthrough"].get()),
                                                 refresh_marks())
        for key in HUD_TABS:
            bind(f"tab:{key}", lambda key=key: self.hud_tab_on(key),
                 lambda value, key=key: self.set_hud_visibility("hidden_hud_tabs", names=(key,), visible=value),
                 lambda key=key: level_shows_tab(self.experience_level, key))
        dialog.search_bar_visibility = {}
        for key in SEARCH_BAR_SECTIONS:
            if f"search_bar:{key}" in available:
                dialog.search_bar_visibility[key] = bind(
                    f"search_bar:{key}", lambda key=key: self.search_bar_visible(key),
                    lambda value, key=key: self.set_search_bar_visible(key, value),
                    lambda key=key: key == "lookup" or not self.vertical_hud_active)
        bind("collapse_hubs", lambda: self.prefs.get("collapse_in_hubs") is True,
             lambda value: self.set_collapse_in_hubs(value, hide=model["hide_hubs"].var.get()), False)
        bind("hide_hubs", lambda: self.prefs.get("hide_in_hubs") is True,
             lambda value: self.set_collapse_in_hubs(model["collapse_hubs"].var.get(), hide=value), False)
        bind("experience", lambda: self.experience_level, lambda value: self.set_experience(value), None, str)
        bind("language", lambda: self.language, lambda value: set_language(value), "hybrid", str)
        bind("welcome", lambda: self.show_welcome_on_start,
             lambda value: save(show_welcome_on_start=value, welcome_setup_completed=True))
        bind("tutorial", lambda: self.show_tutorial_on_start, saved_and("show_tutorial_on_start"))
        if appimage_running:
            # The entry as the switch left it: the desktop may take a moment to show the written file.
            menu_entry = {"on": has_desktop_entry()}

            def set_menu_entry(value):
                menu_entry["on"] = bool(value)
                self.set_appimage_menu_entry(value)

            bind("app_menu", lambda: menu_entry["on"], set_menu_entry)
        key_vars = {}
        for action in HUD_HOTKEYS:
            key_vars[action] = bind(
                f"key:{action}", lambda action=action: display_hotkey(self.keys.get(action, ""), english()),
                lambda value, action=action: put_key(action, value),
                lambda action=action: display_hotkey(HUD_HOTKEYS[action][1], english()), str)

        def put_own_key(value):
            """"Preis-Check auf eigener Taste": the switch may give the second key back, the fields show it."""
            flush_keys()
            self.set_own_book_key(value)
            for action in RUNBOOK_KEY_ACTIONS:
                key_vars[action].set(saved_key(action))

        bind(OWN_BOOK_KEY, lambda: self.prefs.get(OWN_BOOK_KEY) is True or not self._runbook_key_possible(),
             put_own_key, lambda: not self._runbook_key_possible())

        def same_key(first, second):
            first, second = (first or "").strip(), (second or "").strip()
            if first == second:
                return True
            binding = hotkey_binding(first) if first else None
            return binding is not None and binding == (hotkey_binding(second) if second else None)

        def default_of(ident):
            default = model[ident].default
            return default() if callable(default) else default

        def changed(ident):
            binding = model.get(ident)
            if binding is None or binding.default is None:
                return False
            value, default = binding.get(), default_of(ident)
            if ident.startswith("key:"):
                return not same_key(value, default)
            return value != default

        history = []  # (option, before, now), the newest first

        def change(ident, value, *, record=True):
            """An option changed in the dialog: the app takes it, the history keeps the old value for undo."""
            binding = model[ident]
            old = binding.get()
            if value != old:
                binding.put(value)
            if not dialog.winfo_exists():
                return  # the experience level opens the options anew
            new = binding.get()
            if binding.var.get() != new:
                binding.var.set(new)
            if record and new != old:
                if history and history[0][0] == ident and binding.coalesce:
                    history[0] = (ident, history[0][1], new)
                    if history[0][1] == new:
                        history.pop(0)
                else:
                    history.insert(0, (ident, old, new))
                    del history[6:]
            after_change(ident)

        def after_change(ident):
            sync(ident)
            refresh_states()
            refresh_marks()
            show_undo()

        def undo(index):
            if index < len(history):
                ident, old, _ = history.pop(index)
                change(ident, old, record=False)

        # Hotkeys: a key pressed in a field counts right away (draft "Gilt sofort"); the same key twice stops
        # that until one of them changes, the two Runbook keys excepted.
        key_job = {"id": None}

        def saved_key(action):
            return display_hotkey(self.keys.get(action, ""), english())

        def doubled_keys(keys):
            owners = {}
            for action, text in keys.items():
                binding = hotkey_binding(text) if text else None
                if binding is not None:
                    owners.setdefault(binding, []).append(action)
            doubled = {}
            for actions in owners.values():
                if len(actions) > 1 and set(actions) != set(RUNBOOK_KEY_ACTIONS):
                    for action in actions:
                        doubled[action] = [other for other in actions if other != action]
            return doubled

        def key_edited():
            show_key_state()
            # The Runbook key's lines follow the fields at once, before the key counts.
            if (sync_note := getattr(dialog, "sync_runbook_note", None)) is not None:
                sync_note()
            if key_job["id"] is not None:
                dialog.after_cancel(key_job["id"])
            key_job["id"] = dialog.after(250, save_keys)

        for variable in key_vars.values():
            # Every field of a key shares its variable: a key pressed in any of them counts after a short pause.
            watch(dialog, variable, lambda *_: key_edited())

        def flush_keys():
            wanted = {action: variable.get().strip() for action, variable in key_vars.items()}
            if not doubled_keys(wanted) and not all(same_key(wanted[action], saved_key(action)) for action in wanted):
                self.save_hotkeys(key_vars)

        def put_key(action, value):
            key_vars[action].set(value)
            save_keys(record=False)

        def save_keys(record=True):
            key_job["id"] = None
            if not dialog.winfo_exists():
                return
            wanted = {action: variable.get().strip() for action, variable in key_vars.items()}
            saved = {action: saved_key(action) for action in key_vars}
            if show_key_state() or all(same_key(wanted[action], saved[action]) for action in wanted):
                return
            before = dict(self.keys)
            # save_hotkeys checks and saves what the fields show (it reads them through .get()).
            self.save_hotkeys(key_vars)
            if self.keys == before:
                # Refused with its message (save_hotkeys): the fields show the saved keys again.
                for action, variable in key_vars.items():
                    variable.set(saved[action])
                show_key_state()
            elif record:
                for action in key_vars:
                    if not same_key(wanted[action], saved[action]):
                        history.insert(0, (f"key:{action}", saved[action], wanted[action]))
                del history[6:]
            sync("keys")
            refresh_marks()
            dialog.sync_runbook_note()
            show_undo()

        def show_key_state():
            """Marks a key that two actions use; returns whether one does."""
            doubled = doubled_keys({action: variable.get().strip() for action, variable in key_vars.items()})
            if plan["looks"] is None:
                return bool(doubled)
            for each in scopes():
                for entry, warning, action in each.keys:
                    if not entry.winfo_exists():
                        continue
                    others = doubled.get(action)
                    ground = next(ground for other, ground in each.entries if other is entry)
                    entry.configure(style=plan["bad_entry" if others else "entry"][ground])
                    if others:
                        names = ", ".join(f"„{HUD_HOTKEYS[other][0]}“" if not english()
                                          else f"“{ui_text(HUD_HOTKEYS[other][0], 'en')}”" for other in others)
                        warning.configure(text=("Also on " + names + ": choose another key." if english() else
                                                "Liegt auch auf " + names + ". Wähle eine andere Taste."))
                        warning.pack(anchor="w", pady=(px(2), 0))
                    else:
                        warning.pack_forget()
            return bool(doubled)

        # The window --------------------------------------------------------------------------------------------------
        # One head line, below it the start page with its tiles or a tile's topics and rows (Fabi's draft, L337). The
        # hero draws it, on every page over a scene of the game (Fabi, 25.12.2026); the bar keeps its place.
        bar = tk.Frame(dialog, padx=px(20), pady=px(8))
        bar.pack(fill="x")
        tk.Frame(bar, width=1, height=px(44)).pack(side="left")

        def undo_words():
            ident, _old, new = history[0]
            return "\n".join((word(("Letzte Änderung zurücknehmen", "Undo the last change")),
                              f"{word(option_name(BY_ID[ident]))}: {value_text(ident, new)}"))

        def show_undo():
            if not history:
                nav_hint.place_forget()
            hero.draw()

        def plan_style(tone, ground, bold, prefix="Settings."):
            # The interface's rounded button in the settings' own pixel font size, whatever Tk's point scaling.
            name = prefix + plan["sets"][ground].button(tone, plan["grounds"][ground], size=10, bold=bold)
            style.configure(name, font=(plan["family"], -fpx(13), "bold" if bold else "normal"))
            return name

        def dress_button(button, tone, ground, bold):
            button.configure(style=plan_style(tone, ground, bold))

        def plan_button(parent, tone="card", ground="card", *, bold=False, **options):
            button = ttk.Button(parent, cursor="hand2", takefocus=True, **options)
            scope[-1].buttons.append((button, tone, ground, bold))
            if plan["looks"] is not None:
                dress_button(button, tone, ground, bold)
            return button

        body = tk.Frame(dialog, bd=0, padx=px(20))
        body.pack(fill="both", expand=True, pady=(px(4), px(18)))
        body.columnconfigure(1, weight=1)
        body.rowconfigure(1, weight=1)
        # The window alone gives the size. Asked for its own, the body wants a height of 1 without the search field; Tk
        # then waits for a new size that never comes, and a tile opened without its topics (25.12.2026).
        body.grid_propagate(False)

        def clear_search():
            search_field.query.set("")
            end_search()
            dialog.focus_set()

        def hero_brand():
            sand = brand_sand(self.theme)
            family = self.theme_font()
            return (brand_icon(dialog, px(BRAND_ICON_SIZE)), APP_NAME, word(OPTIONS_NAME),
                    (heavy_font(dialog, self.theme_font(heading=True), -fpx(19)), (family, -fpx(17), "bold")), sand,
                    DISPLAY_LABEL)

        def dress_hero(canvas, bounds):
            """The Christmas theme's fir and gifts in the free part of the head line."""
            if self.theme.treatment.motif == CHRISTMAS_MOTIF and bounds[2] - bounds[0] >= px(17):
                if not paint_christmas_scene(canvas, self.theme, bounds, px):
                    paint_christmas_ornaments(canvas, self.theme, bounds, px, limit=5)

        hero = Hero(dialog, hero_brand, lambda: word(OptionSearchField.QUESTION), dress_hero)
        hero.held = True  # until the window opens
        search_field = OptionSearchField(dialog, px, clear_search)
        hero.bind("<Button-1>", lambda event: hero.over_field(event) and search_field.focus_search())
        HeroButton(hero, "back", (px(42), px(42)), lambda: show_page(HOME), leads=True)
        # What was changed last goes back with one click; the button shows once something was changed.
        if drops_title_bar():
            HeroButton(hero, "close", (px(38), px(38)), lambda: close_window(dialog))
        hero_undo = HeroButton(hero, "undo", (px(38), px(38)), lambda: undo(0), lambda: bool(history))
        hero_undo.bind("<Enter>", lambda _event: history and show_explanation(hero_undo, undo_words()), add="+")
        hero_undo.bind("<Leave>", lambda _event: nav_hint.place_forget(), add="+")
        # Beside the version it checks (Fabi, 26.12.2026); its answers open over this window as before.
        updates = HeroButton(hero, "refresh", (px(38), px(38)), lambda: self.check_companion_update(manual=True),
                             lambda: not hero.name)
        updates.bind("<Enter>", lambda _event: show_explanation(updates, update_words()), add="+")
        updates.bind("<Leave>", lambda _event: nav_hint.place_forget(), add="+")

        def update_words():
            waiting = self.waiting_update
            return word(("Nach Updates suchen", "Check for updates")) + (word(
                (f"\nRunbook {waiting[0].version} ist da.", f"\nRunbook {waiting[0].version} is out."))
                if waiting else "")

        # The rows: as high as the window lets them be, scrolling only where they need more.
        viewport = tk.Canvas(body, width=1, height=1, bd=0, highlightthickness=0)
        search_field.viewport = viewport
        scroll = ttk.Scrollbar(body, orient="vertical", command=viewport.yview, style="Settings.Vertical.TScrollbar")

        beside_scroll = []  # what ends at the right edge of the start page: it makes room for the scroll bar there

        def sync_scroll(first, last):
            scroll.set(first, last)
            for widget in beside_scroll:
                widget.pack_configure(padx=(px(24), px(14) if float(first) > 0 or float(last) < 1 else 0))
            if float(first) > 0 or float(last) < 1:
                if not scroll.winfo_manager():
                    scroll.place(in_=viewport, relx=1, x=-px(1), rely=0.02, relheight=0.96, anchor="ne")
                    scroll.lift()
            elif scroll.winfo_manager():
                scroll.place_forget()

        viewport.configure(yscrollcommand=sync_scroll, yscrollincrement=px(24))
        sheet = tk.Frame(viewport, bd=0)
        # About as wide as it will be: before the window has its size, a sheet as wide as its own rows let them move
        # their control below the name and back without end (key rows, 25.12.2026).
        sheet_window = viewport.create_window(0, 0, anchor="nw", window=sheet, width=max(px(200), width - px(344)))
        gap = px(8)  # between tiles and between rows
        nav_hint = tk.Label(dialog, bd=0, highlightthickness=1, padx=px(9), pady=px(6), wraplength=px(320),
                            justify="left")
        active_page = None
        searching = {"on": False, "question": None}

        def fill_sheet(_event=None):
            """The sheet as wide as the window and at least as high: its rows share what is left."""
            width_, height_ = viewport.winfo_width(), viewport.winfo_height()
            if width_ <= 1:
                return
            needed = sheet.winfo_reqheight()
            viewport.itemconfigure(sheet_window, width=width_, height=max(needed, height_))
            viewport.configure(scrollregion=(0, 0, width_, max(needed, height_)))
            if needed <= height_:
                viewport.yview_moveto(0)

        viewport.bind("<Configure>", fill_sheet)
        sheet.bind("<Configure>", fill_sheet)
        sheet_job = {"id": None}

        def fit_sheet():
            """Once the rows have their final width: they leave the sheet lower or higher than fill_sheet made it,
            and it gets no <Configure> for that. It scrolled without need, or cut its rows and did not scroll."""
            def run():
                sheet_job["id"] = None
                dialog.update_idletasks()  # the timer came before the rows had asked for their new height
                fill_sheet()

            if sheet_job["id"] is None:
                sheet_job["id"] = later(30, run)

        def finish_step():
            """The new page has its sizes: the head line and the sheet follow within the same step, not after it."""
            if sheet_job["id"] is not None:
                dialog.after_cancel(sheet_job["id"])
                pending.discard(sheet_job["id"])
                sheet_job["id"] = None
            fill_sheet()
            hero.release()

        one_step = OneStep(dialog, self.native, finish_step)

        def in_one_step(change):
            """The window goes from one page to the next, into the search and out of it at once (Fabi, 26.12.2026: "der
            Aufbau der Optionenseite flackert"): measured, up to ten states in between stood on screen."""
            @wraps(change)
            def run(*args, **options):
                try:
                    with one_step():
                        hero.held = one_step.open or hero.held
                        return change(*args, **options)
                except Exception:
                    hero.held = False  # a page that failed must not leave the head line undrawn
                    raise
            return run

        def show_explanation(widget, message, *, beside=False):
            """The words of what the pointer is on: below or above it, or beside a topic, where they cover the fewest
            controls."""
            def box(item):
                return (item.winfo_rootx() - dialog.winfo_rootx(), item.winfo_rooty() - dialog.winfo_rooty(),
                        item.winfo_width(), item.winfo_height())

            x, y, wide, high = box(widget)
            left, end = x + wide + px(6), dialog.winfo_width() - px(4)
            # Beside a topic only as wide as the room there is: moved to the left it covered the topics themselves.
            nav_hint.configure(text=message, wraplength=max(px(120), min(px(320), end - left - px(22))) if beside
                               else px(320))
            nav_hint.update_idletasks()
            size = nav_hint.winfo_reqwidth(), nav_hint.winfo_reqheight()
            low = max(0, dialog.winfo_height() - size[1])
            if beside:
                spots = [(left, min(max(0, top), low)) for top in (y, y + high - size[1])]
            else:
                tops = [top for top in (y + high + px(4), y - size[1] - px(4)) if 0 <= top <= low] or [low]
                spots = [(max(0, min(start, end - size[0])), top) for top in tops for start in (x, x + wide - size[0])]
            place = hint_spot(spots, size, [box(control) for control in controls_in(body) if control is not widget])
            nav_hint.place(x=place[0], y=place[1])
            nav_hint.lift()

        # The topics of a tile at the left; they share the height of the rows beside them.
        rails, topics = {}, {}

        def show_topic_hint(key):
            message = word(PAGES[key].lead)
            if topics[key].narrow:
                message = f"{word(PAGES[key].name)}\n{message}"
            show_explanation(topics[key], message, beside=True)

        def rail_of(tile):
            """A tile's topics, built when it first opens; None where it has a single one."""
            keys = [key for key in shown_pages if PAGES[key].tile == tile]
            if len(keys) < 2:
                return None
            if tile not in rails:
                rail = rails[tile] = tk.Frame(body, bd=0)
                rail.columnconfigure(0, weight=1)
                for index, key in enumerate(keys):
                    topic = topics[key] = Topic(rail, PAGES[key].icon, lambda key=key: word(PAGES[key].name),
                                                lambda key=key: show_page(key), key)
                    topic.grid(row=index, column=0, sticky="nsew", pady=margins(index, len(keys), gap))
                    rail.rowconfigure(index, weight=1, uniform="topics")
                    topic.bind("<Enter>", lambda _event, key=key: show_topic_hint(key), add="+")
                    topic.bind("<Leave>", lambda _event: nav_hint.place_forget(), add="+")
                    if plan["looks"] is not None:
                        topic.apply(plan["look"], plan["look"].shell)
                if plan["looks"] is not None:
                    rail.configure(bg=plan["look"].shell)
            return rails[tile]

        def window_size():
            """What the window measures, or will once it shows: it opens with everything in its place."""
            return (dialog.winfo_width(), dialog.winfo_height()) if dialog.winfo_ismapped() else (width, height)

        def page_head(high):
            """The height of a page's head line with a strip of the scene below it, as long as every page keeps its rows
            without scrolling."""
            return bar.winfo_reqheight() + px(4) + max(0, min(px(60), high - fpx(570)))

        def place_hero():
            """The picture with the question and the search over the head line, as high as the tiles below leave room; a
            small window and the search itself keep the brand line and the field alone."""
            (wide, high), head = window_size(), bar.winfo_reqheight()
            if active_page != HOME:
                if search_field.winfo_manager():
                    search_field.place_forget()
                body.rowconfigure(0, minsize=page_head(high) - head - px(4))
                hero.place(x=0, y=0, relwidth=1, height=page_head(high))
                hero.arrange((0, 0, 0, 0), False, head)
                return
            place_tiles()
            field, low = px(48), head + px(2)
            top = low + field + px(14)
            if not searching["on"]:
                rows = -(-len(tiles) // tile_columns["count"])
                below = (rows * tile_least() + (rows - 1) * px(14) + first_line.winfo_reqheight()
                         + footer.winfo_reqheight() + 2 * px(14) + px(18))
                roomy = min(round(high * .43), high - below)
                if roomy >= head + field + fpx(32) * 1.35 + px(56):
                    top = roomy
            asks = top > low + field + px(14)
            field_wide = min(wide - 2 * px(20), px(720)) if asks else wide - 2 * px(20)
            block = field + px(16) + round(fpx(32) * 1.35)
            y = head + (top - head - block) * 2 // 5 + block - field if asks else low
            x, end = (wide - field_wide) // 2, field // 2
            body.rowconfigure(0, minsize=max(0, top - head - px(4)))
            hero.place(x=0, y=0, relwidth=1, height=top)
            search_field.place(x=x + end, y=y, width=field_wide - 2 * end, height=field)
            hero.arrange((x, y, field_wide, field), asks, head)
            if search_field.asked != asks:
                search_field.asked = asks
                search_field.fit_prompt()

        def warm_scenes():
            """The scenes of the tiles ahead, one at a time while nothing else is under way: their pages then open
            without the tenth of a second a scene takes."""
            waiting = [SCENES[tile] for tile in tiles]

            def warm():
                (path, top), (wide, high) = waiting.pop(0), window_size()
                warm_scene(hero, path, wide, page_head(high), plan["look"].shell, Hero.PAGE_FADE, top)
                if waiting:
                    later(80, warm)

            later(400, warm)

        def place_content():
            """The start page, the search or a page with its topics, for the width there is."""
            home_shown = active_page == HOME and not searching["on"]
            rail = None if active_page == HOME else rail_of(PAGES[active_page].tile)
            for other in rails.values():
                if other is not rail:
                    other.grid_forget()
            place_hero()
            if home_shown and not home.winfo_manager():
                home.pack(fill="both", expand=True)
            elif not home_shown and home.winfo_manager():
                home.pack_forget()
            if rail is None:
                if placed["rail"] != ():
                    placed["rail"] = ()
                    viewport.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=0)
                return
            narrow = 1 < body.winfo_width() < px(860)
            for topic in rail.winfo_children():
                if topic.narrow != narrow:
                    topic.narrow = narrow
                    topic.draw()
            if placed["rail"] == (rail, narrow) and rail.winfo_manager():
                return
            placed["rail"] = rail, narrow
            # Its column gives the width: a width of the frame's own was down to 1 pixel on the second opening.
            rail.columnconfigure(0, minsize=px(72) if narrow else px(290))
            rail.grid(row=1, column=0, sticky="nsew")
            viewport.grid(row=1, column=1, columnspan=1, sticky="nsew", padx=(px(14), 0))

        placed = {"rail": None, "job": False}

        def follow_width(_event=None):
            """After the grid is through with a new size: gridded again in the middle of it, Tk drops the rest."""
            def place():
                placed["job"] = False
                place_content()

            if not placed["job"]:
                placed["job"] = True
                later(0, place)

        def sync_head():
            """The brand and the question on the start page, elsewhere the way back and the tile's name."""
            if active_page == HOME:
                hero.show()
            else:
                tile = PAGES[active_page].tile
                hero.show(word(TILES[tile][0]), SCENES[tile])

        @in_one_step
        def show_page(key):
            nonlocal active_page
            key = OLD_PAGES.get(key, key)
            if key != HOME and key not in settings_pages:
                return
            if searching["on"]:
                end_search()
            build_page(key)
            clear_highlight()
            nav_hint.place_forget()
            for frame in (search_view, *settings_pages.values()):
                if frame.winfo_manager():
                    frame.pack_forget()
            active_page = key
            place_content()  # first: the pictures of a page draw themselves once, for the width beside the topics
            if key != HOME:
                settings_pages[key].pack(fill="both", expand=True)
            sync_head()
            for name, topic in topics.items():
                topic.select(name == key)
            if key == HOME:
                draw_tiles()
            viewport.yview_moveto(0)

        dialog.select_page = show_page
        dialog.current_page = lambda: active_page
        for key in shown_pages:
            # A tile's only topic lays its tiles right on the window, several topics share a panel.
            plain = sum(PAGES[other].tile == PAGES[key].tile for other in shown_pages) == 1
            settings_pages[key] = tk.Frame(sheet, bd=0, padx=0 if plain else px(14), pady=0 if plain else px(14))
            settings_pages[key].role, settings_pages[key].plain = "panel", plain

        # The search: as soon as something is typed, the tiles give way to the options that help, each one
        # changeable right there (Idee C).
        search_job = {"id": None}
        search_view = tk.Frame(sheet, bd=0)

        @in_one_step
        def start_search():
            if active_page != HOME:
                show_page(HOME)
            searching["on"] = True
            search_view.pack(fill="both", expand=True)
            search_field.set_active(True)
            place_content()
            build_results()

        def end_search():
            if searching["on"]:
                leave_search()

        @in_one_step
        def leave_search():
            searching["on"] = False
            searching["question"] = None
            if search_job["id"] is not None:
                dialog.after_cancel(search_job["id"])
                search_job["id"] = None
            if search_field.query.get():
                search_field.query.set("")
            clear_results()
            search_view.pack_forget()
            search_field.set_active(False)
            place_content()
            draw_tiles()

        def query_changed(*_):
            if search_job["id"] is not None:
                dialog.after_cancel(search_job["id"])
                search_job["id"] = None
            question = search_field.query.get()
            if not question:
                end_search()
            elif not searching["on"]:
                start_search()
            else:
                search_job["id"] = dialog.after(SEARCH_DELAY_MS, build_results)
            # Typed on while the page changed: Tcl calls no trace of a variable whose trace is still running.
            if dialog.winfo_exists() and search_field.query.get() != question:
                query_changed()

        watch(search_field, search_field.query, query_changed)

        def find_option(_event=None):
            if active_page != HOME:
                show_page(HOME)
            return search_field.focus_search()

        def escape(_event):
            if searching["on"]:
                clear_search()
            else:
                dialog.destroy()
            return "break"

        dialog.bind("<Escape>", escape)
        dialog.bind("<Control-f>", find_option)
        dialog.bind("<Control-F>", find_option)

        def scroll_options(steps):
            first, last = viewport.yview()
            if (steps < 0 and first > 0) or (steps > 0 and last < 1):
                nav_hint.place_forget()
                viewport.yview_scroll(steps, "units")
            return "break"

        bind_wheel(dialog, scroll_options)

        # Building blocks of the rows ---------------------------------------------------------------------------------
        def signal_light():
            return self.theme.signal_light

        def press_toggle(event):
            # Keep the normal ttk release and keyboard bindings without drawing focus on mouse clicks.
            button = event.widget
            if button.instate(("!disabled",)):
                if dialog.focus_get() == button:
                    dialog.focus_set()
                button.state(("pressed",))
            return "break"

        def muted_label(parent, value, *, role="muted", wrap=None, **options):
            label = tk.Label(parent, textvariable=caption(value), anchor="w", justify="left", bd=0, padx=0, pady=0,
                             **options)
            label.role = role
            label.caption_value = value
            if wrap:
                label.configure(wraplength=wrap)
            else:
                label.bind("<Configure>", lambda event: wrap_at(event.widget, event.width) and fit_sheet())
            return label

        def retext(label):
            if label.winfo_exists():
                label.setvar(str(label.cget("textvariable")), word(label.caption_value))

        def info_icon(parent, text):
            """The small i: a short explanation of the option under the mouse (draft: long words in the i)."""
            label = tk.Label(parent, text="i", compound="center", bd=0, padx=0, pady=0)
            label.role = "info"
            label.hover = False

            def enter(_event):
                label.hover = True
                paint_info(label)
                show_explanation(label, word(text))

            def leave(_event):
                label.hover = False
                paint_info(label)
                nav_hint.place_forget()

            label.bind("<Enter>", enter)
            label.bind("<Leave>", leave)
            scope[-1].infos.append(label)
            return label

        def paint_info(label):
            colors = plan["palette"]
            if colors is None or not label.winfo_exists():
                return
            size, ground = px(18), label.master.cget("bg")
            fill = mix_color(ground, colors.text, .26 if label.hover else .13)  # a round tile, no ring
            label.configure(image=disc(dialog, size, fill, fill), bg=ground,
                            fg=colors.text if label.hover else colors.muted,
                            font=(plan["family"], -fpx(10.5), "bold"))

        def change_dot(parent, ident):
            dot = tk.Label(parent, bd=0, padx=0, pady=0)
            dot.role = "dot"
            scope[-1].dots.setdefault(ident, []).append(dot)
            return dot

        def tip_of(option):
            if option.tip == ("second_character",):
                return lambda: second_character_summary(self.language)
            if option.id == OWN_BOOK_KEY:
                return key_text(option.tip)
            if option.action in RUNBOOK_KEY_ACTIONS:
                return lambda: runbook_key_tip(option)
            return option.tip if len(option.tip) == 2 else None

        def runbook_key_tip(option):
            """The i of the two Runbook keys, as they are set."""
            if option.action == ITEM_CHECK_ACTION:
                if not key_does_all():
                    return word(key_text(ITEM_KEY_HELP))
                return " ".join(word(key_text(text)) for text in (SECOND_KEY_TIP, option.tip)[not second_key_there():])
            if key_does_all():
                return word(key_text(SECOND_KEY_HELP))
            return word(key_text(BOOK_KEY_HELP)) + " " + word(RITUAL_SIGNS)

        def title_box(parent, option, name_text=None, *, said=False):
            """The option's name, its i and the dot that marks a value off the default, behind them the chip with what
            takes its effect right now (poe2_settings_rules). `said`: the whole tip stands under the name already, so
            the i stays away."""
            box = tk.Frame(parent, bd=0)
            line = box.line = tk.Frame(box, bd=0)
            line.grid(row=0, column=0, sticky="w")
            name = box.name_label = tk.Label(line, textvariable=caption(name_text or option_name(option)), anchor="w",
                                             justify="left", bd=0, padx=0, pady=0)
            name.role = "rowname"
            name.pack(side="left")
            if (tip := tip_of(option)) and not said:
                info_icon(line, tip).pack(side="left", padx=(px(8), 0))
            change_dot(line, option.id)
            box.chip, box.hint = reason_chip(box, option.id), None
            return box

        def reason_chip(box, ident):
            """The quiet chip behind a name: why the option does nothing right now. The mouse or the keyboard's focus
            on it reads the whole sentence, a click or Return leads to the option that causes it."""
            chip = tk.Label(box, compound="center", bd=0, padx=0, pady=0, takefocus=False)
            chip.role, chip.rule, chip.ident, chip.leads = "reason", None, ident, False
            chip.hover = chip.focused = chip.below = False

            def look(**state):
                vars(chip).update(state)
                paint_reason(chip)
                if chip.rule is not None and (chip.hover or chip.focused):
                    show_explanation(chip, word(chip.rule.why))
                else:
                    nav_hint.place_forget()

            def go(_event, *, by_key=False):
                if chip.leads:
                    nav_hint.place_forget()
                    jump(chip.rule.cause, by_key=by_key)
                return "break"

            chip.bind("<Enter>", lambda _event: look(hover=True))
            chip.bind("<Leave>", lambda _event: look(hover=False))
            chip.bind("<FocusIn>", lambda _event: look(focused=True))
            chip.bind("<FocusOut>", lambda _event: look(focused=False))
            chip.bind("<Button-1>", go)
            for key in ("<Return>", "<space>"):
                chip.bind(key, lambda event: go(event, by_key=True))
            scope[-1].reasons.append(chip)
            return chip

        def paint_reason(chip):
            colors = plan["palette"]
            if colors is None or chip.rule is None or not chip.winfo_exists():
                return
            ground, font = chip.master.cget("bg"), (plan["family"], -fpx(12))
            text = word(chip.rule.short) + (" ›" if chip.leads else "")
            measure = tkfont.Font(root=chip, font=font)
            # Never higher than the name beside it (Tk adds a pixel around a picture), so a row keeps its height when
            # the chip comes and goes.
            line = tkfont.Font(root=chip, font=(plan["family"], -fpx(15), "bold")).metrics("linespace")
            fill = field_on(ground)
            lit = chip.focused or chip.hover and chip.leads
            if lit:
                fill = mix_color(fill, colors.text, .1)
            chip.configure(text=text, bg=ground, font=font, cursor="hand2" if chip.leads else "arrow",
                           fg=colors.text if lit else colors.muted,
                           image=pill_image(chip, measure.measure(text) + px(20),
                                            min(line - 2, measure.metrics("linespace") + px(4)), fill))

        def place_reason(box, width):
            """The name wraps at the room it has; its chip stands behind it or, without the room, below."""
            name, chip = box.name_label, box.chip
            # The i and the dot by themselves: the line's own width still is the one of before a new wrap, and the
            # name then changed between two wraps without end.
            beside = sum(widget.winfo_reqwidth() + px(8) for widget in box.line.pack_slaves() if widget is not name)
            taken = 0
            if chip.rule is not None:
                natural = tkfont.Font(root=name, font=name.cget("font")).measure(name.cget("text"))
                taken = chip.winfo_reqwidth() + px(10)
                below = chip.below = natural + beside + taken > width - (4 if chip.below else 0)
                chip.grid(row=int(below), column=int(not below), sticky="w", padx=0 if below else (px(10), 0),
                          pady=(px(2), 0) if below else 0)
                taken = 0 if below else taken
            else:
                chip.grid_forget()
            room = max(px(80), width - beside - taken)
            # Two columns in a narrow window: rather smaller letters than a word in two parts ("Runbook-Ta/ste").
            high = fpx(15)
            while high > px(12) and longest_word(name, plan["family"], high, name.cget("text")) > room - 4:
                high -= 1
            if high != getattr(name, "high", None) and plan["palette"] is not None:
                name.high = high
                name.configure(font=(plan["family"], -high, "bold"))
            if wrap_at(name, room):
                fit_sheet()

        def lock_label(label, locked):
            """A name, the words under it or a number that step back while their option does nothing."""
            label.locked = locked
            if plan["palette"] is not None:
                paint_label(label, label.master.cget("bg"))

        switch_language = caption(lambda: self.language)

        def switch(parent, ident):
            """The switch at a row's right end; the row's name stands at the left, so it has no words of its own."""
            variable = model[ident].var
            control = SettingsSwitch(parent, language=switch_language, px=px, variable=variable, bare=True,
                                     command=lambda: change(ident, variable.get()))
            control.button.bind("<ButtonPress-1>", press_toggle)
            return control

        def settings_dropdown(parent, width_chars, ground):
            box = ttk.Combobox(parent, style="Settings.Guide.TCombobox", state="readonly", width=width_chars)
            bind_wheel(box, scroll_options)
            scope[-1].boxes.append((box, ground))
            return box

        def inline_button(parent, value, command, tone="card", *, reference=False):
            button = plan_button(parent, tone, ground_now[-1], padding=(px(13), px(5)), command=command,
                                 textvariable=caption(value), compound="left" if reference else None)
            if reference:
                button.reference = True
            return button

        def open_reference(category, **target):
            dialog.withdraw()
            self.open_lookup(category, **target)

        def link(parent, value, command):
            """The place of a found option under its name; a click leads there."""
            label = tk.Label(parent, textvariable=caption(value), anchor="w", bd=0, padx=0, pady=0, cursor="hand2")
            label.role = "from"
            label.bind("<Button-1>", lambda _event: (command(), "break")[1])
            label.bind("<Enter>", lambda _event: label.configure(fg=plan["palette"].text))
            label.bind("<Leave>", lambda _event: label.configure(fg=plan["palette"].muted))
            return label

        segment_choices = {
            "map_visibility": lambda: list(PANEL_VISIBILITY_MODES.items()),
            "timer_view": lambda: [("full", ("Aktzeiten", "Act times")), ("compact", ("Nur Zahlen", "Digits only"))],
            "font": lambda: list(FONT_STYLES.items()),
            "bar_edge": lambda: list(TOP_BAR_EDGES.items()),
            "page_height": lambda: [("compact", ("Kompakt", "Compact")),
                                    ("expanded", VERTICAL_PAGE_HEIGHTS["expanded"])],
            "language": lambda: [("de", ("Deutsch", "Deutsch")), ("hybrid", ("Hybrid", "Hybrid")),
                                 ("en", ("English", "English"))],
            "price_view": lambda: [(key, (name, name)) for key, name, _ in view_choices(self.language)
                                   if key not in PRICE_CARDS],
            "price_style": lambda: list(PRICE_STYLES.items()),
            "price_first": lambda: list(poe2_price_modes.FIRST_MODES.items()),
            "trade_site": lambda: list(TRADE_SITE_CHOICES.items()),
        }

        def recommended(key, name):
            if key != PRICE_VIEW:
                return name
            return f"{name} (recommended)" if english() else f"{name} (empfohlen)"

        list_choices = {
            # Intelligent first: the default view (draft order).
            "mode": lambda: [(key, MODE_LABELS[key]) for key in CAMPAIGN_CARDS],
            "layout": lambda: list(LAYOUT_CHOICES),
            "price_view": lambda: [(key, (recommended(key, name),)) for key, name, _ in view_choices(self.language)],
            "theme": lambda: [(name, (theme_label(name, "de"), theme_label(name, "en"))) for name in THEMES],
            "card_background": lambda: list(CARD_BACKGROUNDS.items()),
            "card_accents": lambda: list(CARD_ACCENTS.items()),
            "menu_background": lambda: list(MENU_BACKGROUNDS.items()),
            "experience": lambda: [(key, entry[:2]) for key, entry in EXPERIENCE_LEVELS.items()],
            "hideout_start": lambda: start_choices(poe2_ssf.ssf_mode(self.prefs)),
        }
        choice_hints = {
            "price_view": lambda: next(text for key, _, text in view_choices(self.language) if key == view_key(self)),
            "experience": lambda: EXPERIENCE_LEVELS[self.experience_level][2 + english()],
        }
        slider_units = {"zoom": " %", "text_size": " %", "transparency": " %", "width": " px", "height": " px"}

        def value_text(ident, value):
            option = BY_ID[ident]
            if isinstance(value, bool):
                return word(("Ein", "On") if value else ("Aus", "Off"))
            if ident.startswith("key:"):
                return value or word(("aus", "off"))
            if ident == "price_view":
                return next((name for key, name, _ in view_choices(self.language) if key == value), str(value))
            for choices in (segment_choices, list_choices):
                if ident in choices:
                    return next((word(label) for key, label in choices[ident]() if key == value), str(value))
            if option.kind == "slider":
                return f"{value}{slider_units[ident]}"
            return str(value)

        def segments(parent, ident):
            """The choices side by side in a dark pill, the chosen one blue."""
            box = tk.Frame(parent, bd=0, padx=px(6), pady=px(4))
            box.role = "pill"
            ground = tk.Label(box, bd=0, padx=0, pady=0)
            ground.role = "pillground"
            ground.place(x=-px(6), y=-px(4))
            box.ground = ground
            box.bind("<Configure>", lambda _event: paint_pill(box))
            buttons = []
            for value, label in segment_choices[ident]():
                button = ttk.Button(box, textvariable=caption(label), cursor="hand2", takefocus=True,
                                    command=lambda value=value: change(ident, value))
                button.pack(side="left")
                buttons.append(button)
                scope[-1].segments.append((button, ident, value))
            target = scope[-1]
            on_sync(ident, lambda: dress_segments(target))
            box.air = SEGMENT_AIR

            def natural():
                """The width with all of the air around the words."""
                return box.winfo_reqwidth() + 2 * len(buttons) * (px(SEGMENT_AIR) - px(box.air))

            def squeeze(room):
                """A narrow window: the words stand closer rather than the last one losing its end."""
                over = natural() - room
                air = next((air for air in range(SEGMENT_AIR, 3, -1)
                            if 2 * len(buttons) * (px(SEGMENT_AIR) - px(air)) >= over), 3)
                if air != box.air:
                    box.air = air
                    dress_segments(target)

            box.natural, box.squeeze = natural, squeeze

            def set_state(states):
                for button in buttons:
                    button.state(states)
                    button.configure(takefocus="disabled" not in states)

            box.set_state = set_state
            return box

        def paint_pill(box):
            if plan["palette"] is None or box.winfo_width() <= 1:
                return
            box.configure(bg=box.master.cget("bg"))
            box.ground.configure(bg=box.master.cget("bg"), image=pill_image(
                box, box.winfo_width(), box.winfo_height(), plan["palette"].shell))
            box.ground.lower()

        def dress_segments(target):
            if plan["looks"] is None:
                return
            target.segments[:] = [item for item in target.segments if item[0].winfo_exists()]
            for button, ident, value in target.segments:
                selected = model[ident].var.get() == value
                air = button.master.air
                name = plan_style("selected" if selected else "quiet", "shell", selected,
                                  "Seg.Settings." if air == SEGMENT_AIR else f"Close{air}.Seg.Settings.")
                style.configure(name, padding=(px(air), px(4)))
                button.configure(style=name)

        def dropdown(parent, ident, width_chars=26):
            box = settings_dropdown(parent, width_chars, ground_now[-1])

            def fill():
                choices = list_choices[ident]()
                box.configure(values=[word(label) for _, label in choices])
                keys = [key for key, _ in choices]
                current = model[ident].var.get()
                if current in keys:
                    box.current(keys.index(current))

            def selected(_event):
                index = box.current()
                choices = list_choices[ident]()
                if 0 <= index < len(choices):
                    change(ident, choices[index][0])
                if box.winfo_exists():  # the experience level opens the options anew
                    fill()

            fill()
            box.bind("<<ComboboxSelected>>", selected)
            on_sync(ident, fill)
            scope[-1].refresh.append(fill)
            return box

        def slider(parent, ident):
            unit = slider_units[ident]
            low, high, value = slider_range(ident)

            def moving(value):
                """In the hand the slider shows its number and the picture below, the HUD follows when it is let go."""
                number.configure(text=f"{value}{unit}")
                in_hand[ident] = value
                if value == model[ident].get():
                    del in_hand[ident]  # back where it was: there is nothing to let go
                draw_scenes()

            def let_go(value):
                in_hand.clear()
                change(ident, value)

            control = BrassSlider(parent, low, high, value, let_go, px, moving)
            control.configure(height=px(24), width=px(230))
            number = tk.Label(parent, text=f"{value}{unit}", width=7, anchor="e", bd=0)
            number.role = "value"

            def follow(*_):
                current = model[ident].var.get()
                control.set(current, notify=False)
                number.configure(text=f"{control.value}{unit}")
                draw_scenes()

            watch(control, model[ident].var, follow)
            scope[-1].sliders.append((ident, control, number))
            return control, number

        in_hand = {}  # {option: value} of a slider being dragged

        def draw_scenes():
            """The picture under the sliders follows them."""
            for scene in pages_scope.scenes:
                if scene.winfo_exists() and scene.winfo_ismapped():
                    scene.draw()

        canonical = {}

        def prompt_on(entry, variable, text):
            """Words in an empty field that waits for its input."""
            prompt = tk.Label(entry.master, textvariable=caption(text), bd=0, padx=0, pady=0, cursor="xterm")
            prompt.role = "prompt"
            prompt.bind("<Button-1>", lambda _event: entry.focus_set())
            centred = str(entry.cget("justify")) == "center"

            def follow(*_):
                if not entry.winfo_exists():
                    return
                if variable.get() or entry.focus_get() is entry:
                    prompt.place_forget()
                else:
                    prompt.place(in_=entry, **({"relx": .5, "anchor": "center"} if centred else
                                               {"x": px(12), "anchor": "w"}), rely=.5)
                    prompt.lift()

            def follow_mouse(event):
                """The words keep the colour of the field, which is lit under the mouse."""
                prompt.lit = event.type == tk.EventType.Enter
                paint_prompt(prompt)

            entry.bind("<Enter>", follow_mouse, add="+")
            entry.bind("<Leave>", follow_mouse, add="+")
            entry.bind("<FocusIn>", follow, add="+")
            entry.bind("<FocusOut>", follow, add="+")
            watch(entry, variable, follow)
            follow()
            return prompt

        def paint_prompt(prompt):
            colors = plan["palette"]
            if colors is None or not prompt.winfo_exists():
                return
            field = field_on(prompt.master.cget("bg"))
            prompt.configure(bg=mix_color(field, colors.text, .06) if getattr(prompt, "lit", False) else field,
                             fg=colors.muted, font=(plan["family"], -fpx(13)))

        def key_field(parent, action, *, home=False):
            """A key's field; `home`: the one at the key's own place, the field saving reads (hotkey_fields)."""
            entry = ttk.Entry(parent, textvariable=key_vars[action], width=16, justify="center")
            entry.key_width = 16
            if home and scope[-1] is pages_scope:
                canonical.setdefault(action, entry)
            scope[-1].entries.append((entry, ground_now[-1]))
            self._capture_hotkey(entry)
            for sequence in ("<KeyRelease>", "<FocusOut>"):  # a longer key takes the room it needs
                entry.bind(sequence, lambda _event: entry.configure(width=key_columns(entry)), add="+")
            prompt_on(entry, key_vars[action], ("Taste wählen", "Choose key"))
            return entry

        def key_columns(entry):
            """A key field's width in signs. Large writing: the room goes to the name beside it, as far as the key
            itself keeps all of it ("Strg+Umschalt+F9" ended at "Strg+Umsch")."""
            large = self.text_size > 100
            columns = min(entry.key_width, max(11, round((1450 if large else 1600) / self.text_size)))
            font = tkfont.Font(root=entry, font=entry.cget("font"))
            return max(columns, -(-font.measure(entry.get()) // font.measure("0")) + 1 if entry.get() else 0)

        def layout_tiles(parent):
            tiles = tk.Frame(parent, bd=0)
            for index, (value, label) in enumerate(LAYOUT_CHOICES):
                tile = tk.Frame(tiles, bd=0, padx=px(10), pady=px(9), cursor="hand2")
                picture = tk.Canvas(tile, bd=0, highlightthickness=0, cursor="hand2")
                picture.pack()
                name = tk.Label(tile, textvariable=caption(label), bd=0, cursor="hand2")
                name.role = "tile"
                name.pack(pady=(px(6), 0))
                for widget in (tile, picture, name):
                    widget.bind("<Button-1>", lambda _event, value=value: change("layout", value))
                tile.grid(row=0, column=index, sticky="n", padx=(px(12) if index else 0, 0))
                scope[-1].thumbs.append((tile, picture, name, value))
            target, tiles.picture = scope[-1], px(225)
            on_sync("layout", lambda: paint_tiles(target))

            def fit(event):
                # A narrow window shows smaller pictures: the last places stood beyond its edge, out of reach.
                if event.widget is not parent or event.width <= 1:
                    return
                count = len(LAYOUT_CHOICES)
                room = event.width - 2 * parent.winfo_pixels(parent.cget("padx")) - px(12) * (count - 1)
                width = max(px(60), min(px(225), room // count - 2 * px(10)))
                if width != tiles.picture:
                    tiles.picture = width
                    paint_tiles(target)

            parent.bind("<Configure>", fit, add="+")
            return tiles

        def paint_tiles(target):
            colors = plan["palette"]
            if colors is None:
                return
            thumbs = [thumb for thumb in target.thumbs if thumb[0].winfo_exists()]
            high = fpx(13)
            while high > px(9) and any(longest_word(name, plan["family"], high, name.cget("text")) > tile.master.picture
                                       for tile, _picture, name, _value in thumbs):
                high -= 1
            for tile, picture, name, value in thumbs:
                selected = model["layout"].var.get() == value
                ground = self.theme.active if selected else colors.shell
                tile.configure(bg=ground)
                card_corners(tile, ground, ground, tile.master.cget("bg"), px(12), corner_images)
                picture.configure(bg=ground)
                draw_layout(picture, value, selected, tile.master.picture)
                # The same size for all three, the one in which the longest word ("Symbolleisten") keeps to one line.
                name.configure(bg=ground, fg=colors.text if selected else colors.muted, wraplength=tile.master.picture,
                               font=(plan["family"], -high, "bold" if selected else "normal"))

        # Rows: a tile with the name at the left and the control at the right. `result`: a hit of the search, with the
        # way to its page under the name; `second`: a further row of an option that lives on another page.
        page_rows = {}
        ground_now = ["row"]

        def register_row(option, widget, set_state=None, *, second=False):
            scope[-1].rows.append((option, widget, set_state))
            if scope[-1] is pages_scope and not second:
                page_rows[option.id] = widget

        def row_tile(parent, option, *, note=None, result=False, second=False, name=None):
            """(row, names, slot): the tile, the column with its name and the place for its control. In a narrow
            window the control moves below the name."""
            row = tk.Frame(parent, bd=0, padx=px(20), pady=px(8))
            row.role, row.ground = "row", ground_now[-1]
            row.columnconfigure(0, weight=1)
            row.rowconfigure(0, weight=1)
            names = tk.Frame(row, bd=0)
            names.grid(row=0, column=0, sticky="ew")
            tip = tip_of(option)
            said = isinstance(note, tuple) and note == tip
            title = title_box(names, option, name or (MIRRORED.get(option.id) if second else None), said=said)
            title.pack(anchor="w")

            # Beside a wide control a long name wraps instead of losing its end; the i and the dot stay.
            names.bind("<Configure>", lambda event: place_reason(title, event.width), add="+")
            if result:
                link(names, tuple(f"{place} ›" for place in PAGES[option.page].path),
                     lambda: jump(option.id)).pack(anchor="w", pady=(px(1), 0))
            elif note:
                hint = title.hint = muted_label(names, note)
                hint.pack(fill="x", pady=(px(2), 0))
                if callable(note):
                    for ident in (option.id, "runbook_note", "keys", "build_open"):
                        on_sync(ident, lambda: retext(hint))
            slot = tk.Frame(row, bd=0)
            slot.grid(row=0, column=1, sticky="e", padx=(px(16), 0))

            def fit(event):
                if event.widget is row and event.width > 1:
                    fit_width(event.width)

            def fit_width(width):
                control = getattr(row, "control", None)  # what can give of its width (segments, line_of_buttons)
                wide = slot.winfo_reqwidth() if control is None else control.natural()
                # A word of the name keeps to one line ("zurückhole/n" beside a long key).
                line = [widget.winfo_reqwidth() + px(8) for widget in title.line.pack_slaves()
                        if widget is not title.name_label]
                word_room = getattr(row, "least", int)()
                if plan["palette"] is not None:
                    longest = longest_word(row, plan["family"], fpx(15), title.name_label.cget("text"))
                    word_room = max(word_room, longest + sum(line) + px(4))
                # Once below, it comes back only with a few pixels more: at the very width the odd pixel the grid gives
                # now to one of two rows, now to the other sent it up and down without end (as in wrap_at).
                was_below = getattr(row, "below", False)
                # The chip under the name keeps its words, too ("Nur mit Symbolleisten" lost its end in a narrow window).
                chip = 0 if title.chip.rule is None else title.chip.winfo_reqwidth()
                below = (width < wide + px(40 + 16) + max(px(130), chip, word_room)
                         + (4 if was_below else 0))
                if below != was_below:
                    row.below = below
                    slot.grid(row=1 if below else 0, column=0 if below else 1, sticky="w" if below else "e",
                              padx=0 if below else (px(16), 0), pady=(px(6), 0) if below else 0)
                if control is not None:
                    control.squeeze(width - px(40) if below else wide)

            row.bind("<Configure>", fit, add="+")
            row.names, row.slot, row.fit_width = names, slot, fit_width
            return row, names, slot

        def gives_way(row, control):
            """`control` gives of its width where the row has too little. Its words change with the language and the
            choice, so it is asked again whenever it got another width."""
            row.control = control
            control.bind("<Configure>",
                         lambda _event: row.winfo_width() > 1 and row.fit_width(row.winfo_width()), add="+")

        def line_of_buttons(slot, buttons):
            return line_of_controls(slot, lambda box: [inline_button(box, value, command, reference=reference)
                                                       for value, command, reference in buttons])

        def line_of_controls(slot, build):
            """What build(box) makes beside each other, in a narrow window in as many lines as it needs."""
            box = tk.Frame(slot, bd=0)
            shown = box.shown = build(box)
            lines = [tk.Frame(box, bd=0) for _ in shown]
            for line in lines:
                line.lower()
            box.rows = None

            def natural():
                return sum(button.winfo_reqwidth() for button in shown) + px(8) * (len(shown) - 1)

            def squeeze(room):
                rows, used = [[]], 0
                for button in shown:
                    wide = button.winfo_reqwidth()
                    if rows[-1] and used + px(8) + wide > room:
                        rows.append([])
                    used = used + px(8) + wide if rows[-1] else wide
                    rows[-1].append(button)
                if rows == box.rows:
                    return
                box.rows = rows
                for widget in (*lines, *shown):
                    widget.pack_forget()
                for index, (line, row) in enumerate(zip(lines, rows)):
                    line.pack(anchor="w", pady=(px(6) if index else 0, 0))
                    for button in row:
                        button.pack(in_=line, side="left", padx=(px(8) if button is not row[0] else 0, 0))

            box.natural, box.squeeze = natural, squeeze
            squeeze(natural())
            return box

        def switch_row(parent, option, **place):
            row, names, slot = row_tile(parent, option, **place)
            control = switch(slot, option.id)
            control.pack()

            def toggle(_event):
                control.button.invoke()

            # The whole row switches, as the words beside a switch did before.
            title = names.winfo_children()[0]
            words = [widget for widget in (row, names, *names.winfo_children(), title.line,
                                           *title.line.winfo_children())
                     if getattr(widget, "role", None) not in ("info", "from")]
            for widget in words:
                widget.bind("<Button-1>", toggle, add="+")
                widget.configure(cursor="hand2")

            def set_state(states):
                control.state(states)
                for widget in words:
                    widget.configure(cursor="arrow" if "disabled" in states else "hand2")

            register_row(option, row, set_state, second=place.get("second", False))
            return row

        def warning_line(names):
            warning = tk.Label(names, anchor="w", justify="left", bd=0, padx=0, pady=0, wraplength=px(300))
            warning.role = "warning"
            return warning

        def key_does_all():
            """Whether each of the two Runbook keys does everything, by what the fields and the switch show."""
            return runbook_key_does_all(self, {action: key_vars[action].get() for action in RUNBOOK_KEY_ACTIONS})

        def second_key_there():
            return bool(key_vars[RUNESHAPE_ACTION].get().strip()) or not key_does_all()

        def key_row(parent, option, **place):
            first = option.action == ITEM_CHECK_ACTION
            if first and not place.get("second") and not place.get("result"):
                return runbook_key_card(parent, option, **place)
            return plain_key_row(parent, option, **place)

        def plain_key_row(parent, option, **place):
            runbook = option.action in RUNBOOK_KEY_ACTIONS
            if runbook:
                place["name"] = lambda: word(RUNBOOK_KEY_NAMES[option.action][not key_does_all()])
            row, names, slot = row_tile(parent, option, **place)
            if runbook:
                label = names.winfo_children()[0].name_label
                label.caption_value = place["name"]
                on_sync("runbook_note", lambda: retext(label))
            entry = row.entry = key_field(slot, option.action, home=not place.get("second") and not place.get("result"))
            entry.pack()
            scope[-1].keys.append((entry, warning_line(names), option.action))
            register_row(option, row, second=place.get("second", False))
            return row

        def runbook_key_card(parent, option, **place):
            """The Runbook key, one card for all of it (Fabi, 26.12.2026): the key with what it does, below it the
            switch that gives the price check its own, with what the other key does then (Fabi, 27.12.2026: "macht
            keinen Sinn, die Bezeichnung Runenbuch"). A second key that does the same stands beside the first, the
            reading key in a field of its own beside it: with either the page fits its window without scrolling."""
            card = tk.Frame(parent, bd=0)
            card.role, card.ground = "row", ground_now[-1]
            card.rowconfigure((0, 1), weight=1)
            # A little closer than rows on their own: with one key the page fits its window without scrolling.
            first = plain_key_row(card, option, **place)
            own = switch_row(card, BY_ID[OWN_BOOK_KEY], note=key_text(BY_ID[OWN_BOOK_KEY].tip))
            own.configure(pady=px(1))
            own.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(0, px(4)))
            apart = plain_key_row(card, BY_ID[f"key:{RUNESHAPE_ACTION}"])
            for row in (first, apart):
                row.configure(pady=px(6))
            note = first.names.winfo_children()[0].hint
            note.caption_value = lambda: (word(key_text(BOTH_KEYS_HELP)) if beside.winfo_manager() else
                                          key_note(ITEM_CHECK_ACTION))
            beside = key_field(first.slot, RUNESHAPE_ACTION)
            scope[-1].keys.append((beside, warning_line(first.names), RUNESHAPE_ACTION))
            away = link(first.slot, ("×", "×"), lambda: (dialog.focus_set(), key_vars[RUNESHAPE_ACTION].set("")))
            more = link(first.slot, ("+", "+"), lambda: add_second())
            more.bind("<Enter>", lambda _event: show_explanation(more, word(RUNBOOK_KEY_NAMES[RUNESHAPE_ACTION][0])),
                      add="+")
            more.bind("<Leave>", lambda _event: nav_hint.place_forget(), add="+")
            first.entry.pack_configure(side="left")
            adding = {"on": False}

            def add_second():
                nav_hint.place_forget()
                adding["on"] = True
                follow()
                beside.focus_set()

            def left(_event):
                adding["on"] = False
                card.after_idle(follow)

            def follow(*_):
                if not card.winfo_exists():
                    return
                together = key_does_all()
                card.columnconfigure((0, 1), weight=1, uniform="" if together else "keys")
                first.grid(row=0, column=0, columnspan=2 if together else 1, sticky="nsew")
                # Side by side what each key does stands in its i and under the switch.
                note.pack(fill="x", pady=(px(2), 0)) if together else note.pack_forget()
                apart.grid_remove() if together else apart.grid(row=0, column=1, sticky="nsew")
                # Emptied while the player is still in it, it stays: the next key may follow.
                pair = together and (second_key_there() or adding["on"] or beside.focus_get() is beside)
                for entry in (first.entry, beside, apart.entry):
                    # Side by side a field is as wide as its key needs, the names beside them keep to one line.
                    entry.key_width = (11 if pair else 16 if together else max(11, min(16, len(entry.get()))))
                    entry.configure(width=key_columns(entry))
                for widget in (beside, away):
                    widget.pack(side="left", padx=(px(8), 0)) if pair else widget.pack_forget()
                more.pack(side="left", padx=(px(8), 0)) if together and not pair else more.pack_forget()
                retext(note)
                canonical[RUNESHAPE_ACTION] = beside if pair else apart.entry
                card.after_idle(refit)

            def refit():
                # Another width of the fields can move them below the name or back.
                if first.winfo_exists() and first.winfo_width() > 1:
                    first.fit_width(first.winfo_width())

            on_sync("runbook_note", follow)
            beside.bind("<FocusOut>", left, add="+")
            follow()
            return card

        def picture_cards(parent, ident, choices, columns):
            """Choices as pictures; `choices`: (value, picture, name, few words)."""
            grid = tk.Frame(parent, bd=0)
            cards = []
            for index, (value, picture, name, text) in enumerate(choices):
                card = PictureCard(grid, picture, name, text, lambda value=value: change(ident, value),
                                   height=190 if columns > 2 else 210)
                row, column = divmod(index, columns)
                card.grid(row=row, column=column, sticky="nsew", padx=margins(column, columns, px(12)),
                          pady=margins(row, -(-len(choices) // columns), px(12)))
                grid.columnconfigure(column, weight=1, uniform="cards")
                grid.rowconfigure(row, weight=1, uniform="cards")
                card.value = value
                cards.append(card)
            scope[-1].cards.extend(cards)

            def follow():
                for card in cards:
                    if card.winfo_exists():
                        card.select(model[ident].var.get() == card.value)

            on_sync(ident, follow)
            follow()
            grid.set_state = lambda states: [card.state(states) for card in cards]
            return grid

        def price_view_row(parent, option, **place):
            """The three views most players take as pictures, the other three side by side below them."""
            if place.get("result"):
                return choice_row(parent, option, **place)
            box = tk.Frame(parent, bd=0)
            box.columnconfigure(0, weight=1)
            box.rowconfigure(0, weight=1)

            def name_of(key):
                return next(name for each, name, _ in view_choices(self.language) if each == key)

            def others_note():
                """What the chosen one of them does; while a picture is chosen, what there is to find."""
                if view_key(self) not in PRICE_CARDS:
                    return choice_hints["price_view"]()
                return word(("Nebeneinander, als kleine Karte oder als Leiste am Rand.",
                             "Side by side, as a small card or as a strip at the edge."))

            cards = [(key, key, lambda key=key: name_of(key), lambda text=text: word(text))
                     for key, text in PRICE_CARDS.items()]
            pictures = picture_cards(box, option.id, cards, 3)
            pictures.grid(row=0, column=0, sticky="nsew")
            row, _names, slot = row_tile(box, option, name=("Weitere Ansichten", "More views"), note=others_note)
            views = segments(slot, option.id)
            views.pack()
            gives_way(row, views)
            row.grid(row=1, column=0, sticky="ew", pady=(gap, 0))

            def set_state(states):
                pictures.set_state(states)
                views.set_state(states)

            register_row(option, box, set_state)
            return box

        def mode_row(parent, option, **place):
            if place.get("result"):
                return choice_row(parent, option, **place)
            grid = picture_cards(parent, option.id, [
                (key, key, lambda key=key: word(MODE_LABELS[key]), lambda text=text: word(text))
                for key, text in CAMPAIGN_CARDS.items()], 2)
            register_row(option, grid)
            return grid

        def choice_row(parent, option, **place):
            row, _names, slot = row_tile(parent, option, **place)
            if option.id == "theme":
                swatches = tk.Canvas(slot, height=px(22), width=px(75), highlightthickness=0, bd=0)
                swatches.pack(side="left", padx=(0, px(10)))
                swatches.role = "swatches"
            box = dropdown(slot, option.id, 36 if option.id == "experience" else 26)
            box.pack(side="left")
            register_row(option, row, box.state)
            return row

        def segment_row(parent, option, **place):
            row, _names, slot = row_tile(parent, option, **place)
            pill = segments(slot, option.id)
            pill.pack()
            gives_way(row, pill)
            register_row(option, row, pill.set_state)
            return row

        def slider_row(parent, option, **place):
            row, _names, slot = row_tile(parent, option, **place)
            control, number = slider(slot, option.id)
            control.pack(side="left")
            number.pack(side="left", padx=(px(6), 0))

            def set_state(states):
                control.state(states)
                lock_label(number, "disabled" in states)

            register_row(option, row, set_state)
            return row

        def layout_row(parent, option, **place):
            if place.get("result"):
                return choice_row(parent, option, **place)
            row, names, slot = row_tile(parent, option, **place)
            slot.grid_forget()
            row.unbind("<Configure>")
            row.rowconfigure(0, weight=0)
            row.rowconfigure(1, weight=1)
            names.grid(pady=(px(6), 0))
            layout_tiles(row).grid(row=1, column=0)
            register_row(option, row)
            return row

        def button_row(parent, option, **place):
            row, _names, slot = row_tile(parent, option, **place)
            buttons = line_of_buttons(slot, row_buttons[option.id])
            buttons.pack()
            gives_way(row, buttons)
            register_row(option, row)
            return row

        def explained(widget, text):
            """What a control without an i does, while the mouse is on it."""
            widget.bind("<Enter>", lambda _event: show_explanation(widget, word(text)), add="+")
            for event in ("<Leave>", "<ButtonPress-1>"):
                widget.bind(event, lambda _event: nav_hint.place_forget(), add="+")

        def checklist_card(parent, option, **place):
            """The new run checklist and below it the earlier ones, in one card (Fabi, 01.01.2027)."""
            card = tk.Frame(parent, bd=0)
            card.role, card.ground = "row", ground_now[-1]
            card.columnconfigure(0, weight=1)
            fresh = button_row(card, option, **place)
            fresh.grid(row=0, column=0, sticky="nsew")
            explained(fresh.control.shown[0], RUN_TIPS["new"])
            earlier = BY_ID["checklist_runs"]
            row = runs_row(card, earlier, note=earlier.tip)

            def place_row(there):
                card.rowconfigure(0, weight=1)
                card.rowconfigure(1, weight=int(there))
                row.grid(row=1, column=0, sticky="nsew") if there else row.grid_remove()

            row.place_row = place_row
            place_row(bool(row.runs))
            return card

        def runs_row(parent, option, **place):
            """An earlier run to choose, with what can be done to it. Without one the row stays away."""
            row, _names, slot = row_tile(parent, option, **place)
            row.runs, row.place_row = [], None

            def chosen_one():
                return self.chosen_run(row.runs)

            def controls(box):
                row.picker = settings_dropdown(box, 20, ground_now[-1])
                return [row.picker, inline_button(box, OPEN_AGAIN, lambda: self.open_earlier_run(
                            chosen_one(), parent=dialog)),
                        inline_button(box, DELETE, lambda: self.delete_earlier_run(chosen_one(), parent=dialog))]

            line = line_of_controls(slot, controls)
            line.pack()
            gives_way(row, line)
            explained(row.picker, lambda: f"{word(RUN_TIPS['pick'])} {chosen_one().when}")
            for control, tip in zip(line.shown[1:], ("open", "delete")):
                explained(control, RUN_TIPS[tip])
            picker = row.picker
            picker.bind("<<ComboboxSelected>>", lambda _event: self.choose_earlier_run(row.runs[picker.current()].id))

            def follow():
                if not row.winfo_exists():
                    return
                there, row.runs = bool(row.runs), self.earlier_runs()
                picker.configure(values=[run.name for run in row.runs],
                                 width=max(20, *(len(run.name) + 1 for run in row.runs), 0))
                if row.runs:
                    picker.current(row.runs.index(chosen_one()))
                if bool(row.runs) != there:
                    if row.place_row is not None:
                        row.place_row(not there)
                        fit_sheet()
                    if searching["on"]:
                        later(0, build_results)  # the search shows the row only while there is a run

            on_sync(option.id, follow)
            scope[-1].refresh.append(follow)
            follow()
            register_row(option, row)
            return row

        def build_row(parent, option, **place):
            if option.id == "checklist_run" and not place.get("result"):
                return checklist_card(parent, option, **place)
            return row_kinds[option.kind](parent, option, **place)

        # Commands of the plain buttons.
        def show_sections(names):
            section_names = [option.id.split(":", 1)[1] for option in OPTIONS
                             if option.id.startswith("section:") and option.id in available]
            self.set_sections_visible(names, section_names)
            for name in section_names:
                model[f"section:{name}"].var.set(name in names)
                sync(f"section:{name}")
            refresh_marks()

        row_buttons = {
            "checklist_run": ((("Neu beginnen", "Start over"), lambda: self.start_checklist_run(dialog), False),),
            "hidden_tips": ((("Wieder zeigen", "Show again"), self.show_hidden_tips, False),),
            "game_settings": ((("Ansehen", "Open"), lambda: open_reference(
                "tips", entry=game_settings_guide(self.language)), True),),
            "game_keys": ((("Ansehen", "Open"), lambda: open_reference("shortcuts", subcategory="game"), True),),
            "well": ((("Zur Runbook-Taste", "To the Runbook key"), lambda: jump(f"key:{ITEM_CHECK_ACTION}"), False),),
            "section_presets": ((("Nur Tipps (ohne Spoiler)", "Tips only (no spoilers)"),
                                 lambda: show_sections({"Tipps"}), False),
                                (("Alle einblenden", "Show all"),
                                 lambda: show_sections({option.id.split(":", 1)[1] for option in OPTIONS
                                                        if option.id.startswith("section:")}), False)),
            "open_now": ((("Willkommen", "Welcome"), self.open_welcome, False),
                         (("Tutorial", "Tutorial"), self.open_tutorial, False),
                         (("Neuerungen", "What's new"), self.open_news, False)),
        }

        # The rows that are more than one control ---------------------------------------------------------------------
        def status_row(parent, option, **place):
            if option.id == "website_status":
                # One chip per source, with the reason of a failed download in the same line.
                row, names, slot = row_tile(parent, option, **place)
                for index, key in enumerate(("lexicon", "builds")):
                    chip(slot, lambda key=key: self.website_status(key)).pack(
                        anchor="e", pady=(px(5) if index else 0, 0))
            else:
                place["note"] = server.get_location_status().get("message", "") or None
                row, names, slot = row_tile(parent, option, **place)
                inline_button(slot, "Client.txt wählen", self.pick_client_log).pack()
            register_row(option, row)
            return row

        def obs_row(parent, option, **place):
            row, names, slot = row_tile(parent, option, **place)
            address = f"http://127.0.0.1:{self.http.server_port}/hud-overlay.html"
            shown_address = tk.Label(names, text=address, anchor="w", justify="left", bd=0, padx=0, pady=0)
            shown_address.role = "code"
            shown_address.pack(anchor="w", pady=(px(2), 0))
            row.least = shown_address.winfo_reqwidth  # the address keeps its end, in the smallest window in two lines
            names.bind("<Configure>", lambda event: wrap_at(shown_address, event.width), add="+")
            copy_text = caption(("Adresse kopieren", "Copy address"))
            copy = plan_button(slot, "card", ground_now[-1], padding=(px(13), px(5)), textvariable=copy_text)

            def copy_address():
                dialog.clipboard_clear()
                dialog.clipboard_append(address)
                copy_text.set(word(("Kopiert ✓", "Copied ✓")))
                later(1500, lambda: copy.winfo_exists() and copy_text.set(
                    word(("Adresse kopieren", "Copy address"))))

            copy.configure(command=copy_address)
            copy.pack()
            register_row(option, row)
            return row

        def screen_row(parent, option, **place):
            row, _names, slot = row_tile(parent, option, **place)
            rect = self.native.display_bounds(guide.window) if self.native else layout._screen()
            for index, text in enumerate((f"{rect[2]-rect[0]} × {rect[3]-rect[1]}", f"{layout.dpi} DPI")):
                chip(slot, lambda text=text: text).pack(side="left", padx=(px(6) if index else 0, 0))
            register_row(option, row)
            return row

        def level_row(parent, option, **place):
            row = switch_row(parent, option, **place)
            if place.get("result"):
                return row
            control = row.slot.winfo_children()[0]
            inline_button(row.slot, ("Level einstellen", "Set level"), toggle_manual_panel).pack(
                side="left", padx=(0, px(14)), before=control)
            control.pack(side="left")
            manual_panel = manual["panel"] = tk.Frame(row, bd=0)
            line = tk.Frame(manual_panel, bd=0)
            line.pack(anchor="w")
            entry = manual["entry"] = ttk.Entry(line, textvariable=manual["level"], width=6, justify="center")
            scope[-1].entries.append((entry, ground_now[-1]))
            entry.pack(side="left", padx=(0, px(8)))
            inline_button(line, ("Level übernehmen", "Apply level"), apply_manual_level).pack(side="left",
                                                                                             padx=(0, px(8)))
            inline_button(line, ("Automatisch", "Automatic"), clear_manual_level).pack(side="left")
            for name in ("current", "feedback"):
                text = tk.Label(manual_panel, textvariable=manual[name], anchor="w", bd=0, padx=0, pady=0)
                text.role = "muted"
                text.pack(anchor="w", pady=(px(3), 0))
            muted_label(manual_panel, ("Das nächste erkannte Level-up übernimmt automatisch.",
                                       "The next detected level-up takes over."), wrap=px(420)).pack(anchor="w")
            entry.bind("<Return>", apply_manual_level)
            return row

        manual = {"panel": None, "entry": None, "level": tk.StringVar(dialog), "feedback": tk.StringVar(dialog),
                  "current": tk.StringVar(dialog)}

        def refresh_manual_level():
            check = self.state.get("levelCheck", {})
            value = check.get("characterLevel")
            if value is None:
                text = word(("Level noch unbekannt", "No level detected yet"))
            else:
                source = (word(("manuell", "manual")) if check.get("manualLevel")
                          else word(("automatisch", "automatic")))
                text = f"{word(('Aktuelles Level', 'Current level'))} {value} ({source})"
            if manual["current"].get() != text:
                manual["current"].set(text)

        dialog.refresh_manual_level = refresh_manual_level

        def apply_manual_level(event=None):
            raw = manual["level"].get().strip()
            if not (1 <= len(raw) <= 3 and raw.isdecimal() and 1 <= int(raw) <= 100):
                manual["feedback"].set(word(("Gib ein Level von 1 bis 100 ein.", "Enter a level from 1 to 100.")))
                return
            manual["feedback"].set("")
            self.set_manual_level(int(raw))

        def clear_manual_level():
            manual["level"].set("")
            manual["feedback"].set("")
            self.set_manual_level(None)

        def toggle_manual_panel():
            panel = manual["panel"]
            if panel is None:
                return
            if panel.winfo_manager():
                panel.grid_remove()
            else:
                current_level = self.state.get("levelCheck", {}).get("characterLevel")
                manual["level"].set("" if current_level is None else str(current_level))
                manual["feedback"].set("")
                panel.grid(row=2, column=0, columnspan=2, sticky="w", pady=(px(8), 0))
                manual["entry"].focus_set()
                manual["entry"].selection_range(0, "end")

        clip_status = tk.StringVar(dialog)
        clip_parts = {"rows": None}

        def update_clip_rows():
            rows = clip_parts["rows"]
            if rows is None or not rows.winfo_exists():
                return
            for child in rows.winfo_children():
                child.destroy()
            store = self.boss_clips
            scope.append(pages_scope)
            try:
                for act in sorted({item["act"] for item in store.catalogue.values()}):
                    pending = store.missing(act)
                    total = sum(item["act"] == act for item in store.catalogue.values())
                    size = sum(item["bytes"] for item in pending)
                    megabytes = f"{size / 1_000_000:.1f}".replace(".", word((",", ".")))
                    label = word((act.replace("Act ", "Akt "), act))
                    if pending:
                        label = word((f"{label} herunterladen", f"Download {label}"))
                        label += f" · {len(pending)}/{total} · {megabytes} MB"
                        plan_button(rows, "card", "row", padding=(px(11), px(4)), text=label,
                                    command=lambda store=store, pending=pending: download_clips(store, pending))
                    else:
                        label += " · " + word(("offline bereit", "available offline"))
                        button = plan_button(rows, "card", "row", padding=(px(11), px(4)), text=label)
                        button.configure(state="disabled")
            finally:
                scope.pop()
            if rows.winfo_children():
                rows.grid()
                rows.reflow()
            else:
                rows.grid_remove()
            if plan["looks"] is not None:
                dress_scope_buttons(pages_scope)

        def finish_clips(ok, count):
            if not dialog.winfo_exists():
                return
            if ok:
                status = (word(("Clip-Liste geladen.", "Clip list loaded.")) if count is None else
                          word((f"{count} Clips jetzt offline verfügbar.", f"{count} clips now available offline.")))
                if count is None and not self.boss_clips.catalogue:
                    status = word(("Für diese Website sind keine Clips zugeordnet.",
                                   "No clips are assigned on this site yet."))
            elif count == "HTTP 401":
                status = word(("Diese Website verlangt eine Anmeldung. Lokale Clips sind verfügbar.",
                               "This website requires sign-in. Local clips are available."))
            else:
                status = word(("Abruf fehlgeschlagen. Gespeicherte Clips bleiben verfügbar.",
                               "Could not load clips. Saved clips are still available."))
            clip_status.set(status)
            update_clip_rows()

        def refresh_clip_list():
            if self.run_clip_job(self.boss_clips.refresh, finish_clips):
                clip_status.set(word(("Clip-Liste wird geladen …", "Loading clip list …")))

        def select_clip_source(staging):
            if self.clip_job:
                return
            save(boss_clips_staging=staging)
            self.boss_clips = BossClipStore(self.directory, staging)
            self.current.refresh_guide()
            update_clip_rows()
            refresh_clip_list()

        def download_clips(store, items):
            if self.run_clip_job(lambda: store.download(items), finish_clips):
                clip_status.set(word(("Clips werden heruntergeladen …", "Downloading clips …")))

        def clips_row(parent, option, **place):
            row, names, slot = row_tile(parent, option, **place)
            inline_button(slot, ("Clip-Liste laden", "Load clip list"), refresh_clip_list).pack()
            if place.get("result"):
                register_row(option, row)
                return row
            status = tk.Label(names, textvariable=clip_status, justify="left", anchor="w", wraplength=px(420), bd=0,
                              padx=0, pady=0)
            status.role = "muted"

            def show_status(*_):
                if clip_status.get():
                    status.pack(anchor="w", pady=(px(2), 0))
                else:
                    status.pack_forget()

            watch(status, clip_status, show_status)
            show_status()
            rows = clip_parts["rows"] = FlowRow(row, bg=self.theme.control, gap=px(7))
            rows.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(px(8), 0))
            scope[-1].flows.append(rows)
            register_row(option, row)
            return row

        # Builds (Fabi, 22.12.2026: "ein neuer Reiter für Build Einstellungen … einigen Erklärungen und vllt. auch ein
        # Import direkt aus den Optionen"): the open build with the ways in and out, the import, what a guide is.
        def build_title(build):
            return " · ".join(filter(None, (build.get("name"), build_creator(build))))

        def build_stamp():
            build = guide.companion.current_build()
            return (build["id"], build_title(build), build_entry_class(build)) if build else ()

        open_build = {"stamp": build_stamp()}
        pasted = {"text": tk.StringVar(dialog), "entry": None, "note": None, "busy": False}

        def show_build():
            if not (self.hud_tab_on("build") or guide.build_shows_its_tab):
                change("tab:build", True)
            dialog.withdraw()
            self._open_hotkey_tab("build")
            self.current.window.lift()

        def chip(parent, value):
            label = tk.Label(parent, textvariable=caption(value), compound="center", bd=0, padx=0, pady=0)
            label.role = "chip"
            scope[-1].refresh.append(lambda: label.winfo_exists() and paint_chip(label))
            return label

        def paint_chip(label):
            colors = plan["palette"]
            if colors is None:
                return
            font = (plan["family"], -fpx(12))
            measure = tkfont.Font(root=label, font=font)
            ground = label.master.cget("bg")
            image = pill_image(label, measure.measure(label.cget("text")) + px(20), measure.metrics("linespace")
                               + px(6), field_on(ground))
            label.configure(image=image, bg=ground, fg=colors.muted, font=font)

        def sync_build():
            """The build opened, changed or closed in the HUD meanwhile (StandaloneOverlay.sync_state asks often)."""
            stamp = build_stamp()
            if stamp == open_build["stamp"]:
                return
            open_build["stamp"] = stamp
            note = pasted["note"]
            if note is not None and note[0] == "done" and self.build_id != note[3]:
                say(None)
            sync("build_open")
            draw_tiles()

        def class_picture(build, size, ground):
            """The class of a build as a round picture on `ground`, or the sign of the builds."""
            theme = self.theme._replace(control=ground)
            return (build and build_class_disc(dialog, build_entry_class(build), size, theme)
                    or disc_icon(dialog, size, glyph="build", color=mix_color(self.theme.text, ground, .3),
                                 ground=self.theme.field_color))

        dialog.sync_build = sync_build

        def build_open_name():
            build = guide.companion.current_build()
            return build_title(build) if build else word(("Noch kein Build offen", "No build open yet"))

        def build_open_row(parent, option, **place):
            row, names, slot = row_tile(parent, option, **{**place, "note": build_open_name})
            if place.get("result"):
                hint = muted_label(names, build_open_name)
                hint.pack(anchor="w", pady=(px(2), 0))
                on_sync(option.id, lambda: retext(hint))
            else:
                names.winfo_children()[1].role = "strong"
            picture = tk.Label(row, bd=0, padx=0, pady=0)
            picture.role = "picture"
            picture.grid(row=0, column=0, sticky="w")
            names.grid(padx=(px(48 + 16), 0))
            choose = lambda: open_reference("builds", subcategory="all")
            ways = {}
            for opened, actions in ((True, ((SHOW_BUILD, show_build), (("Wechseln", "Change"), choose),
                                            (("Schließen", "Close"), self.close_build_guide))),
                                    (False, ((("Build auswählen", "Choose build"), choose),))):
                buttons = ways[opened] = tk.Frame(slot, bd=0)
                for index, (value, command) in enumerate(actions):
                    button = plan_button(buttons, "card" if index else "main", ground_now[-1], bold=not index,
                                         padding=(px(14), px(5)), command=command, textvariable=caption(value))
                    button.pack(side="left", padx=(px(7) if index else 0, 0))
                    if command == self.close_build_guide:
                        button.icon_name = "close"
                        button.configure(compound="left")

            def paint():
                if plan["looks"] is None:
                    return  # painted with the page
                ground = plan["grounds"][row.ground]  # a new row still has Windows' own colour, a name without numbers
                picture.photo = class_picture(guide.companion.current_build(), px(48), ground)
                picture.configure(image=picture.photo, bg=ground)

            def follow():
                if not row.winfo_exists():
                    return
                paint()
                opened = guide.companion.current_build() is not None
                for key, buttons in ways.items():
                    if key == opened:
                        buttons.pack()
                    else:
                        buttons.pack_forget()

            picture.paint = paint
            on_sync(option.id, follow)
            scope[-1].refresh.append(follow)  # another language
            follow()
            register_row(option, row)
            return row

        def say(kind, text=None, detail=None, build=None):
            """The line under the import's field: "busy", "hint", "error" or "done"; None clears it."""
            pasted["note"] = kind and (kind, text, detail, build)
            sync("build_import")

        def paste_build(_event=None):
            """The field's text or, with an empty field, the copied one."""
            if pasted["busy"]:
                return "break"
            value = pasted["text"].get().strip()
            if value:
                read_build("code", value)
                return "break"
            copied = self.copied_text(dialog)
            value = self.copied_build(dialog) or (copied if PAGE_LINK.fullmatch(copied) else "")
            if value:
                if len(value) <= CLIPBOARD_SHOWN:
                    pasted["text"].set(value)
                read_build("code", value)
                return "break"
            # Any other copied text stays unseen: it may be private, and the options may be on a stream.
            say("hint", ("Was du kopiert hast, ist kein Build-Link und kein Build-Code.",
                         "What you copied is neither a build link nor a build code.") if copied else
                import_problem("code", ""))
            if (entry := pasted["entry"]) is not None and entry.winfo_viewable():
                entry.focus_set()
            return "break"

        def paste_file():
            if pasted["busy"]:
                return
            path = self.choose_build_file(dialog, word(BY_ID["build_import"].label))
            if path and dialog.winfo_exists():
                read_build("file", path)

        def read_build(kind, value):
            pasted["busy"] = True
            say("busy", ("Build wird gelesen …", "Reading the build …"))
            link_key = short_link_key(value) if kind == "code" else None
            if self.unknown_guide(kind, value):
                self.fetch_new_guides(lambda: finish_build(kind, value) if dialog.winfo_exists() else None)
                return
            if not link_key:
                later(30, lambda: finish_build(kind, value))  # the line shows before a large file is read
                return
            # The website may take seconds: the HUD goes on meanwhile.
            fetched = []
            threading.Thread(target=lambda: fetched.append(fetch_short_link(link_key)), daemon=True,
                             name="build-short-link").start()

            def wait():
                if fetched:
                    finish_build(kind, value, fetched[0])
                else:
                    later(60, wait)

            later(60, wait)

        def finish_build(kind, value, page=None):
            try:
                key, error = self.take_build(kind, value, parent=dialog, page=page)
            finally:
                pasted["busy"] = False
            if not dialog.winfo_exists():
                return
            if key is None:
                say("error", import_problem(kind, value, error), str(error) if error else None)
                return
            if not self.select_build(key):
                say("error", ("Der Build ist gespeichert, ließ sich aber nicht öffnen.",
                              "The build is saved but could not be opened."))
                return
            change("tab:build", True)
            pasted["text"].set("")
            say("done", ("✓  Geöffnet, aber nicht jeder Build der Datei war lesbar",
                         "✓  Opened, but not every build of the file could be read") if error else
                ("✓  Eingefügt und geöffnet", "✓  Added and opened"), str(error) if error else None, key)

        def import_reason():
            """The reader's own message for the i; it is German, so English shows it only where it has a translation."""
            detail = (pasted["note"] or (None, None, None))[2] or ""
            said = ui_text(detail, "en")
            return detail if not english() else said if said != detail else ""

        def build_import_row(parent, option, **place):
            row, names, slot = row_tile(parent, option, **{**place, "note": None})
            line = tk.Frame(names, bd=0)
            line.pack(fill="x", pady=(px(6), 0))
            line.columnconfigure(0, weight=1)
            entry = ttk.Entry(line, textvariable=pasted["text"], width=18)
            entry.grid(row=0, column=0, sticky="ew")
            scope[-1].entries.append((entry, ground_now[-1]))
            if not place.get("result"):
                pasted["entry"] = entry
            prompt_on(entry, pasted["text"], ("Link oder Code", "Link or code"))

            def edited(*_):
                if pasted["note"] is not None and pasted["note"][0] in ("error", "hint") and pasted["text"].get():
                    say(None)

            watch(entry, pasted["text"], edited)
            entry.bind("<Return>", paste_build)
            slot.grid_forget()  # the buttons stand beside the field, on the whole width
            row.unbind("<Configure>")
            for index, (value, command) in enumerate(((("Importieren", "Import"), paste_build),
                                                      (("Datei wählen …", "Choose file …"), paste_file)), 1):
                inline_button(line, value, command).grid(row=0, column=index, padx=(px(7), 0))
            said = tk.Frame(names, bd=0)
            text = tk.StringVar(row)
            message = tk.Label(said, textvariable=text, anchor="w", justify="left", bd=0, padx=0, pady=0)
            message.role = "message"
            message.pack(side="left")
            reason = info_icon(said, import_reason)

            def fit(_event=None):
                room = names.winfo_width() - px(32)
                if room > px(60):
                    wrap_at(message, room)

            def paint():
                note, colors = pasted["note"], plan["palette"]
                kind = note[0] if note else ""
                if colors is not None:
                    message.configure(bg=said.cget("bg"), font=(plan["family"], -fpx(13)),
                                      fg={"error": DOUBLED_KEY, "done": colors.text}.get(kind, colors.muted))

            def follow():
                if not row.winfo_exists():
                    return
                note = pasted["note"]
                if note is None:
                    said.pack_forget()
                    return
                text.set(word(note[1]))
                if import_reason():
                    reason.pack(side="left", padx=(px(7), 0))
                else:
                    reason.pack_forget()
                said.pack(anchor="w", pady=(px(6), 0))
                paint()
                paint_info(reason)
                fit()

            message.paint = paint
            names.bind("<Configure>", fit, add="+")
            on_sync(option.id, follow)
            scope[-1].refresh.append(follow)
            follow()
            register_row(option, row)
            return row

        def build_help_row(parent, option, **place):
            if place.get("result"):
                row, _names, slot = row_tile(parent, option, **place)
                inline_button(slot, ("Ansehen", "Open"), lambda: jump(option.id)).pack()
                register_row(option, row)
                return row
            line = tk.Frame(parent, bd=0)
            line.rowconfigure(0, weight=1)
            for column, (icon_name, heading, text, more) in enumerate(BUILD_HELP):
                tile = tk.Frame(line, bd=0, padx=px(20), pady=px(8))
                tile.role, tile.ground = "row", ground_now[-1]
                tile.columnconfigure(1, weight=1)
                tile.rowconfigure(0, weight=1)
                line.columnconfigure(column, weight=1, uniform="help")
                sign = tk.Label(tile, bd=0, padx=0, pady=0)
                sign.role, sign.icon_name = "helpicon", icon_name
                sign.grid(row=0, column=0, padx=(0, px(16)))
                words = tk.Frame(tile, bd=0)
                words.grid(row=0, column=1, sticky="ew")
                muted_label(words, heading, role="rowname", width=1).pack(fill="x")
                muted_label(words, text, width=1).pack(fill="x", pady=(px(2), 0))
                info_icon(tile, more).grid(row=0, column=2, padx=(px(10), 0))
                tile.grid(row=0, column=column, sticky="nsew", padx=margins(column, len(BUILD_HELP), gap))
            register_row(option, line)
            return line

        row_kinds = {"switch": switch_row, "segments": segment_row, "choice": choice_row, "slider": slider_row,
                     "key": key_row, "layout": layout_row, "button": button_row, "runs": runs_row, "buttons": button_row,
                     "goto": button_row, "price_view": price_view_row, "mode": mode_row,
                     "status": status_row, "obs": obs_row, "screen": screen_row, "level": level_row,
                     "clips": clips_row, "build_open": build_open_row, "build_import": build_import_row,
                     "build_help": build_help_row}

        # The pages: rows that share the height of a panel ------------------------------------------------------------
        def row_note(option):
            """What stands under an option's name while its page has the room: what is special about it right now, else
            the first sentence of its tip."""
            if option.id in row_notes:
                return row_notes[option.id]
            if option.id in choice_hints:
                return choice_hints[option.id]
            tip = tip_of(option)
            if tip is None or callable(tip):
                return tip
            if (choices := CHOICE_SENTENCES.get(option.id)) is not None:
                return lambda: word(tuple(sentences(text)[choices.index(model[option.id].var.get())] for text in tip))
            return tuple(sentences(text)[0] for text in tip)

        def key_note(action):
            """What one of the two Runbook keys does as they are set, in one sentence."""
            first = action == ITEM_CHECK_ACTION
            if key_does_all():
                return word(key_text(RUNBOOK_KEY_HELP if first else SECOND_KEY_HELP))
            return word(key_text(ITEM_KEY_HELP if first else BOOK_KEY_HELP))

        row_notes = {
            **{f"key:{action}": lambda action=action: key_note(action) for action in RUNBOOK_KEY_ACTIONS},
            "price_only": lambda: no_hud_note(),
            "tab:build": lambda: word(("Gerade sichtbar, weil dein Build offen ist",
                                       "Visible right now because your build is open")
                                      if guide.build_shows_its_tab and not self.hud_tab_on("build") else
                                      BY_ID["tab:build"].tip),
        }

        second_shown = {}  # page key: whether its row of the second Runbook key was laid out

        def sync_runbook_note():
            """The two Runbook keys: their names and notes follow the fields and the switch, and the second one stands
            only where there is one."""
            sync("runbook_note")
            for key, shown in list(second_shown.items()):
                if shown != second_key_there():
                    lay_out(key)

        dialog.sync_runbook_note = sync_runbook_note

        def no_hud_note():
            """What hiding the HUD changes and how it comes back, with the key as the player set it."""
            key = key_vars[1].get().strip()
            back = (word(("Mit {} holst du es dazu und blendest es wieder aus.",
                          "{} brings it in and hides it again.")).format(key) if key else
                    word(("Lege unten eine Taste fest, um es dazuzuholen.", "Set a key below to bring it in.")))
            return word(("Das HUD bleibt auch nach dem Start versteckt. Preis-Check und Tasten gehen weiter.",
                         "The HUD stays hidden after the start too. Price check and keys keep working.")
                        ) + "\n" + back + " " + word(("Ohne Taste geht es über das Runbook-Symbol neben der Uhr.",
                                                      "Without a key, use the Runbook icon beside the clock."))

        def hotkey_help():
            example = word(("Feld anklicken und Taste oder Kombination drücken. Rücktaste = aus.",
                            "Click a field and press the key or combination. Backspace = off."))
            if getattr(self.native, "controller_hotkeys", False):
                example += "\n" + word(("Controller: Knöpfe gemeinsam im Feld drücken, z. B. LB+A (PlayStation: "
                                        "L1+Kreuz). Das Spiel sieht sie trotzdem.",
                                        "Controller: press buttons together in the field, e.g. LB+A (PlayStation: "
                                        "L1+Cross). The game still sees them."))
            if IS_LINUX and not self._allows_hotkey(HIDEOUT_ACTION):
                example += "\n" + word(("Das Kürzel für /hideout benötigt die X11-Erweiterung XTEST.",
                                        "The /hideout shortcut requires XTEST."))
            return example

        built_pages = set()
        page_rows_of = {}  # page key: [(option, tile)] in their order

        def lay_out(key):
            """Places a page's rows, in one column or two, so that they fill the panel. Each keeps its place, also
            while another option takes its effect."""
            visible, panel = page_rows_of[key], settings_pages[key]
            second = next((tile for option, tile in visible if option.id == f"key:{RUNESHAPE_ACTION}"), None)
            if second is not None:
                second_shown[key] = second_key_there()
                if not second_shown[key]:
                    second.grid_remove()
                    visible = [each for each in visible if each[1] is not second]
                for at in range(panel.grid_size()[1]):
                    panel.rowconfigure(at, weight=0)
            double = panel.plain or len(visible) > SINGLE_COLUMN
            place, row, column = {}, 0, 0
            for index, (option, tile) in enumerate(visible):
                wide = not double or option.id in WIDE_ROWS or (column == 0 and index == len(visible) - 1)
                if wide and column:
                    # The neighbour to the left takes the whole line.
                    before = visible[index - 1][1]
                    place[before] = (row, 0, 2)
                    row, column = row + 1, 0
                place[tile] = (row, column, 2 if wide or not double else 1)
                if wide or column:
                    row, column = row + 1, 0
                else:
                    column = 1
            for option, tile in visible:
                at, col, span = place[tile]
                tile.grid(row=at, column=col, columnspan=span, sticky="nsew", pady=(gap if at else 0, 0),
                          padx=margins(col, 2, gap) if double and span == 1 else 0)
            weights = {}
            for option, tile in visible:
                at = place[tile][0]
                weights[at] = max(weights.get(at, 0), ROW_WEIGHTS.get(option.id, 1))
            for at, weight in weights.items():
                panel.rowconfigure(at, weight=weight)
            for col in (0, 1):
                panel.columnconfigure(col, weight=int(col == 0 or double), uniform="rows" if double else "")

        def build_page(key):
            """A page's rows, built when it first shows or one of them is asked for: the options open with the start
            page instead of all of them (2.2; opening built eleven pages, some 1,100 widgets)."""
            if key in built_pages or key not in settings_pages:
                return
            built_pages.add(key)
            frame = settings_pages[key]
            start = {part: len(getattr(pages_scope, part)) for part in SCOPE_LISTS}
            clips = clip_parts["rows"]
            options = [(option, None) for option in page_options[key]]
            if key == "ohne_hud":
                options += [(BY_ID[f"key:{action}"], key_text(text)) for action, text in NO_HUD_KEYS.items()]
            elif key == "tasten":
                # The Runbook key and the reading key say what they do: a short name cannot name it all.
                options += [(BY_ID[f"key:{action}"], None if action in (ITEM_CHECK_ACTION, RUNESHAPE_ACTION) else ())
                            for action in FEATURE_KEYS]
            elif key == "reiter":
                options.insert(1, (BY_ID["tab:build"], ()))
            # The second Runbook key and its switch stand in the card of the first (runbook_key_card).
            options = [(option, note) for option, note in options if option.id in available
                       and not (option.page == key and option.id in CARD_ROWS)]
            talks = frame.plain or len(options) <= TALKING_ROWS
            scope.append(pages_scope)
            ground_now.append("card" if frame.plain else "row")
            try:
                rows = page_rows_of[key] = []
                for option, note in options:
                    second = option.page != key  # a second field or switch of an option that lives on another page
                    if note is None or note and option.action in RUNBOOK_KEY_ACTIONS:
                        note = row_note(option) if talks or option.id in row_notes else None
                    rows.append((option, build_row(frame, option, note=note or None, second=second)))
                if key == "groesse":
                    scene = SizeScene(frame, hud_place, lambda: word(("So sitzt es im Spiel",
                                                                      "This is how it sits in game")))
                    pages_scope.scenes.append(scene)
                    rows.append((SCENE, scene))
                if key in ("tasten", "hud_tasten"):
                    rows.append((KEY_HELP, muted_label(frame, hotkey_help)))
                elif key == "suchleisten":
                    counts_for = muted_label(frame, search_layout_text)
                    on_sync("search_layout", lambda: retext(counts_for))
                    rows.append((KEY_HELP, counts_for))
            finally:
                ground_now.pop()
                scope.pop()
            part = SimpleNamespace(**{name: getattr(pages_scope, name)[start[name]:] for name in SCOPE_LISTS})
            lay_out(key)
            if plan["looks"] is None:
                return  # built for the opening, which dresses and syncs all at once
            # A page built later gets what the opening gives the first one: the theme, then the states of its rows.
            paint_panel(frame)
            paint_scope(part, frame)
            paint_extras(frame)
            for flow in part.flows:
                if flow.winfo_exists():
                    flow.reflow()
            if clip_parts["rows"] is not clips:
                update_clip_rows()
            refresh_manual_level()
            sync_hud_layout()
            sync_runbook_note()
            show_key_state()
            refresh_states()

        def search_layout_text():
            """Each layout keeps its own search bars."""
            return word(("Gilt für das vertikale HUD.", "Counts for the vertical HUD.") if self.vertical_hud_active else
                        ("Gilt für das klassische HUD und den Zweitmonitor.",
                         "Counts for the classic HUD and the second monitor."))

        def hud_place():
            """Where the HUD stands on its screen, for the picture under the sliders."""
            rect = self.native.display_bounds(guide.window) if self.native else layout._screen()
            ranges = dimension_ranges()
            return (rect[2] - rect[0], layout.x - rect[0], layout.y - rect[1], in_hand.get("width", ranges["width"][2]),
                    min(in_hand.get("height", ranges["height"][2]), rect[3] - rect[1]), in_hand.get("zoom", layout.scale),
                    0 if blocked("transparency", self) else
                    in_hand.get("transparency", self.prefs.get("transparency", 0)))

        # The start page ----------------------------------------------------------------------------------------------
        def chosen(ident):
            return value_text(ident, model[ident].get())

        def tile_value(tile):
            """What is set there now, in a few words under the tile's name."""
            if tile == "price":
                view = word(("SSF-Modus", "SSF mode")) if poe2_ssf.ssf_mode(self.prefs) else chosen("price_view")
                return " · ".join(filter(None, (view, key_vars[ITEM_CHECK_ACTION].get()
                                                or key_vars[RUNESHAPE_ACTION].get())))
            if tile == "campaign":
                return chosen("mode")
            if tile == "endgame":
                return word(("Startseite: ", "Start page: ")) + chosen("hideout_start")
            if tile == "build":
                build = guide.companion.current_build()
                return build_title(build) if build else word(("Noch kein Build offen", "No build open yet"))
            if tile == "look":
                return f"{chosen('layout')} · {layout.scale} %"
            if tile == "no_hud":
                return word(("HUD ist versteckt", "HUD is hidden") if self.price_check_only else
                            ("HUD ist sichtbar", "HUD is visible"))
            if tile == "keys":
                count = sum(bool(variable.get().strip()) for variable in key_vars.values())
                return word((f"{count} belegt", f"{count} set"))
            return word(("OBS, Website, Tutorial", "OBS, website, tutorial"))

        home = tk.Frame(sheet, bd=0)
        home.columnconfigure(0, weight=1)
        home.rowconfigure(0, weight=1)
        tile_grid = tk.Frame(home, bd=0)
        tile_grid.grid(row=0, column=0, sticky="nsew")
        tiles = {}
        for tile_key, (tile_name, tile_icon) in TILES.items():
            first = next((key for key in shown_pages if PAGES[key].tile == tile_key), None)
            if first is not None:
                tiles[tile_key] = Tile(tile_grid, tile_icon, lambda tile_name=tile_name: word(tile_name),
                                       lambda tile_key=tile_key: tile_value(tile_key),
                                       lambda first=first: show_page(first), tile_key)
        tile_columns = {"count": None}

        def tile_least():
            return max(px(78), fpx(84))

        def place_tiles():
            # Beside its picture a tile needs room for its longest word, with large writing more of it. By the window's
            # width: the grid's own is still a page's on the way back, and the picture above would jump.
            room = window_size()[0] - 2 * px(20)
            columns = 4 if room >= max(px(860), fpx(800)) else 2
            if columns == tile_columns["count"]:
                return
            tile_columns["count"] = columns
            for index in range(8):
                used = index < columns
                tile_grid.columnconfigure(index, weight=int(used), uniform="tiles" if used else "")
                tile_grid.rowconfigure(index, weight=0, minsize=0, uniform="")
            for index, tile in enumerate(tiles.values()):
                row, column = divmod(index, columns)
                tile_grid.rowconfigure(row, weight=1, minsize=tile_least(), uniform="tiles")
                tile.grid(row=row, column=column, sticky="nsew", padx=margins(column, columns, px(14)),
                          pady=margins(row, -(-len(tiles) // columns), px(14)))


        place_tiles()

        def draw_tiles():
            for tile in tiles.values():
                tile.draw()

        # Language and how much the Runbook shows, changed most often of all, right on the start page.
        first_line = tk.Frame(home, bd=0, padx=px(20), pady=px(10))
        first_line.role = "panel"
        first_line.grid(row=1, column=0, sticky="ew", pady=(px(14), 0))
        first_line.columnconfigure(2, weight=1)
        names_there = {}
        for column, ident in ((0, "language"), (3, "experience")):
            name = names_there[ident] = tk.Label(first_line, textvariable=caption(BY_ID[ident].label), anchor="w", bd=0, padx=0)
            name.role = "rowname"
            name.grid(row=0, column=column, sticky="w", padx=(0, px(14)))
        ground_now.append("card")
        segments(first_line, "language").grid(row=0, column=1, sticky="w")
        level_box = dropdown(first_line, "experience", 34)
        level_box.grid(row=0, column=4, sticky="e")
        ground_now.pop()

        def fit_first_line():
            """Side by side where there is room, else (a small window, large writing) the second one below, its box no
            wider than the window."""
            room = first_line.winfo_width() - 2 * px(20)
            if room <= 1:
                return
            name, gap = names_there["experience"], px(14)
            # Wide enough for its longest answer: at large writing the last letter was cut (26.12.2026).
            measure = tkfont.Font(root=level_box, font=level_box.cget("font")).measure
            most = max(34, 1 - -max(map(measure, level_box["values"])) // measure("0"))

            def fits(chars, *beside):
                """Whether the box stands beside these with at least `chars`, made as narrow as that takes."""
                left = room - sum(child.winfo_reqwidth() + gap for child in beside)
                for width_ in range(most, chars - 1, -1):
                    level_box.configure(width=width_)
                    if level_box.winfo_reqwidth() <= left:
                        return True
                return False

            others = [child for child in first_line.grid_slaves() if child is not level_box]
            one = fits(most, *others)
            two = one or fits(24, name)
            if not two:
                fits(12)
            name.grid(row=0 if one else 1, column=3 if one else 0, columnspan=1, pady=0 if one else (px(8), 0))
            level_box.grid(row=0 if one else 1 if two else 2, column=4 if one else 1 if two else 0,
                           columnspan=1 if one else 4, sticky="e" if one else "w", pady=0 if one else (px(8), 0))

        bind_own(first_line, "<Configure>", lambda: later(0, fit_first_line))

        # What one asks for at the left, the way out alone at the right end (Fabi, 26.12.2026: "eine kleine Lücke").
        footer = tk.Frame(home, bd=0)
        footer.grid(row=2, column=0, sticky="ew", pady=(px(14), 0))
        # Blue though nothing is chosen: Fabi's wish (18.12.2026). "Problem melden" sends a description and cleaned
        # logs to his inbox (20.12.2026), in the soft red of "Runbook beenden".
        footer_buttons = [
            (("Feedback geben ↗", "Send feedback ↗"), self.open_feedback, "selected"),
            (("Problem melden", "Report a problem"), lambda: open_problem_report(self, dialog), "quit"),
            (("Einstellungen zurücksetzen", "Reset settings"), self.reset_options, "plain"),
            (("Unterstützen ↗", "Support us ↗"), self.open_support, "plain"),
            (("Runbook beenden", "Quit Runbook"), self.close, "quit")]
        footer_flow = FlowRow(footer, bg=self.theme.panel, gap=px(8))
        for value, command, tone in footer_buttons:
            last = command == self.close
            button = plan_button(footer if last else footer_flow, tone, "shell", bold=tone == "selected",
                                 command=command, padding=(px(14), px(5)), textvariable=caption(value))
            if command == self.open_support:
                support = button  # with the cup of the website's Ko-fi button (Fabi, 30.12.2026)
                support.configure(compound="left")
                support.bind("<Enter>", lambda _event: show_explanation(support, word(SUPPORT_HINT)), add="+")
                support.bind("<Leave>", lambda _event: nav_hint.place_forget(), add="+")
            if last:
                button.pack(side="right", anchor="ne", padx=(px(24), 0))
                beside_scroll.append(button)
        footer_flow.pack(side="left", fill="x", expand=True, anchor="n")
        pages_scope.flows.append(footer_flow)

        def build_all_pages():
            for key in shown_pages:
                build_page(key)

        def key_page(action):
            option = BY_ID.get(f"key:{action}")
            return option.page if option is not None and option.id in available else None

        def hidden_key_field(action):
            # A key this computer cannot use (/hideout without XTEST) keeps its saved value through a field that
            # never shows.
            if action in key_vars:
                canonical[action] = ttk.Entry(sheet, textvariable=key_vars[action])

        def build_all_key_fields():
            build_all_pages()
            for action in HUD_HOTKEYS:
                if action not in canonical:
                    hidden_key_field(action)

        # The field at each key's own place counts; the overview under "Tasten" and the search mirror it.
        dialog.hotkey_fields = PagedRows(canonical, key_page, build_page, build_all_key_fields, hidden_key_field)
        # The rows by option id and the search field: tests and the HUD reach a single option through them.
        dialog.option_rows = PagedRows(page_rows, lambda ident: BY_ID[ident].page if ident in available else None,
                                       build_page, build_all_pages)
        dialog.search_field = search_field

        # States, marks and what follows a change ---------------------------------------------------------------------
        def refresh_states():
            """Greys out what another option takes the effect of and says why (poe2_settings_rules). The values stay."""
            for each in scopes():
                for option, widget, set_state in each.rows:
                    if set_state is None or not widget.winfo_exists():
                        continue
                    locked = blocked(option.id, self) is not None
                    if locked != getattr(widget, "locked", False):
                        widget.locked = locked
                        set_state(["disabled"] if locked else ["!disabled"])
                for chip in each.reasons:
                    if not chip.winfo_exists():
                        continue
                    rule, title = reason(chip.ident, self), chip.master
                    if rule is None and chip.rule is None:
                        continue
                    chip.rule, chip.leads = rule, rule is not None and rule.cause in available
                    chip.configure(takefocus=rule is not None)
                    if rule is None and (chip.hover or chip.focused):
                        nav_hint.place_forget()
                    for label in filter(None, (title.name_label, title.hint)):
                        lock_label(label, rule is not None and rule.locks)
                    paint_reason(chip)
                    row = title.master.master
                    if hasattr(row, "fit_width") and row.winfo_width() > 1 and row.slot.winfo_manager():
                        row.fit_width(row.winfo_width())
                    if title.master.winfo_width() > 1:
                        place_reason(title, title.master.winfo_width())
            draw_scenes()

        rules_job = {"waits": False}

        def refresh_rules():
            """An option changed elsewhere, in the HUD or by its key: once Tk is idle, however many were saved."""
            def run():
                rules_job["waits"] = False
                for ident, binding in model.items():
                    # A key's field may hold what is still being typed.
                    if not ident.startswith("key:") and binding.var.get() != (value := binding.get()):
                        binding.var.set(value)
                        sync(ident)
                if len(scope) > 1:
                    return  # amid the rows of a search, not painted yet: it does both itself at its end
                refresh_states()
                refresh_marks()

            try:
                if not rules_job["waits"] and dialog.winfo_exists():
                    rules_job["waits"] = True
                    later(0, run)
            except tk.TclError:
                pass  # the Runbook is closing

        dialog.refresh_rules = refresh_rules

        def refresh_marks():
            if plan["palette"] is None:
                return
            light = signal_light()
            changes = {ident: changed(ident) for ident in model}
            for each in scopes():
                for ident, dots in each.dots.items():
                    for dot in dots:
                        if not dot.winfo_exists():
                            continue
                        if changes.get(ident):
                            dot.configure(image=disc(dialog, px(8), light, light), bg=dot.master.cget("bg"))
                            if not dot.winfo_manager():
                                dot.pack(side="left", padx=(px(7), 0))
                        elif dot.winfo_manager():
                            dot.pack_forget()

        def sync_checklist():
            model["checklist"].var.set(self.checklist_enabled)
            refresh_states()
            refresh_marks()

        dialog.sync_checklist = sync_checklist

        def sync_campaign_view():
            model["mode"].var.set(self.mode)
            sync("mode")
            refresh_states()
            refresh_marks()

        dialog.sync_campaign_view = sync_campaign_view

        def sync_hud_dimensions():
            if not self.second_monitor_mode:
                ranges = dimension_ranges()
                for each in scopes():
                    for ident, control, number in each.sliders:
                        if ident not in ranges or not control.winfo_exists():
                            continue
                        low, high, value = ranges[ident]
                        new_limits = (low, high) != (control.low, control.high)
                        control.low, control.high = low, high
                        control.set(value, notify=False)
                        if new_limits:
                            control.draw()
                        number.configure(text=f"{control.value} px")
                for ident in ranges:
                    model[ident].var.set(ranges[ident][2])
            vertical = self.hud_layout == "top_bar" and not self.second_monitor_mode
            label = word(("Höhe", "Height")) if vertical else word(("Maximale Höhe", "Maximum height"))
            for each in scopes():
                for variable, value in each.texts:
                    if value is BY_ID["height"].label and variable.get() != label:
                        variable.set(label)
            refresh_states()

        dialog.sync_hud_dimensions = sync_hud_dimensions

        def sync_zoom(window):
            if window is guide:
                model["zoom"].var.set(layout.scale)
                sync_hud_dimensions()
                refresh_marks()

        dialog.sync_zoom = sync_zoom

        def sync_hud_layout():
            for ident in ("layout", "bar_edge", "page_height"):
                model[ident].var.set(model[ident].get())
                sync(ident)
            for key, variable in dialog.search_bar_visibility.items():
                variable.set(self.search_bar_visible(key))
            sync("search_layout")
            sync_hud_dimensions()
            refresh_marks()

        dialog.sync_hud_layout = sync_hud_layout

        @in_one_step
        def set_language(language):
            self.set_language(language)
            update_labels()
            if searching["on"]:
                build_results(rebuild=True)

        # Search results ----------------------------------------------------------------------------------------------
        def clear_results():
            for child in search_view.winfo_children():
                child.destroy()
            results["scope"] = new_scope()
            results["answer"] = None

        def jump(ident, *, by_key=False):
            """To the option's place on its page, which lights up for a moment. `by_key`: the keyboard goes on there."""
            option = BY_ID[ident]
            dialog.focus_set()
            show_page(option.page)
            target = page_rows.get(ident)
            if ident == f"key:{RUNESHAPE_ACTION}" and key_does_all():
                target = page_rows.get(f"key:{ITEM_CHECK_ACTION}" if second_key_there() else OWN_BOOK_KEY)
            if target is not None:
                highlight["job"] = later(0, lambda: reveal(target, by_key))

        highlight = {"job": None, "lines": []}

        def reveal(target, by_key=False):
            highlight["job"] = None
            dialog.update_idletasks()
            if not target.winfo_exists() or not target.winfo_viewable():
                return
            if by_key and (control := target.tk_focusNext()) and str(control).startswith(f"{target}."):
                control.focus_set()
            pad = px(3)
            left_edge = target.winfo_rootx() - sheet.winfo_rootx() - pad
            top_edge = target.winfo_rooty() - sheet.winfo_rooty() - pad
            width_ = target.winfo_width() + 2 * pad
            height_ = target.winfo_height() + 2 * pad
            region = viewport.bbox("all")
            if region:
                y = top_edge - (viewport.winfo_height() - height_) / 2
                viewport.yview_moveto(max(0, y) / max(1, region[3]))
            if not highlight["lines"]:
                highlight["lines"] = [tk.Frame(sheet, bd=0, highlightthickness=0) for _ in range(4)]
            for line, (x, y, w, h) in zip(highlight["lines"], (
                    (left_edge, top_edge, width_, pad), (left_edge, top_edge + height_ - pad, width_, pad),
                    (left_edge, top_edge, pad, height_), (left_edge + width_ - pad, top_edge, pad, height_))):
                line.configure(bg=signal_light())
                line.place(x=x, y=y, width=w, height=h)
                line.lift()
            highlight["job"] = dialog.after(1800, clear_highlight)

        def clear_highlight():
            if highlight["job"] is not None:
                dialog.after_cancel(highlight["job"])
                highlight["job"] = None
            for line in highlight["lines"]:
                if line.winfo_exists():
                    line.place_forget()

        def build_results(rebuild=False):
            """The options that help, each a row with its working control. Without a hit the questions other players
            ask stand there to pick from."""
            search_job["id"] = None
            if not searching["on"] or not dialog.winfo_exists():
                return
            # What is greyed out too: its row says why. A second Runbook key and earlier runs only where there are any.
            shown_ids = available - ({f"key:{RUNESHAPE_ACTION}"} if not second_key_there() else set()) - (
                {"checklist_runs"} if not self.earlier_runs() else set())
            values = {f"key:{action}": variable.get() for action, variable in key_vars.items()}
            question, ids = search(search_field.query.get(), shown_ids, values)
            searching["question"] = question
            # A letter more that finds the same rows keeps them: typing builds only when the answer changes.
            answer = (question, tuple(ids), tuple(values.items()))
            if not rebuild and answer == results.get("answer") and search_view.winfo_children():
                viewport.yview_moveto(0)
                return
            lay_results(answer, ids, shown_ids)

        @in_one_step
        def lay_results(answer, ids, shown_ids):
            clear_results()
            results["answer"] = answer
            nav_hint.place_forget()
            target = results["scope"]
            scope.append(target)
            ground_now.append("card")
            try:
                for ident in ids:
                    row = build_row(search_view, BY_ID[ident], result=True)
                    # At least this high: the fonts come only with paint_scope, large type needs more (26.12.2026).
                    row.rowconfigure(0, minsize=px(RESULT_HEIGHT) - 2 * px(8))
                    row.pack(fill="x", pady=(0, gap))
                if not ids:
                    muted_label(search_view, ("Dazu habe ich nichts gefunden. Vielleicht hilft eine dieser Fragen:",
                                              "Nothing found for that. One of these questions may help:")
                                if len(search_field.query.get().strip()) > 1 else
                                ("Tippe weiter oder nimm eine dieser Fragen:", "Keep typing or pick a question:"),
                                role="strong").pack(fill="x", pady=(px(8), px(12)))
                    chips = FlowRow(search_view, bg=self.theme.panel, gap=px(8))
                    chips.pack(fill="x")
                    for item in QUESTIONS:
                        if any(ident in shown_ids for ident in item[1]):
                            plan_button(chips, "plain", "shell", padding=(px(13), px(5)), textvariable=caption(item[0]),
                                        command=lambda item=item: search_field.query.set(word(item[0])))
                    target.flows.append(chips)
            finally:
                ground_now.pop()
                scope.pop()
            paint_scope(target, search_view)
            show_key_state()
            refresh_marks()
            refresh_states()
            viewport.yview_moveto(0)

        # Theme -------------------------------------------------------------------------------------------------------
        def field_on(ground):
            """The grey of a field, a button or a key on `ground`: a step lighter than the tile it lies on."""
            return mix_color(ground, self.theme.text, .085)

        def paint_tree(widget, surface):
            """Colours and fonts of every widget below `widget` (a page, the start page, the search)."""
            theme, colors, family = self.theme, plan["palette"], plan["family"]
            for child in widget.winfo_children():
                role = getattr(child, "role", None)
                if isinstance(child, (CanvasButton, SizeScene)):
                    child.apply(plan["look"], surface)
                    continue
                if isinstance(child, BrassSlider):
                    child.apply_theme(theme._replace(panel=surface, field=field_on(surface)))
                    continue
                if isinstance(child, SettingsSwitch):
                    child.apply_theme(theme._replace(control=surface, field=field_on(surface)), family)
                    continue
                if role == "row":
                    fill = plan["grounds"][child.ground]
                    child.configure(bg=fill)
                    card_corners(child, fill, fill, surface, px(14), corner_images)
                    paint_tree(child, fill)
                    continue
                if role == "pill":
                    paint_pill(child)
                    continue
                if role == "panel":
                    paint_panel(child)
                    paint_tree(child, child.cget("bg"))
                    continue
                if isinstance(child, tk.Label):
                    if not getattr(child, "plan_corner", False):
                        paint_label(child, surface)
                elif isinstance(child, (tk.Frame, tk.Canvas)):
                    child.configure(bg=surface)
                paint_tree(child, surface)

        def paint_label(label, surface):
            colors, family, role = plan["palette"], plan["family"], getattr(label, "role", None)
            if role is None or role in ("tile", "pillground"):
                return
            label.configure(bg=surface)
            if role == "info":
                paint_info(label)
            elif role == "chip":
                paint_chip(label)
            elif role == "reason":
                paint_reason(label)
            elif role in ("picture", "message"):
                label.paint()
            elif role == "helpicon":
                label.configure(image=disc_icon(label, px(48), glyph=label.icon_name, color=colors.text,
                                                ground=colors.shell, fill_share=.62))
            elif role == "prompt":
                paint_prompt(label)
            elif role != "dot":
                font, color = {
                    "rowname": ((family, -min(fpx(15), getattr(label, "high", None) or fpx(15)), "bold"), colors.text),
                    "strong": ((family, -fpx(14), "bold"), colors.text),
                    "value": ((family, -fpx(14), "bold"), colors.text),
                    "warning": ((family, -fpx(12.5)), DOUBLED_KEY),
                    "code": (("Consolas" if IS_WINDOWS else "DejaVu Sans Mono", -fpx(12.5)), colors.muted),
                }.get(role, ((family, -fpx(12.5)), colors.muted))
                if getattr(label, "locked", False):
                    color = mix_color(colors.text, surface, .5)  # one grey for the whole row
                label.configure(fg=color, font=font)

        def paint_panel(frame):
            """A page's ground: the rounded grey panel its rows lie on, or nothing for the tiles of a single topic."""
            colors = plan["palette"]
            if getattr(frame, "plain", False):
                frame.configure(bg=colors.shell)
                return
            frame.configure(bg=colors.card)
            card_corners(frame, colors.card, colors.card, colors.shell, px(18), corner_images)

        def dress_scope_buttons(target):
            target.buttons[:] = [item for item in target.buttons if item[0].winfo_exists()]
            for button, tone, ground, bold in target.buttons:
                dress_button(button, tone, ground, bold)
                if getattr(button, "reference", False):
                    button.configure(image=icon("external", px(14), plan["palette"].accent))
                elif icon_name := getattr(button, "icon_name", None):
                    button.configure(image=icon(icon_name, px(13), plan["palette"].text))

        def paint_scope(target, tree):
            """The theme for what one scope built below `tree`: the search results after each query, everything on a
            theme change, a page built later."""
            family = plan["family"]
            dress_scope_buttons(target)
            target.boxes[:] = [item for item in target.boxes if item[0].winfo_exists()]
            for box, ground in target.boxes:
                looks = plan["sets"][ground]
                box.configure(style=looks.combobox(plan["grounds"][ground]), font=(family, -fpx(13.5)))
                looks.dropdown(box, size=10)
            target.entries[:] = [item for item in target.entries if item[0].winfo_exists()]
            for entry, ground in target.entries:
                entry.configure(style=plan["entry"][ground], font=(family, -fpx(13.5), "bold"))
                if hasattr(entry, "key_width"):
                    entry.configure(width=key_columns(entry))
            dress_segments(target)
            paint_tree(tree, tree.cget("bg"))
            paint_tiles(target)
            for flow in target.flows:
                if flow.winfo_exists():
                    flow.configure(bg=flow.master.cget("bg"))

        def color_settings(restyle=False):
            theme = self.theme
            family = self.theme_font()
            heading_family = self.theme_font(heading=True)
            colors = plan_palette(theme)
            text, shell = colors.text, colors.shell
            grounds = {"shell": shell, "card": colors.card, "row": mix_color(colors.card, text, .043)}
            # The soft red of "Runbook beenden" (draft: #3a2326, edge #5c3439, text #f1d5d5 on the default theme).
            quit_fill = mix_color(colors.card, "#b0444e", .2)
            sets = {}
            for name, ground in grounds.items():
                field = colors.field if name == "shell" else field_on(ground)
                button = (field, field, text, mix_color(field, text, .1))
                tones = {**colors.tones, "plain": button, "card": button,
                         "quit": (quit_fill, quit_fill, mix_color(text, "#f0b8b8", .5),
                                  mix_color(quit_fill, "#b0444e", .12)),
                         # The one main button of a page in the theme's sand with dark text.
                         "main": (theme.primary_color, theme.primary_color, "#1d1607",
                                  mix_color(theme.primary_color, "#ffffff", .12)),
                         # A choice in a dark pill that is not the chosen one.
                         "quiet": (shell, shell, colors.muted, mix_color(shell, text, .08))}
                sets[name] = PlanLooks.of(dialog, colors._replace(card=ground, field=field, tones=tones), family,
                                          px(100) / 100, zoom=self.text_size / 100, heading_family=heading_family,
                                          native=self.native)
            colors = sets["shell"].palette._replace(card=colors.card)
            looks = sets["shell"]
            plan.update(looks=looks, sets=sets, grounds=grounds, palette=colors, family=family, entry={}, bad_entry={})
            plan["look"] = SimpleNamespace(
                px=px, fpx=fpx, family=family, text=text, muted=colors.muted, panel=colors.card, row=grounds["row"],
                field=field_on(colors.card), shell=shell, active=theme.active, language=lambda: self.language)
            for name, ground in grounds.items():
                entry_style = plan["entry"][name] = "Settings." + sets[name].entry(ground)
                style.configure(entry_style, padding=(px(8), px(5)))
                bad_style = plan["bad_entry"][name] = "Doubled." + entry_style
                style.configure(bad_style, foreground=DOUBLED_KEY)
                style.map(bad_style, foreground=[("disabled", colors.disabled), ("!disabled", DOUBLED_KEY)])
            scroll.configure(style=looks.scrollbar(shell))
            for widget in (dialog, bar, *bar.winfo_children(), body, home, tile_grid, viewport, sheet, search_view,
                           footer, footer_flow):
                widget.configure(bg=shell)
            support.configure(image=cup_icon(dialog, fpx(15.5)))
            nav_hint.configure(bg=theme.field_color, fg=text, highlightbackground=theme.field_color,
                               highlightcolor=theme.field_color, font=(family, -fpx(12.5)))
            hero.apply(plan["look"], theme.field_color)
            search_field.writing = self.text_size / 100
            search_field.apply_theme(theme._replace(panel=shell), family, icon)
            for each in rails.values():
                each.configure(bg=shell)
                for topic in each.winfo_children():
                    topic.apply(plan["look"], shell)
            for frame in settings_pages.values():
                paint_panel(frame)
            for target, trees in ((pages_scope, (sheet,)), (results["scope"], (search_view,))):
                for tree in trees:
                    paint_scope(target, tree)
            paint_extras(sheet)
            show_key_state()
            refresh_marks()
            if (mark := title_close(dialog, bar, hero, looks=looks, points=12, pady=7)) is not None:
                mark.destroy()  # the hero has its own X
            if restyle:
                looks.dress(dialog, caption=shell)

        def paint_extras(tree):
            """The theme's three colours as round discs beside its list, where `tree` holds it."""
            theme = self.theme
            for canvas in all_children(tree):
                if getattr(canvas, "role", None) != "swatches":
                    continue
                canvas.configure(bg=canvas.master.cget("bg"), height=px(22))
                canvas.delete("all")
                swatch = theme.edge if theme.treatment == CLASSIC else theme.accent
                canvas.discs = [disc(canvas, px(21), shade, mix_color(shade, theme.text, .18))
                                for shade in (theme.panel, swatch, theme.text)]
                for index, image in enumerate(canvas.discs):
                    canvas.create_image(index * px(25) + 1, 0, image=image, anchor="nw")

        def all_children(widget):
            for child in widget.winfo_children():
                yield child
                yield from all_children(child)

        def update_labels():
            dialog.title(brand_title(word(OPTIONS_NAME)))
            for each in scopes():
                for variable, value in each.texts:
                    variable.set(word(value))
                for refresh in each.refresh:
                    refresh()
                for flow in each.flows:
                    if flow.winfo_exists():
                        flow.reflow()
            for action, variable in key_vars.items():
                # "Strg" or "Ctrl": the saved keys in the new language, a key being typed stays.
                if same_key(variable.get(), saved_key(action)) and variable.get() != saved_key(action):
                    variable.set(saved_key(action))
            search_field.set_language(self.language)
            for topic in topics.values():
                topic.draw()
            for card in pages_scope.cards:
                card.draw()
            draw_scenes()
            sync_head()
            hero.draw()
            place_content()
            refresh_manual_level()
            sync_hud_layout()
            sync_runbook_note()
            sync("build_open")
            show_key_state()
            clip_status.set("")
            update_clip_rows()
            draw_tiles()

        # Opening -----------------------------------------------------------------------------------------------------
        show_page(page if page in settings_pages else HOME)
        color_settings()
        update_labels()
        refresh_states()
        # One size for the start page, every topic and the search (Fabi, 20.12.2026: no jumping between pages).
        dialog.minsize(min(width, px(560)), min(height, px(400)))
        dialog.maxsize(right - left - px(16), bottom - top - px(40))
        x, y = (left + right - width) // 2, (top + bottom - min(bottom - top, height + px(38))) // 2
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        with hidden_until_drawn(dialog):
            dialog.update_idletasks()
            place_content()
            dialog.deiconify()
            dialog.update_idletasks()
            plan["looks"].dress(dialog, caption=plan["palette"].shell)
            if self.native and hasattr(self.native, "repaint_changed_only"):
                # Each Tk widget redraws itself on a size change; Windows need not repaint the whole dialog as well.
                try:
                    self.native.repaint_changed_only(dialog)
                except Exception:
                    pass
            body.bind("<Configure>", follow_width)
            settle_window(dialog)
            if not dialog.winfo_exists():
                return
            finish_step()
            settle_window(dialog)
        if not dialog.winfo_exists():
            return
        dialog.lift()
        dialog.focus_force()
        guide._schedule_targets()
        warm_scenes()
