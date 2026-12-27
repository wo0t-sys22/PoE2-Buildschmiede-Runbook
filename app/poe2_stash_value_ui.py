"""Alt+R over a special stash tab: what the open tab is worth, beside it (prototype, Fabi 19.12.2026).

The Runeshape book's key (poe2_runeshape_ui) asks the StashScanner first. It takes one picture of the game and reads it
in a thread (poe2_stash_value): when a tab whose slots it knows is open (Currency, Runes, Essences and the others in
poe2_stash_layouts.json), a window right of the tab shows the total at the cached market prices and the stacks it is
mostly made of; otherwise the key does what it did before. The total is green only when every item was read, named and
priced; otherwise it stands as "at least", and a card shows what is missing and in which slots (Fabi, 25.12.2026). A
stash open at another tab, or one a tooltip lies over, gets a note which tabs can be read (`unknown_tab`). An open Ritual
window is looked for first, in a few milliseconds: its Uniques and Omens get their prices from this press's one picture
(poe2_ritual_value_ui; Fabi, 25.12.2026). Over a stash or a Ritual window that picture stays the press's only one, on
Windows too (poe2_runeshape_ui).
Each scan leaves its picture and reading in the profile folder (stash-scans), so a tab the scan missed can be looked
at afterwards.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import queue
from threading import Thread
import time
import tkinter as tk

from poe2_anoints import DELIRIUM_TAB, STOCK_PREF, own_stock, stock_of
from poe2_build_art import build_icon
from poe2_build_import_interface_controls import Pill
from poe2_market import market_item_key, market_quote, market_unit_art
from poe2_market_history import series_stats, trend_direction
from poe2_market_history_ui import draw_line, open_market_history, row_series, trend_color
from poe2_money import show_money
from poe2_overlay_controls import BrandTitle, brand_sand
from poe2_overlay_theme_art import mix_color
from poe2_price_summary import price_text
from poe2_ritual_value import RitualReading, find_panel, price_categories as ritual_categories, read_window
from poe2_ritual_value_ui import RitualPrices, tags_float
from poe2_runeshape_ui import BEST, ITEM_ICON, PRICE_ICON, BookHint, _PriceWindow, clear_view
from poe2_stash_value import (LOW_SEEN, Picture, TAB_CORNER, UNITS_HIGH, divine_value, find_tab, is_open, line_around,
                              price_categories, read_stacks, stash_open, stash_worth)

# How often the window looks for the scan's result (ms).
SCAN_POLL = 40
# The rows the window names; the rest is summed in one line.
TOP_ROWS = 7
# What the total leaves out: so many items are named, of more only their pictures stand there, MISSING_ART at most.
NAMED_MISSING = 3
MISSING_ART = 7
# The tab in small beside it, its missing slots light.
TAB_MAP = 116
WIDTH = 400
# The price's last 48 hours beside each stack (Fabi, 23.12.2026: which currencies rise and which fall, so that one can
# exchange the falling ones in time). Stacks outside the rows that fell this much (percent) get a card of their own.
TREND = (56, 20)
FALLING = -5
MOST_FALLING = 4
# Where the window stands: this many units right of the tab.
GAP = 24
SCAN_FOLDER = "stash-scans"
# The last scan, and the last one of a stash whose tab was not recognised: the next press that works leaves it there.
LAST_SCAN, MISSED_SCAN = "letzter-scan", "nicht-erkannt"
# The scan's picture: the tab and this many units around it (not the chat below, not the rest of the screen).
SCAN_MARGIN = 24
# The stash stands at the same place for a picture size, on a full screen at TAB_CORNER: the first scan looks there and
# then over the whole picture; once a tab was found surely (CORNER_SEEN), the next scans look only at its corner, and
# after RECHECK presses without a tab there the whole picture again.
CORNER_SEEN = .6
RECHECK = 4


def _text(app, german, english):
    return english if app.language == "en" else german


def own_areas(app, view, width):
    """Where the Runbook's own windows lie on the game's picture `width` pixels wide: [(left, top, right, bottom)] in its
    pixels. None on Linux, where the picture is the game window's own."""
    if getattr(getattr(app, "native", None), "own_windows_in_picture", False) is not True:
        return ()
    _, view_x, view_y, view_width, _ = view
    scale, call, found = width / view_width, app.root.tk.call, []
    try:
        shown = app.root.tk.splitlist(call("wm", "stackorder", "."))  # every window that shows, whatever it belongs to
        for path in shown:
            left, top, wide, high = (int(call("winfo", each, path)) for each in ("rootx", "rooty", "width", "height"))
            left, top = left - view_x, top - view_y
            found.append(tuple(round(value * scale) for value in (left, top, left + wide, top + high)))
    except tk.TclError:
        logging.debug("Stash-Wert: eigene Fenster nicht gefunden.", exc_info=True)
    return tuple(found)


class StashScanner:
    """One scan per press; the window it opens; the look at the tab while the window shows."""

    def __init__(self, app):
        self.app = app
        self.window = None
        self.busy = False
        self.poll_job = None
        self.last = None  # (view, placement) of the last tab found
        self.corners = {}  # {(width, height): (left, top) units of the tab found there}
        self.misses = 0  # presses in a row without a tab at the known corner
        # The last press found the stash open, but no tab for sure: which note says so ("stash_tab": none of those it
        # reads, "stash_line": the line around one was not seen), "" otherwise.
        self.unknown_tab = ""
        self.ritual_open = False  # the last press found an open Ritual window: no book is there
        self.ritual = None  # (view, offers) of the Ritual prices shown last

    def press(self, fallback):
        """Scans the game's picture for a special stash tab. True when the press is the scan's: the window, or the
        `fallback` once the scan found no tab. False when the game's picture cannot be taken here."""
        app = self.app
        if self.busy:
            return True
        self.unknown_tab, self.ritual_open = "", False
        native = getattr(app, "native", None)
        capture = getattr(native, "capture_game_screen", None)
        if not (capture and getattr(native, "runeshape_reading", False)) or getattr(app, "current", None) is None:
            return False
        # The Ritual prices still lying there: the key puts them away unless the window offers something else now.
        before = self.ritual if self.window is not None and self.window.winfo_exists() else None
        started = time.perf_counter()
        try:
            view = native.game_panel_view()
            if view:
                clear_view(native, self)  # what the last press showed must not lie on the picture
                own = own_areas(app, view, view[3])
            frame = capture(view, view[4]) if view else None
        except OSError:
            logging.exception("Stash-Wert: Spielbild nicht aufgenommen.")
            frame = None
        if not (isinstance(frame, tuple) and len(frame) == 3):
            return False
        self.ritual = None
        width, height, pixels = frame
        picture = Picture(width, height, pixels)
        captured = time.perf_counter()
        # Here, not in the thread: the caller must know before it takes a picture for the book (9 ms on a 4K screen).
        try:
            panel = find_panel(picture) if tags_float(app) else None
        except Exception:
            logging.exception("Ritual-Preise: Fenster nicht gesucht.")
            panel = None
        searched = time.perf_counter()
        self.ritual_open = panel is not None
        self.busy = True
        result = queue.Queue(maxsize=1)
        directory = getattr(app, "directory", None)
        folder = Path(directory) / SCAN_FOLDER if directory else None
        size = (width, height)
        corner = self.corners.get(size)
        whole = corner is None or self.misses + 1 >= RECHECK

        def work():
            timings = {"capture": round(captured - started, 3), "ritual": round(searched - captured, 3)}
            placement = reading = None
            near, stash = [], False
            if panel is not None:
                try:
                    ritual = read_window(picture, panel)
                    ritual_categories(ritual)  # loads the item names here, as below
                except Exception:
                    logging.exception("Ritual-Preise: Lesen fehlgeschlagen.")
                    ritual = RitualReading(panel, (), True)
                timings["read"] = round(time.perf_counter() - searched, 3)
                result.put((ritual, None, timings, ""))
                return
            try:
                placement = find_tab(picture, corner=corner or TAB_CORNER, near=near)
                # A tab whose line does not run around it (still sliding in, or its colour as dark as the stash) is a
                # stash as well: the note says so, not the book's.
                stash = placement is None and (stash_open(picture) or any(map(is_open, near)))
                everywhere = placement is None and (whole or stash)
                if everywhere:
                    placement = find_tab(picture, near=near)
                timings["find"] = round(time.perf_counter() - captured, 3)
                timings["search"] = "whole" if everywhere else "corner"
                if placement is not None:
                    reading = read_stacks(picture, placement, own)
                    timings["read"] = round(time.perf_counter() - captured - timings["find"], 3)
                    # The item names' market categories: the first time this loads the lexicon (most of a second),
                    # here rather than while the window is built.
                    price_categories(reading)
            except Exception:
                logging.exception("Stash-Wert: Lesen fehlgeschlagen.")
            unknown = ""
            if stash and placement is None:
                unknown = "stash_line" if any(is_open(place) and not line_around(picture, place)
                                              for place in near) else "stash_tab"
            result.put((placement, reading, timings, unknown))
            try:
                if folder is not None:
                    save_scan(folder, picture, placement, reading, timings, near, unknown)
            except OSError:
                logging.debug("Stash-Wert: Scan nicht gespeichert.", exc_info=True)

        Thread(target=work, name="stash-scan", daemon=True).start()
        self.poll_job = app.root.after(SCAN_POLL, lambda: self._poll(result, view, fallback, started, size, before))
        return True

    def _poll(self, result, view, fallback, started, size, before=None):
        self.poll_job = None
        try:
            placement, reading, timings, self.unknown_tab = result.get_nowait()
        except queue.Empty:
            self.poll_job = self.app.root.after(SCAN_POLL,
                                                lambda: self._poll(result, view, fallback, started, size, before))
            return
        self.busy = False
        if isinstance(placement, RitualReading):
            if not getattr(self.app, "closed", False):
                self.show_ritual(placement, view, before, timings, started)
            return
        if placement is not None and placement.seen >= CORNER_SEEN:
            self.corners[size] = (placement.left, placement.top)
        self.misses = 0 if placement is not None or timings.get("search") == "whole" else self.misses + 1
        if getattr(self.app, "closed", False):
            return
        if reading is None:
            if self.unknown_tab:
                logging.info("Stash-Wert: Truhe offen, aber kein lesbares Fach erkannt (%s), Zeiten %s", self.unknown_tab,
                             timings)
            fallback()
            return
        self.last = (view, placement)
        self.keep_emotions(reading)
        self.window = StashValueWindow(self.app, reading, view, self).window
        timings["window"] = round(time.perf_counter() - started, 3)
        logging.info("Stash-Wert: %s, %d Stapel, %d unsicher, %d verdeckt, %d ohne Namen, Zeiten %s", placement.tab.key,
                     len(reading.stacks), len(reading.unsure), len(reading.covered), len(reading.unnamed), timings)

    def show_ritual(self, reading, view, before, timings, started):
        """The prices over the Ritual window; a note where it offers neither Uniques nor Omens, or nothing was seen in
        it. Pressed again while the window offers the same, the key only puts them away."""
        offers = tuple((offer.column, offer.row, offer.options) for offer in reading.offers)
        if before == (view, offers):
            return
        if offers:
            self.ritual = view, offers
            self.window = RitualPrices(self.app, reading, view, self).window
        else:
            self.window = BookHint(self.app, "ritual_blank" if reading.blank else "ritual_empty", self).window
        timings["window"] = round(time.perf_counter() - started, 3)
        logging.info("Ritual-Preise: %d Uniques und Omen, %d nicht erkannt, Zeiten %s", len(offers),
                     sum(not offer.options for offer in reading.offers), timings)

    def keep_emotions(self, reading):
        """A read Delirium tab tells the anointments what the player owns (poe2_anoint_window)."""
        before = own_stock(getattr(self.app, "prefs", None))
        stock = stock_of(reading, before)
        if stock is None or stock == before:
            return
        self.app.save_preferences(**{STOCK_PREF: stock})
        window = getattr(self.app, "anoint_window", None)
        if window is not None and window.window.winfo_exists():
            window.show_stock()

    def rescan(self):
        """The Neu-lesen pill: the same scan as the key, from the window. Without a tab a note says so."""
        self.press(self.show_hint)

    def show_hint(self):
        self.window = BookHint(self.app, self.unknown_tab or "stash_tab", self).window

    def close(self):
        if self.window is not None and self.window.winfo_exists():
            self.window.destroy()
        self.window = None

    def stop(self):
        """Ends the scan: a picture still read in its thread is not looked at, the next press scans afresh."""
        if self.poll_job is not None:
            self.app.root.after_cancel(self.poll_job)
            self.poll_job = None
        self.busy = False
        self.close()


def save_scan(folder, picture, placement, reading, timings, near=(), unknown=False):
    """The tab's part of the picture as letzter-scan.bmp and what was read in it as letzter-scan.json, with the best
    places tried (`near`). Only for a press at a stash: a tab found, a place nearly enough for one (LOW_SEEN), or the
    stash open at a tab that was not found (`unknown`, also kept as nicht-erkannt); a press for the book or the well
    leaves the last scan as it was."""
    from plattform import panel_bitmap

    shown = placement or next((found for found in near if found.seen >= LOW_SEEN), None)
    if shown is None and not unknown:
        return False
    corner = TAB_CORNER if unknown else (shown.left, shown.top)
    folder.mkdir(parents=True, exist_ok=True)
    scale = picture.scale
    left = max(0, round((corner[0] - SCAN_MARGIN) * scale))
    top = max(0, round((corner[1] - SCAN_MARGIN) * scale))
    right = min(picture.width, round((corner[0] + 936 + SCAN_MARGIN) * scale))
    bottom = min(picture.height, round((corner[1] + 936 + SCAN_MARGIN) * scale))
    stride = picture.width * 4
    rows = b"".join(picture.pixels[y * stride + left * 4:y * stride + right * 4] for y in range(top, bottom))
    bitmap = panel_bitmap(right - left, bottom - top, rows)
    found = None
    if placement is not None:
        found = {"tab": placement.tab.key, "left": round(placement.left, 2), "top": round(placement.top, 2),
                 "seen": round(placement.seen, 3), "score": round(placement.score, 2), "inset": placement.inset,
                 "cells": list(placement.cells)}
    stacks = [{"slot": stack.slot.id, "count": stack.count, "digits": stack.digits,
               **({"item": stack.slot.name} if stack.slot.open else {})}
              for stack in (reading.stacks if reading else ())]
    unsure = [{"slot": stack.slot.id, "digits": stack.digits} for stack in (reading.unsure if reading else ())]
    covered = [slot.id for slot in (reading.covered if reading else ())]
    tried = [{"tab": found.tab.key, "left": round(found.left, 2), "top": round(found.top, 2),
              "seen": round(found.seen, 3), "score": round(found.score, 2), "cells": list(found.cells)}
             for found in near]
    data = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "size": [picture.width, picture.height],
            "picture": [left, top, right, bottom], "tab": found, "stacks": stacks, "unsure": unsure,
            "covered": covered, "apart": [slot.id for slot in (reading.apart if reading else ())], "tried": tried,
            "unknown": unknown or "", "timings": timings}
    text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    for name in (LAST_SCAN, MISSED_SCAN) if unknown else (LAST_SCAN,):
        (folder / f"{name}.bmp").write_bytes(bitmap)
        (folder / f"{name}.json").write_text(text, encoding="utf-8")
    return True


class StashValueWindow(_PriceWindow):
    """Right of the tab: its total, the stacks it is mostly made of, what has no price or was not read surely."""

    def __init__(self, app, reading, view, scanner):
        super().__init__(app, scanner)
        self.reading, self.scanner = reading, scanner
        placement = reading.placement
        _, view_x, view_y, _, view_height = view
        scale = view_height / UNITS_HIGH
        px = self.px
        width = px(WIDTH)
        x = view_x + round((placement.left + 936 + GAP) * scale)
        y = view_y + round(placement.top * scale)
        native = getattr(app, "native", None)
        area = native.work_area(point=(x, y)) if native is not None else None
        if area:
            x = max(area[0], min(x, area[2] - width))
            y = max(area[1], y)
        self.place_at = (x, y, width)
        self.shown = False
        self.state = None  # what the last draw showed
        self.draw()

    def amount(self, parent, divines, *, color=None, points=12, weight="bold", exalted_per_divine=None):
        """A value with its unit's icon: Divine Orbs from one, Exalted Orbs below when their rate is known; as the HUD
        writes prices, Divine Orbs with one decimal, Exalted Orbs whole (Fabi, 20.12.2026)."""
        unit, value = "Divine Orb", divines
        if divines < 1 and exalted_per_divine:
            unit, value = "Exalted Orb", divines * exalted_per_divine
        label = self.label(parent, "", color=color, points=points, weight=weight)
        return show_money(label, price_text(value, self.app.language, unit), unit,
                          self.px(PRICE_ICON if points >= 14 else 22), padx=self.px(3), language=self.app.language)

    def item_label(self, slot):
        return slot.label(self.names) or self.text("freies Feld", "free slot")

    def counted(self, count, german, english, *, german_one=None, english_one=None):
        """'1 Feld' / '3 Felder': the count with the noun in its number."""
        if count == 1:
            return self.text(german_one or german, english_one or english)
        return self.text(german, english)

    def words(self, german, hybrid, english):
        return {"de": german, "hybrid": hybrid}.get(self.app.language, english)

    def nothing_read(self):
        """(heading, note) of a tab found in which no stack could be read: what stands in the way, None when some
        could."""
        reading = self.reading
        if reading.stacks or reading.apart and not reading.unsure and not reading.covered:
            return None
        if len(reading.covered) > len(reading.unsure):
            return self.text("Verdeckt", "Covered"), self.words(
                "Etwas liegt über dem Fach. Maus vom Fach nehmen und „Neu lesen“.",
                "Etwas liegt über dem Tab. Maus vom Stash nehmen und „Neu lesen“.",
                "Something lies over the tab. Move the mouse off the stash and read again.")
        if reading.unsure:
            return self.text("Zahlen nicht lesbar", "Numbers not readable"), self.words(
                "Das Fach ist erkannt, die Zahlen darin sind unscharf. Im Spiel die volle Auflösung des Bildschirms "
                "wählen und „Neu lesen“.",
                "Der Tab ist erkannt, die Zahlen darin sind unscharf. Im Spiel die volle Auflösung des Bildschirms "
                "wählen und „Neu lesen“.",
                "The tab was found, its numbers are blurred. Choose the screen's full resolution in the game and read "
                "again.")
        return self.words("Fach ist leer", "Tab ist leer", "Tab is empty"), ""

    @staticmethod
    def market_missing(slot, snapshots):
        """Whether the item has a market whose prices are not there: they load, or could not be fetched."""
        key = market_item_key(slot.name) if slot.name else None
        return key is not None and not snapshots.get(key[0])

    def histories(self, snapshots):
        """({category: history of the last 48 hours}, whether some still load), as the HUD's price list asks for them."""
        market = getattr(self.app, "market", None)
        found, loading = {}, False
        if not hasattr(market, "get_history"):
            return found, loading
        for category, snapshot in snapshots.items():
            if snapshot is None:
                continue
            history, busy = market.get_history(category, snapshot,
                                               online=getattr(self.app, "website_enabled", True) is True)
            loading |= bool(busy)
            if history is not None:
                found[category] = history
        return found, loading

    @staticmethod
    def trend(name, snapshots, histories):
        """(quote, unit, series, change in percent) of one piece's last 48 hours, None without a history. In Divine
        Orbs, what the tab is counted in; the Divine Orb itself in Exalted Orbs."""
        key = market_item_key(name) if name else None
        quote = market_quote(snapshots.get(key[0]), *key) if key else None
        history = histories.get(key[0]) if quote is not None else None
        if history is None:
            return None
        unit = "Exalted Orb" if name == "Divine Orb" else "Divine Orb"
        series = row_series(history, quote.row.id, unit)
        stats = series_stats(series)
        return None if stats is None or stats.percent is None else (quote, unit, series, stats)

    def change(self, percent):
        """'+4 %' / '−12 %' / '±0 %'."""
        whole = round(abs(percent))
        return f"{'±' if not whole else '+' if percent > 0 else '−'}{whole} %"

    def trend_chart(self, parent, trend, histories):
        """The small graph and under it the change; a click opens the price list's detail window."""
        quote, unit, series, stats = trend
        px, color = self.px, trend_color(self.guide, trend_direction(stats))
        width, height = px(TREND[0]), px(TREND[1])
        box = tk.Frame(parent, bg=parent.cget("bg"))
        chart = tk.Canvas(box, width=width, height=height, bd=0, highlightthickness=0, bg=box.cget("bg"))
        chart.pack()
        draw_line(chart, series, series[0][0], series[-1][0], (px(2), px(2), width - px(4), height - px(2)), color,
                  box.cget("bg"), width=max(1.0, px(15) / 10), dot=max(1.5, px(2)))
        change = self.label(box, self.change(stats.percent), color=color, points=9)
        change.pack()
        history = histories[quote.category]

        def detail(_event=None):
            open_market_history(self.guide, quote.row, quote.category, history.league_id, unit, history,
                                dict(quote.values).get(unit), anchor=self.window.winfo_pointerxy())

        for widget in (chart, change):
            self.clickable(widget, detail)
        return box

    def share(self, value, total):
        share = 100 * value / total
        return "< 1 %" if share < .5 else f"{round(share)} %"

    def missing(self, worth, snapshots, loading):
        """[(text, slots)] of what the total leaves out, one line a reason."""
        reading, found = self.reading, []

        def add(slots, german, english, german_one=None, english_one=None):
            if slots:
                count = len(slots)
                found.append((self.counted(count, german.format(count), english.format(count), german_one=german_one,
                                           english_one=english_one), slots))

        add(reading.covered, "{} Felder verdeckt", "{} slots covered", "1 Feld verdeckt", "1 slot covered")
        add([stack.slot for stack in reading.unsure], "{} Zahlen nicht lesbar", "{} numbers not readable",
            "1 Zahl nicht lesbar", "1 number not readable")
        add([stack.slot for stack in reading.unnamed], "{} Items nicht erkannt", "{} items not recognised",
            "1 Item nicht erkannt", "1 item not recognised")
        add(reading.apart, "{} Items ohne festen Preis", "{} items without a fixed price", "1 Item ohne festen Preis",
            "1 item without a fixed price")
        # A stack whose market has not come (yet) has no price for now, not none at all.
        waiting = [stack.slot for stack in worth.unpriced if self.market_missing(stack.slot, snapshots)]
        if loading:
            add(waiting, "{} Preise laden noch", "{} prices still loading", "1 Preis lädt noch", "1 price still loading")
        else:
            add(waiting, "{} Stapel: gerade keine Marktpreise da", "{} stacks: no market prices right now",
                "1 Stapel: gerade keine Marktpreise da", "1 stack: no market prices right now")
        add([stack.slot for stack in worth.unpriced if stack.slot.name and stack.slot not in waiting],
            "{} Stapel ohne Marktpreis", "{} stacks without a market price", "1 Stapel ohne Marktpreis",
            "1 stack without a market price")
        return found

    def draw_missing(self, worth, snapshots, loading):
        """The card of what the total leaves out: the tab in small with those slots light, and beside it each reason with
        the items it concerns, the dearest first."""
        px, colors = self.px, self.colors
        found = self.missing(worth, snapshots, loading)
        if not found:
            return
        card = self.card(self.body, padx=12, pady=8)
        card.pack(fill="x", padx=px(8), pady=px(4))
        ground = card.body.cget("bg")
        self.label(card.body, self.text("Fehlt im Wert", "Missing from the value"), points=11, weight="bold").pack(
            anchor="w", pady=(0, px(6)))
        row = tk.Frame(card.body, bg=ground)
        row.pack(fill="x")
        self.tab_map(row, {slot.id for _, slots in found for slot in slots}).pack(side="left", anchor="n",
                                                                                 padx=(0, px(12)))
        column = tk.Frame(row, bg=ground)
        column.pack(side="left", fill="both", expand=True)
        wrap = px(WIDTH - 2 * 8 - 2 * 12 - 12 - 4) - px(TAB_MAP)
        for index, (text, slots) in enumerate(found):
            self.label(column, text, points=11, anchor="w", justify="left", wraplength=wrap).pack(
                fill="x", pady=(px(6) if index else 0, 0))
            named = sorted((slot for slot in slots if slot.name),
                           key=lambda slot: -(divine_value(slot.name, snapshots) or 0))
            arts = tk.Frame(column, bg=ground)
            for slot in named[:MISSING_ART]:
                art = build_icon(arts, market_unit_art(slot.name), px(24))
                if art is not None:
                    picture = tk.Label(arts, image=art, bg=ground, bd=0)
                    picture.image = art
                    picture.pack(side="left", padx=(0, px(4)))
            if len(named) > MISSING_ART:
                self.label(arts, f"+{len(named) - MISSING_ART}", color=colors.muted, points=10).pack(side="left")
            if named:
                arts.pack(anchor="w", pady=(px(3), 0))
            if 0 < len(named) <= NAMED_MISSING:
                self.label(column, ", ".join(map(self.item_label, named)), color=colors.muted, points=10, anchor="w",
                           justify="left", wraplength=wrap).pack(fill="x")
        if self.reading.covered:
            self.label(card.body, self.words(
                "Maus und Fenster vom Fach nehmen, dann „Neu lesen“.", "Maus und Fenster vom Tab nehmen, dann „Neu lesen“.",
                "Move the mouse and any window off the tab, then read again."), color=colors.muted, points=10,
                anchor="w", justify="left", wraplength=px(WIDTH - 50)).pack(fill="x", pady=(px(6), 0))

    def tab_map(self, parent, missing):
        """The tab's slots in small: a stack read in grey, an empty slot dark, one missing from the total light."""
        size, colors = self.px(TAB_MAP), self.colors
        ground = mix_color(colors.card, colors.shell, .6)
        read = {stack.slot.id for stack in self.reading.stacks}
        scale, gap = size / 936, max(1, self.px(1))
        # The old Vision Runes lie below the tab: with one of them the picture reaches down to it.
        low = max([936, *(slot.y + slot.height for slot in self.reading.placement.tab.slots
                          if slot.id in missing or slot.id in read)])
        canvas = tk.Canvas(parent, width=size, height=round(low * scale), bg=ground, bd=0, highlightthickness=0)
        for slot in self.reading.placement.tab.slots:
            if slot.id not in missing and slot.id not in read and not slot.shown:
                continue
            fill = (colors.text if slot.id in missing else mix_color(colors.field, colors.text, .28)
                    if slot.id in read else colors.field)
            left, top = slot.x * scale, slot.y * scale
            canvas.create_rectangle(left + gap, top + gap, left + slot.width * scale, top + slot.height * scale,
                                    fill=fill, width=0, tags="missing" if slot.id in missing else "slot")
        return canvas

    def draw(self):
        reading, px, colors = self.reading, self.px, self.colors
        muted = colors.muted
        snapshots, loading = self.snapshots(price_categories(reading))
        worth = stash_worth(reading, snapshots)
        # While prices load, the window is built anew only when a price came: no flicker every poll.
        histories, charts_loading = self.histories(snapshots)
        state = (worth.total, len(worth.rows), len(worth.unpriced), loading,
                 tuple(sorted((category, id(history)) for category, history in histories.items())),
                 sum(self.market_missing(stack.slot, snapshots) for stack in worth.unpriced))
        if state == self.state:
            self.wait_for_prices(loading or charts_loading)
            return
        self.state = state
        # The new content is built beside the old and swapped in at once.
        old, self.body = self.body, tk.Frame(self.window, bg=colors.shell)
        nothing = self.nothing_read()
        rate = worth.exalted_per_divine
        language = self.guide.display_language

        # Heading: the tab, its total, how many stacks it was read from.
        head = self.card(self.body, padx=14, pady=10)
        head.pack(fill="x", padx=px(8), pady=(px(8), px(4)))
        # The brand on top, the cross beside it: the stream names the tool (Fabi, 20.12.2026). The window is narrow,
        # so the function stands under "Buildschmiede Runbook".
        brand = tk.Frame(head.body, bg=head.body.cget("bg"))
        brand.pack(fill="x", pady=(0, px(8)))
        self.close_mark(brand).pack(side="right")
        name = {"de": "Truhenwert", "hybrid": "Stash-Wert"}.get(self.app.language, "Stash value")
        BrandTitle(brand, name, px=px, family=self.family, text=colors.text, sand=brand_sand(self.theme), points=12,
                   icon=36, stacked=True).pack(side="left")
        top = tk.Frame(head.body, bg=head.body.cget("bg"))
        top.pack(fill="x")
        self.label(top, reading.placement.tab.label(language), points=12, weight="bold").pack(side="left")
        Pill(top, self.text("Neu lesen", "Read again"), self.scanner.rescan, looks=self.looks, tone="plain", size=10,
             padx=8, pady=1, ground=top.cget("bg")).pack(side="right", padx=(0, px(10)))
        total = tk.Frame(head.body, bg=head.body.cget("bg"))
        total.pack(fill="x", pady=(px(6), 0))
        if worth.rows:
            # Green says: that is what the tab is worth. With something missing it is worth at least that, in plain white.
            if not worth.complete:
                self.label(total, self.text("mindestens", "at least"), color=muted, points=11).pack(
                    side="left", padx=(0, px(8)))
            self.amount(total, worth.total, color=BEST if worth.complete else colors.text, points=18).pack(side="left")
            if rate and worth.total >= 1:
                exalted = show_money(self.label(total, "", color=muted, points=11),
                                     f"≈ {price_text(worth.total * rate, self.app.language, 'Exalted Orb')}",
                                     "Exalted Orb", px(20), padx=px(3), language=self.app.language)
                exalted.pack(side="left", padx=(px(10), 0))
        else:
            self.label(total, nothing[0] if nothing else self.text("Preise laden …", "Prices loading …") if loading else
                       self.text("Kein Wert", "No value"), color=muted, points=14).pack(side="left")
        count = len(reading.stacks)
        detail = nothing[1] if nothing else self.counted(
            count, f"Alles gelesen, {count} Stapel", f"Everything read, {count} stacks",
            english_one="Everything read, 1 stack") if worth.complete else self.counted(
            count, f"{count} Stapel gelesen", f"{count} stacks read", english_one="1 stack read")
        if detail:
            self.label(head.body, detail, color=muted, points=10, wraplength=px(WIDTH - 50), justify="left",
                       anchor="w").pack(anchor="w", pady=(px(4), 0))

        if reading.placement.tab.key == DELIRIUM_TAB and hasattr(self.app, "open_anoint_window"):
            Pill(head.body, self.words("Einflößungen damit", "Anointments damit", "Anointments with these"),
                 lambda: self.app.open_anoint_window(stock=True), looks=self.looks, tone="selected", size=11, padx=12,
                 pady=4, ground=head.body.cget("bg")).pack(anchor="w", pady=(px(8), 0))

        if not nothing and not worth.complete:
            self.draw_missing(worth, snapshots, loading)

        # The stacks the worth is mostly made of, the rest in one line.
        if worth.rows:
            rows = self.card(self.body, padx=12, pady=8)
            rows.pack(fill="x", padx=px(8), pady=px(4))
            shown = worth.rows[:TOP_ROWS]
            # Two lines a row: the name, and under it the count and the share; the value on the right.
            inner = px(WIDTH - 2 * 8 - 2 * 12 - 4)
            for stack, value in shown:
                line = tk.Frame(rows.body, bg=rows.body.cget("bg"))
                line.pack(fill="x", pady=px(3))
                line.columnconfigure(1, weight=1)
                used = 0
                art = build_icon(line, market_unit_art(stack.slot.name), px(ITEM_ICON)) if stack.slot.name else None
                if art is not None:
                    picture = tk.Label(line, image=art, bg=line.cget("bg"), bd=0)
                    picture.image = art
                    picture.grid(row=0, column=0, rowspan=2, padx=(0, px(8)))
                    used += px(ITEM_ICON) + px(8)
                amount = self.amount(line, value, points=12, exalted_per_divine=rate)
                amount.grid(row=0, column=3, rowspan=2, sticky="e", padx=(px(8), 0))
                # The amounts stand right in a column of one width, so that the graphs beside them stand in line too.
                line.columnconfigure(3, minsize=px(84))
                used += max(amount.winfo_reqwidth() + px(8), px(84))
                trend = self.trend(stack.slot.name, snapshots, histories)
                if trend is not None:
                    self.trend_chart(line, trend, histories).grid(row=0, column=2, rowspan=2, sticky="e",
                                                                  padx=(px(8), 0))
                    used += px(TREND[0]) + px(8)
                # A long name (Courtesan Mannan's Rune of Cruelty) takes a second line: its last word tells it apart.
                self.label(line, self.item_label(stack.slot), points=11, anchor="w", justify="left",
                           wraplength=inner - used).grid(row=0, column=1, sticky="w")
                detail = f"× {stack.count}"
                if worth.total > 0:
                    detail += f"  ·  {self.share(value, worth.total)}"
                self.label(line, detail, color=muted, points=9, anchor="w").grid(row=1, column=1, sticky="w")
            rest = worth.rows[TOP_ROWS:]
            if rest:
                line = tk.Frame(rows.body, bg=rows.body.cget("bg"))
                line.pack(fill="x", pady=(px(4), 0))
                self.label(line, self.counted(len(rest), f"Rest ({len(rest)} Stapel)", f"Rest ({len(rest)} stacks)",
                                              english_one="Rest (1 stack)"), color=muted, points=10).pack(side="left")
                self.amount(line, sum(value for _, value in rest), color=muted, points=11, weight="normal",
                            exalted_per_divine=rate).pack(side="right")

            falling = [(stack, trend) for stack, _ in rest
                       if (trend := self.trend(stack.slot.name, snapshots, histories)) is not None
                       and trend[3].percent <= FALLING]
            if falling:
                falling.sort(key=lambda each: each[1][3].percent)
                card = self.card(self.body, padx=12, pady=8)
                card.pack(fill="x", padx=px(8), pady=px(4))
                self.label(card.body, self.text("Fällt gerade", "Falling now"), color=muted, points=10).pack(anchor="w")
                for stack, trend in falling[:MOST_FALLING]:
                    line = tk.Frame(card.body, bg=card.body.cget("bg"))
                    line.pack(fill="x", pady=(px(4), 0))
                    self.trend_chart(line, trend, histories).pack(side="right")
                    art = build_icon(line, market_unit_art(stack.slot.name), px(24))
                    if art is not None:
                        picture = tk.Label(line, image=art, bg=line.cget("bg"), bd=0)
                        picture.image = art
                        picture.pack(side="left", padx=(0, px(8)))
                    self.label(line, self.item_label(stack.slot), points=10, anchor="w", justify="left",
                               wraplength=inner - px(24 + 8 + TREND[0] + 8)).pack(side="left")

        tk.Frame(self.body, bg=colors.shell, height=px(4)).pack()
        self.window.update_idletasks()
        old.destroy()
        self.body.pack(fill="both", expand=True)
        x, y, width = self.place_at
        if self.shown:
            self.window.geometry(f"{width}x{self.body.winfo_reqheight()}+{x}+{y}")
        else:
            self.shown = True
            self.show(x, y, width, self.body.winfo_reqheight())
        self.wait_for_prices(loading or charts_loading)

    def redraw(self):
        super().redraw()
        if self.window.winfo_exists():
            self.draw()
