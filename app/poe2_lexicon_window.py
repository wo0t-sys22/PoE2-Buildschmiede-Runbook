"""The Lexicon as its own large window, beside the HUD's pages and never in their place (Fabi, 23.12.2026, L315:
"Großes Lexikon: ja"; for every large window L286: "nur eine größere Variante anbietet, die man als neues Fenster
separat öffnen kann").

The search and the kinds of entries stand above, the entries of one kind on the left, the chosen article on the right.
An article is drawn by the same code as in the HUD (render_lexicon): ArticlePage stands in for the HUD there. What an
article leads to outside the Lexicon, such as an area or the market, opens in the HUD.

The list is one canvas on which only the rows in view exist: a kind has up to 1200 entries.
"""

from __future__ import annotations

import re
import tkinter as tk
from collections import deque
from inspect import getattr_static
from time import monotonic

from poe2_atlas_looks import Painter, SlimScroll, fit, linespace, measure
from poe2_build_art import build_icon
from poe2_build_import_interface_controls import PlanLooks
from poe2_build_import_interface_workspace import chrome_family, plan_palette, schmiedeplan_theme
from poe2_language import display_label
from poe2_lexicon_lists import START_TILES, _gone, _tile_art, entry_note, group_name
from poe2_lexicon_sheet import entry_picture, entry_sign
from poe2_lexicon_ui import FACETS, LexiconBrowser, league_guides, lexicon_entry_visual, render_lexicon
from poe2_market import hit_price, market_unit_art, priced_hits
from poe2_market_view import MarketViewMixin
from poe2_mod_icons import mod_icon, sign_icon
from poe2_overlay_controls import bind_own, brand_title, watch
from poe2_overlay_layout import OverlayLayout, text_share
from poe2_overlay_lookup import (GEM_ATTRIBUTE_BADGES, QUERY_LIMIT, SHORTCUT_TOPICS, asks_for_game_keys,
                                 lookup_alternate_title, lookup_favorite_path, lookup_gem_attributes, lookup_kind,
                                 lookup_tag)
from poe2_overlay_theme_art import mix_color
from poe2_round_art import RoundPill, disc_icon
from poe2_sheet import ART_LIMIT, HeadBar, Hint, KeptPlace, SearchField, Sheet
from poe2_tool_dock import tool_window

SEARCH_DELAY = 160  # ms after the last keystroke
ARROW_DELAY = 110  # ms the arrow keys rest before the article follows
ART_SLICE = .012  # seconds of picture work at a time, so the list stays quick while it scrolls
READER_WIDTH = 1060  # an article's lines grow no longer than this on a wide screen
PAST = 100  # ways back that are kept
# The HUD's start tiles and the maps, which have a book of their own there.
MAPS = ("terms", "map", ("Maps", "Maps", "Maps"), "topics/area-jungle-ruins.webp", "atlas_waystone")
KINDS = (*START_TILES[:-1], MAPS, START_TILES[-1])
PLACES = {kind[:2] for kind in KINDS}


def entry_kind(entry):
    """(group, facet) of the list an entry stands in."""
    target, row = entry.target, entry.target.get("row") or {}
    group, facet = target["group"], target.get("facet") or ""
    if group == "terms":
        if row.get("section") == "maps":
            return "terms", "boss" if row.get("kind") == "boss" else "map"
        if row.get("kind") == "content":
            return "terms", "content"
        return ("league", "") if row.get("id") in league_guides() else ("terms", "")
    if group == "nodes":
        if facet == "skill":
            return "skills", ""
        if facet == "support":
            return "supports", "lineage" if lookup_kind(entry) == "lineage" else ""
        return "passives", facet
    if group == "items":
        return ("currency", "") if facet == "currency" else ("items", facet)
    return "mods", ""


# The article -------------------------------------------------------------------------------------------------------

class PageLayout(OverlayLayout):
    """The letters and spaces of an article outside the HUD, as the HUD's at 100 %, without a place on the screen.
    fonts: those of earlier windows at this scale; Tk keeps every font it was ever given for a window (hold_font)."""
    top_bar = second_monitor = False

    def __init__(self, window, scale, width, fonts, text=100):
        self.window, self.dpi, self.width, self.height = window, 96 * scale, width, 800
        self.fonts, self.scale, self.text_size = fonts, 100, text


class ArticlePage:
    """Stands in for the HUD where an article is drawn. DRAWN are the HUD's own drawing methods: they run on this page,
    so with the window's ground, sizes and opaque cards. Everything else belongs to the HUD and stays there."""

    DRAWN = frozenset("""
        pack_message _ink small_button round_off back_button quiet_colors _button_colors card_shell set_card_shell
        notice_card section_heading_band ui_font title_font patch_badge lookup_row lookup_badge_color style_lookup_badge
        _card_surface _tint_surface _solid_surface _card_border _soft_card_edge _translucent _icon_pixels _set_hud_icon
        _text_width _goal_disc section_color _link_data _market_choice _color_market_choice _select_market_choice _market_league_chip
        _style_market_icon_button _watch_hit_price _fill_hit_prices _show_hit_price link_spans link_at
        open_link_at""".split())
    card_background, guide_section, lookup_category = "opaque", "lookup", "lexicon"
    desktop_mode = content_hidden = notes_open = False
    large_lexicon = True
    welcome_sample = map_report_open = None
    link_skip = ()

    def __init__(self, owner, drawing):
        self.owner, self.drawing, self.app, self.window = owner, drawing, owner.app, owner.window
        self.lexicon, self.lookup_entry, self.lookup_page = owner.browser, None, 0
        self.hit_price_job, self.route_rows, self.shown_rows = None, None, None

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name in type(self).DRAWN:
            drawn = getattr_static(self.drawing, name).__get__(self, type(self))
            self.__dict__[name] = drawn
            return drawn
        return getattr(self.app.current, name)

    @property
    def theme(self):
        return self.owner.theme

    @property
    def hud_bg(self):
        return self.owner.palette.shell

    @property
    def layout(self):
        return self.owner.layout

    @property
    def route_canvas(self):
        return self.owner.reader.canvas

    def hud_hover_actions(self):
        return getattr(self.route_rows, "hover_actions", ())

    def _schedule_targets(self, event=None):
        """The HUD's click areas over the game; a window takes every click itself."""

    _refit_route = _schedule_targets

    # Ways from here -------------------------------------------------------------------------------------------

    def refresh_guide(self):
        self.owner.redraw()

    def update(self, _state=None, *, force=False):
        self.owner.redraw()

    def _remember_lookup(self):
        self.owner.remember()

    def _lookup_back(self):
        self.owner.back()

    def _set_lookup(self, category=None, *, entry=None, **where):
        if category not in (None, "lexicon"):
            self.owner.to_hud(lambda guide: guide._set_lookup(category, entry=entry, **where), search=True)
        elif entry is not None:
            self.owner.open(entry)
        elif self.owner.listed != self.owner.list_key():  # "Passende Affixe": a list, also out of a search
            browser = self.lexicon
            self.owner.show_list(browser.group, browser.facet, browser.base)
        else:
            self.owner.redraw()

    def _pick_lookup(self, entry):
        if entry.category == "lexicon":
            self.owner.open(entry)
        else:
            self.owner.to_hud(lambda guide: guide._pick_lookup(entry), search=True)

    def open_link(self, target):
        entry = self.app.term_tips.build_lexicon_entry(target) if target[0] in ("gem", "term", "node") else None
        if entry is not None:
            self.owner.open(entry)
        else:
            self.owner.to_hud(lambda guide: guide.open_link(target))
        return True

    def open_atlas_tab(self, *place, **where):
        self.owner.to_hud(lambda guide: guide.open_atlas_tab(*place, **where))


# The list ----------------------------------------------------------------------------------------------------------

class _ListPrices(MarketViewMixin):
    """Asks the market store for the rows in view as the HUD does for a page of hits (_fill_hit_prices); a price that
    is still on its way joins its row later."""
    content_hidden, shown_rows, hit_price_job = False, None, None

    def __init__(self, rows):
        self.rows, self.app, self.window = rows, rows.owner.app, rows.owner.window
        self.route_rows = self

    @property
    def market_league(self):
        return self.app.current.market_league

    @property
    def market_league_auto(self):
        return self.app.current.market_league_auto

    def ask(self, rows):
        self.hit_prices = tuple(rows)
        self._fill_hit_prices()

    def _show_hit_price(self, row, quote, snapshot, league, mark):
        row.hit_quote = quote, league
        self.rows.priced(row, hit_price(quote, self.app.language), mark)

    def stop(self):
        if self.hit_price_job is not None:
            self.window.after_cancel(self.hit_price_job)
            self.hit_price_job = None


class Row:
    """An entry in view: what stands on its row and the pictures it keeps alive."""
    hit_quote = hit_pill = None

    def __init__(self, list_, index):
        self.list, self.index, self.entry = list_, index, list_.entries[index]
        self.tag, self.paint, self.picture = f"row{index}", Painter(list_.canvas), None
        self.price = list_.known.get(index)
        owner = list_.owner
        words = (lookup_tag(self.entry, owner.language) if owner.words() else "",
                 lookup_alternate_title(self.entry, owner.language) if owner.words() else "",
                 _gone(self.entry, owner.language), entry_note(self.entry, owner.language))
        self.note = " · ".join(dict.fromkeys(filter(None, words)))
        self.line = ""  # an affix: its English text, which names its sign
        if self.entry.target["group"] in ("affixes", "pools"):
            self.note = " · ".join(filter(None, self.entry.details))
            first = self.entry.target["rows"][0]
            self.line = next(iter(first["stats"] if isinstance(first, dict) else first.stats_en), "") or self.entry.title

    def winfo_exists(self):
        """Asked by the market's code before it brings a price."""
        return self.list.rows.get(self.index) is self


class EntryList(SlimScroll):
    """The entries of a kind, or the hits of a search, one below the other."""

    def __init__(self, parent, owner):
        colors = owner.palette
        super().__init__(parent, colors.shell, owner.px, thumb=mix_color(colors.shell, colors.text, .25))
        self.owner = owner
        canvas = self.canvas
        canvas.delete(self.slot)  # the rows lie on the canvas itself
        canvas.ground = colors.shell
        self.entries, self.rows, self.chosen, self.lit, self.pressed = (), {}, None, None, None
        self.known = {}  # {place in the list: price}, so that it stands there at once when its row comes back
        self.width, self.height = 0, 0
        self.high = owner.px(66)
        self.waiting, self.job = deque(), None
        self.prices = _ListPrices(self)
        self.bind_wheel(canvas)
        canvas.bind("<Motion>", self._point)
        canvas.bind("<Leave>", lambda _event: self._light(None))
        canvas.bind("<ButtonPress-1>", lambda event: setattr(self, "pressed", self.index_at(event.y)))
        canvas.bind("<ButtonRelease-1>", self._release)
        canvas.bind("<Destroy>", lambda _event: self.stop())

    def _fit(self, event):
        self.show(event.width, event.height)

    def show(self, width, height):
        """Takes the size of the list; tests call it without a window on the screen."""
        wide, self.width, self.height = width != self.width, width, height
        if wide:
            self._clear()
            self.measure()
        self.fill()

    def _show(self, first, last):
        super()._show(first, last)
        self.fill()

    def _scroll(self, event):
        first, last = self.shown
        if first <= 0 and last >= 1:
            return None
        self.canvas.yview_scroll(-4 if event.num == 4 or (event.num != 5 and event.delta > 0) else 4, "units")
        return "break"

    def set(self, entries):
        """Shows other entries from the first one on."""
        self.entries = tuple(entries)
        self.chosen = self.lit = None
        self.known.clear()
        self._clear()
        self.measure()
        self.canvas.yview_moveto(0)
        self.fill()

    def measure(self):
        self.canvas.configure(scrollregion=(0, 0, max(1, self.width), max(1, len(self.entries) * self.step)))

    @property
    def step(self):
        return self.high + self.px(6)

    def _clear(self):
        self.stop()
        self.rows.clear()
        self.canvas.delete("all")

    def fill(self):
        """Gives every entry in view its row."""
        if self.width <= 1 or self.height <= 1:
            return
        first = max(0, int(self.canvas.canvasy(0)) // self.step)
        last = min(len(self.entries), int(self.canvas.canvasy(self.height)) // self.step + 1)
        for index in [index for index in self.rows if not first <= index < last]:
            self.canvas.delete(self.rows.pop(index).tag)
        fresh = [index for index in range(first, last) if index not in self.rows]
        for index in fresh:
            self.rows[index] = Row(self, index)
            self.draw(self.rows[index])
        if fresh:
            self.owner.run("prices", 40, self.ask_prices)
        self._paint_art()

    def ask_prices(self):
        guide = self.owner.app.current
        if guide is None or not guide.lookup_category_available("market"):
            return
        wanted = []
        for row in self.rows.values():
            hit = priced_hits([row.entry])[0]
            if hit.price:
                wanted.append((row, *hit.price))
        self.prices.ask(wanted)

    def priced(self, row, amounts, mark):
        row.price = self.known[row.index] = amounts, mark
        self.draw(row)

    def draw(self, row):
        """The row's ground, picture, name, line below and price."""
        canvas, owner, px, paint, tag = self.canvas, self.owner, self.px, row.paint, row.tag
        colors, entry = owner.palette, row.entry
        canvas.delete(tag)
        paint.keep.clear()
        top, right = row.index * self.step, self.width - px(10)
        middle = top + self.high / 2
        fill = (colors.tones["selected"][0] if row.index == self.chosen else
                mix_color(colors.card, colors.text, .06) if row.index == self.lit else colors.card)
        row.fill = fill
        paint.box(0, top, right, top + self.high, px(14), fill, over=colors.shell, tags=(tag,))
        size, left = px(46), px(16)
        if self.pictured(entry):
            row.spot = px(10) + size / 2, middle
            left = px(10) + size + px(12)
            if row.picture is None or row.line:
                paint.disc(*row.spot, size, mix_color(colors.card, "#000000", .3), over=fill, tags=(tag,))
            if row.picture is not None:
                paint.image(row.picture, *row.spot, tags=(tag,))
            else:
                self.waiting.append(row)
        end = right - px(12)
        if row.price:
            end = self.draw_price(row, end, middle, fill) - px(10)
        for attribute in reversed(lookup_gem_attributes(entry)):
            word, ink = GEM_ATTRIBUTE_BADGES[attribute]
            font = owner.font(10, "bold")
            width = measure(canvas, font, word) + 2 * px(8)
            paint.box(end - width, middle - px(11), end, middle + px(11), px(11), mix_color(fill, ink, .16), over=fill,
                      tags=(tag,))
            canvas.create_text(round(end - width / 2), round(middle), text=word, font=font, fill=ink, tags=(tag,))
            end -= width + px(5)
        room, name, note = max(px(60), end - left), owner.font(12, "bold"), owner.font(10)
        title = " ".join(entry.title.split())
        row.shown = fit(canvas, name, title, room), fit(canvas, note, row.note, room) if row.note else ""
        row.cut = "\n".join(whole for whole, shown in zip((title, row.note), row.shown) if whole != shown)
        high, low = linespace(canvas, name), linespace(canvas, note) if row.note else 0
        y = middle - (high + low) / 2
        canvas.create_text(round(left), round(y + high / 2), text=row.shown[0], anchor="w", font=name, fill=colors.text,
                           tags=(tag,))
        if row.note:
            canvas.create_text(round(left), round(y + high + low / 2), text=row.shown[1], anchor="w", font=note,
                               fill=colors.muted, tags=(tag,))

    def draw_price(self, row, right, middle, over):
        """The market price as a pill that ends at right; returns its left edge."""
        canvas, owner, px, paint, tags = self.canvas, self.owner, self.px, row.paint, (row.tag,)
        amounts, mark = row.price
        font, coin, ink = owner.font(11, "bold"), px(20), owner.palette.text
        parts = [(mark, None)] if mark else []
        for number, unit in amounts:
            parts += ([("=", None)] if len(parts) > bool(mark) else []) + [(number, unit)]
        width = sum(measure(canvas, font, text) + (px(4) + coin if unit else 0) for text, unit in parts)
        width += px(7) * (len(parts) - 1) + 2 * px(12)
        x, high = right - width, px(34)
        paint.box(x, middle - high / 2, right, middle + high / 2, high / 2, mix_color(over, owner.palette.text, .08),
                  over=over, tags=tags)
        left, x = x, x + px(12)
        for text, unit in parts:
            canvas.create_text(round(x), round(middle), text=text, anchor="w", font=font, fill=ink, tags=tags)
            x += measure(canvas, font, text)
            if unit:
                art = build_icon(canvas, market_unit_art(unit), coin, limit=ART_LIMIT)
                paint.image(art, x + px(4) + coin / 2, middle, tags=tags)
                x += px(4) + coin
            x += px(7)
        return left

    @staticmethod
    def pictured(entry):
        """A term without a picture has no disc: the same sign on every row says nothing."""
        return bool(entry.target["group"] != "terms" or lexicon_entry_visual(entry)[1] or entry_picture(entry))

    def _paint_art(self):
        """The pictures still missing, a few at a time."""
        if self.job is not None:
            self.canvas.after_cancel(self.job)
            self.job = None
        until, size = monotonic() + ART_SLICE, self.px(46)
        colors = self.owner.palette
        while self.waiting:
            row = self.waiting.popleft()
            if row.picture is not None or not row.winfo_exists():
                continue
            picture, ref = entry_picture(row.entry), lexicon_entry_visual(row.entry)[1]
            image = (mod_icon(self.canvas, row.line, self.px(24)) if row.line else
                     picture(self.canvas, size) if picture else None)
            if image is None:
                sign = entry_sign(row.entry)
                image = disc_icon(self.canvas, size, art=ref or None, glyph=sign, color=colors.text,
                                  ground=mix_color(colors.card, "#000000", .3), fill_share=.84 if ref else .5)
            row.picture = image
            row.paint.image(image, *row.spot, tags=(row.tag,))
            if monotonic() > until and self.waiting:
                self.job = self.canvas.after(1, self._paint_art)
                return

    def stop(self):
        if self.job is not None:
            self.canvas.after_cancel(self.job)
            self.job = None
        self.waiting.clear()
        self.prices.stop()

    # Pointer and choice ---------------------------------------------------------------------------------------

    def index_at(self, y):
        index, rest = divmod(int(self.canvas.canvasy(y)), self.step)
        return index if 0 <= index < len(self.entries) and rest < self.high else None

    def _point(self, event):
        index = self.index_at(event.y)
        self._light(index)
        row = self.rows.get(index)
        if row is not None and row.cut:
            self.owner.hint.later((self, index), "", row.cut, event.x_root, event.y_root)
        else:
            self.owner.hint.hide()

    def _light(self, index):
        if index is None:
            self.owner.hint.hide()
        if index != self.lit:
            before, self.lit = self.lit, index
            self._again(before, index)
            self.canvas.configure(cursor="hand2" if index is not None else "")

    def _again(self, *indexes):
        for index in indexes:
            if index in self.rows:
                self.draw(self.rows[index])
        self._paint_art()

    def _release(self, event):
        index, pressed = self.index_at(event.y), self.pressed
        self.pressed = None
        if index is not None and index == pressed:
            self.owner.hint.hide()
            self.owner.open(self.entries[index])

    def mark(self, index, *, reveal=False):
        """The entry of the article, blue; reveal scrolls just as far as it needs to be seen whole."""
        before, self.chosen = self.chosen, index
        if before != index:
            self._again(before, index)
        if reveal and index is not None and self.height > 1:
            top, first, whole = index * self.step, self.canvas.canvasy(0), max(1, len(self.entries) * self.step)
            if top < first:
                self.canvas.yview_moveto(top / whole)
            elif top + self.high > first + self.height:
                self.canvas.yview_moveto((top + self.high - self.height) / whole)

    def said(self):
        """[(name, line below, price)] of the rows in view, for tests and checks."""
        return [(*row.shown, row.price and row.price[0]) for _index, row in sorted(self.rows.items())]


class Reader(SlimScroll):
    """The article's column: its lines grow no longer than READER_WIDTH."""

    def _fit(self, event):
        self.canvas.itemconfigure(self.slot, width=max(1, min(event.width - self.px(12), self.px(READER_WIDTH))))


# The window --------------------------------------------------------------------------------------------------------

class LexiconWindow(KeptPlace):
    """app: the Runbook. drawing: the class of its HUD, whose methods draw an article. entry: the article it opens
    with; place, (group, facet, base) of a list, where there is none."""
    place_key = "lexicon_window"
    first_size = (1500, 950)

    def __init__(self, app, drawing, entry=None, place=None):
        self.app, self.drawing = app, drawing
        self.load_place()
        self.browser = LexiconBrowser(group="league")
        kind = self.saved.get("kind")
        if kind in [list(place) for place in PLACES]:
            self.browser.group, self.browser.facet = kind
        self.entry, self.chosen, self.past = None, {}, []  # chosen: the article each list was left with
        self.entries, self.listed, self.frame = (), None, None
        self.jobs, self.setting = {}, False
        self.window = tool_window(app)
        self.query = tk.StringVar(self.window)
        self.hint = Hint(self)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.page = ArticlePage(self, drawing)
        self.dress()
        self.place()
        self.build()
        self.show(entry, place)
        self.window.bind("<Escape>", self.escape)
        for sequence in ("<Control-f>", "<Control-F>"):
            self.window.bind(sequence, lambda _event: self.search.focus_set())
        for sequence, way in (("<Down>", 1), ("<Up>", -1)):
            self.window.bind(sequence, lambda _event, way=way: self.step(way))
        for sequence, way in (("<Next>", 1), ("<Prior>", -1)):
            self.window.bind(sequence, lambda _event, way=way: self.reader.canvas.yview_scroll(way, "pages"))
        self.window.bind("<Alt-Left>", lambda _event: self.back())
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.window.bind(sequence, self.wheel)
        bind_own(self.window, "<Configure>", lambda: self.run("place", 600, self.remember_place))
        # Also when the window goes without close(), with the Runbook: a job left behind would call a deleted command.
        bind_own(self.window, "<Destroy>", self.stop)
        bind_own(self.window, "<Destroy>", self.hint.hide)
        self.window.lift()
        self.looks.dress(self.window, caption=self.palette.bar)

    # Helpers --------------------------------------------------------------------------------------------------

    def text(self, de, en, hybrid=None):
        if self.language == "en":
            return en
        return hybrid if self.language == "hybrid" and hybrid is not None else de

    def font(self, size=10, weight="normal"):
        return self.family, self.looks.pt(size), weight

    def words(self):
        return self.query.get().strip()[:QUERY_LIMIT]

    def run(self, name, delay, work):
        """Runs work after a pause, in place of what waits under that name; the window's end calls all of it off."""
        self.stop(name)

        def begin():
            self.jobs.pop(name, None)
            work()

        self.jobs[name] = self.window.after(delay, begin)

    def stop(self, *names):
        for name in names or tuple(self.jobs):
            if name in self.jobs:
                self.window.after_cancel(self.jobs.pop(name))
        if not names and self.page.hit_price_job is not None:
            self.window.after_cancel(self.page.hit_price_job)
            self.page.hit_price_job = None

    def to_hud(self, work, *, search=False):
        """What stands outside the Lexicon opens in the HUD, which comes in front."""
        self.app.show_in_hud(work, search=search)

    # The list ---------------------------------------------------------------------------------------------------

    def list_key(self):
        browser = self.browser
        return browser.group, browser.facet, id(browser.base) if browser.base else None, self.words()

    def show(self, entry=None, place=None):
        """The HUD's button, again while the window is open: an article with its list, or a list."""
        if entry is not None:
            self.show_list(*entry_kind(entry), entry=entry)
        elif place is not None and place[0] != "all":
            if self.listed is not None:  # "Back" leads to what the open window showed before
                self.remember()
            self.show_list(*place)
        elif self.listed is None:
            self.show_list(self.browser.group, self.browser.facet)

    def show_list(self, group=None, facet=None, base=None, *, entry=None, keep=False):
        """The entries of a kind (group None: the browser's own, which an article may have set) and the article it was
        left with; keep leaves the article."""
        browser = self.browser
        if group is not None:
            browser.group, browser.facet, browser.base = group, facet or "", base
            self.stop("search")
            self.put_query("")
        words = browser.query = self.words()
        if words:  # a search looks through the whole Lexicon
            group, facet, base = browser.group, browser.facet, browser.base
            browser.group, browser.facet, browser.base = "all", "", None
            entries = browser.matches(self.language, self.app.website_lexicon())
            browser.group, browser.facet, browser.base = group, facet, base
        else:
            entries = browser.matches(self.language, self.app.website_lexicon())
            if browser.facet == "waystone":  # by tier: by name the tenth would follow the first
                entries = sorted(entries, key=lambda each: [int(number) for number in re.findall(r"\d+", each.title)])
        browser.query = ""
        self.entries, self.listed = list(entries), self.list_key()
        self.list.set(self.entries)
        self.kinds.draw()
        self.list_notice()
        if keep:
            self.list.mark(self.place_of(self.entry), reveal=True)
            return
        wanted = entry or (None if words else self.chosen.get((browser.group, browser.facet)))
        place = self.place_of(wanted)
        chosen = self.entries[place] if place is not None else entry or next(iter(self.entries), None)
        if chosen is not None:
            self.draw_entry(chosen, reveal=True)

    def place_of(self, entry):
        """Where an entry stands in the list, also one built anew or in another language."""
        if entry is None:
            return None
        path = lookup_favorite_path(entry)
        return next((index for index, each in enumerate(self.entries)
                     if each is entry or lookup_favorite_path(each) == path), None)

    def list_notice(self):
        if self.entries:
            self.notice.place_forget()
        else:
            self.notice.configure(text=self.text("Keine Treffer", "No results"))
            self.notice.place(relx=.5, y=self.px(60), anchor="n")
        if asks_for_game_keys(self.words(), not self.entries):  # no part of the Lexicon, but looked for here as well
            self.keys_link.grid(row=0, column=0, sticky="w", pady=(0, self.px(10)))
        else:
            self.keys_link.grid_remove()

    def step(self, way):
        """The arrow keys walk through the list; the article follows once they rest."""
        if not self.entries:
            return "break"
        here = self.list.chosen
        index = min(len(self.entries) - 1, max(0, 0 if here is None else here + way))
        self.list.mark(index, reveal=True)
        self.run("step", ARROW_DELAY, lambda: self.draw_entry(self.entries[index]))
        return "break"

    # The article ------------------------------------------------------------------------------------------------

    def state(self):
        browser = self.browser
        return browser.group, browser.facet, browser.base, self.words(), self.entry

    def remember(self):
        state = self.state()
        if not self.past or self.past[-1] != state:
            self.past = [*self.past[-PAST:], state]
            self.back_mark.draw()

    def back(self):
        """To the article, and the list, before the last click."""
        if self.past:
            group, facet, base, words, entry = self.past.pop()
            if (group, facet, base, words) != self.state()[:4]:
                self.browser.group, self.browser.facet, self.browser.base = group, facet, base
                self.put_query(words)
                self.show_list(keep=True)
            if entry is not None:
                self.draw_entry(entry, reveal=True)
            self.back_mark.draw()
        return "break"

    def open(self, entry):
        """An entry someone clicked: in the list or in an article."""
        if entry is not self.entry:
            self.remember()
            self.draw_entry(entry)

    def draw_entry(self, entry, *, reveal=False):
        self.stop("step")
        self.entry = entry
        place = self.place_of(entry)
        if place is not None and not self.words():
            self.chosen[self.browser.group, self.browser.facet] = entry
        self.list.mark(place, reveal=reveal)
        self.browser.variant_page = 0
        self.redraw(top=True)

    def redraw(self, *, top=False):
        """The article anew, in one go: the old one leaves once the new one is there."""
        page, before = self.page, self.frame
        if self.entry is None:
            return
        if page.hit_price_job is not None:
            self.window.after_cancel(page.hit_price_job)
            page.hit_price_job = None
        spot = self.reader.canvas.yview()[0]
        frame = self.frame = tk.Frame(self.reader.body, bg=self.palette.shell)
        page.route_rows = page.shown_rows = frame
        page.lookup_entry = self.entry
        self.layout.width = min(self.px(READER_WIDTH), max(self.px(300), self.reader.canvas.winfo_width()))
        render_lexicon(page, frame, entry=self.entry)
        if before is not None:
            before.destroy()
        frame.pack(fill="x")
        self.reader.canvas.yview_moveto(0 if top else spot)

    def wheel(self, event):
        """The wheel over any part of an article scrolls it."""
        if str(event.widget).startswith(str(self.reader.canvas)):
            return self.reader._scroll(event)
        return None

    # Search -----------------------------------------------------------------------------------------------------

    def put_query(self, words):
        self.setting = True
        self.query.set(words)
        self.typed()
        self.setting = False

    def typed(self, *_):
        if not self.setting:
            self.run("search", SEARCH_DELAY, self.searched)

    def searched(self):
        self.stop("search")
        if self.listed != self.list_key():
            self.show_list()

    def clear_search(self):
        self.query.set("")
        self.searched()

    def escape(self, _event=None):
        self.clear_search() if self.words() else self.close()
        return "break"

    # Layout -----------------------------------------------------------------------------------------------------

    def style_key(self):
        return self.app.language, repr(self.app.theme), chrome_family(self.app), chrome_family(self.app, heading=True), \
            text_share(self.app)

    def dress(self):
        """Language, colours and fonts of the Runbook as they are now."""
        app = self.app
        self.styled = self.style_key()
        self.language = app.language
        self.theme, self.palette = schmiedeplan_theme(app.theme), plan_palette(app.theme)
        self.family = chrome_family(app)
        scale = max(1.0, self.window.winfo_fpixels("1i") / 96)
        self.looks = PlanLooks.of(self.window, self.palette, self.family, scale,
                                  heading_family=chrome_family(app, heading=True), native=getattr(app, "native", None),
                                  zoom=text_share(app))
        self.px = self.looks.px
        text = round(100 * text_share(app))
        fonts = vars(app).setdefault("lexicon_window_fonts", {}).setdefault((scale, text), {})
        self.layout = PageLayout(self.window, scale, self.px(900), fonts, text)
        self.window.title(brand_title(self.text("Lexikon", "Lexicon")))
        self.window.configure(bg=self.palette.shell)

    def restyle(self):
        """Follows another language, theme or font; the list, the article and the search stay."""
        if not self.window.winfo_exists() or self.styled == self.style_key():
            return
        self.hint.hide()
        self.stop()
        self.content.destroy()
        self.frame, self.past = None, []
        self.dress()
        self.build()
        self.show_list(keep=True)
        place = self.place_of(self.entry)
        if place is not None:  # its texts in the language of now
            self.entry = self.entries[place]
        self.redraw()
        self.looks.dress(self.window, caption=self.palette.bar)

    def build(self):
        colors, px = self.palette, self.px
        content = self.content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        bar = self.bar = HeadBar(content, self, self.text("Lexikon", "Lexicon"), alone=True)
        self.brand, self.close_mark = bar.brand, bar.close_mark

        head = tk.Frame(content, bg=colors.shell, padx=px(24))
        head.pack(fill="x", pady=(px(16), px(12)))
        line = tk.Frame(head, bg=colors.shell)
        line.pack(fill="x", pady=(0, px(12)))
        self.back_mark = Sheet(line, self, self._draw_back, colors.shell)
        self.back_mark.configure(width=px(42))
        self.back_mark.pack(side="left", padx=(0, px(10)))
        self.build_search(line)
        self.kinds = Sheet(head, self, self._draw_kinds, colors.shell)
        self.kinds.pack(fill="x")

        stage = self.stage = tk.Frame(content, bg=colors.shell, padx=px(24))
        stage.pack(fill="both", expand=True, pady=(0, px(20)))
        stage.grid_propagate(False)  # its columns ask for one pixel: Tk would not lay them out anew at another width
        stage.rowconfigure(1, weight=1)
        stage.columnconfigure(1, weight=1)
        stage.bind("<Configure>", lambda event: self.fit_stage(event.width))
        self.list = EntryList(stage, self)
        self.list.frame.grid(row=1, column=0, sticky="nsew")
        self.notice = tk.Label(self.list.canvas, bg=colors.shell, fg=colors.muted, font=self.font(13, "bold"), bd=0)
        self.keys_link = RoundPill(self.page, stage, display_label(SHORTCUT_TOPICS["game"][0], self.language),
                                   lambda: self.page._set_lookup("shortcuts", subcategory="game"), points=11)
        self.reader = Reader(stage, colors.shell, px, thumb=mix_color(colors.shell, colors.text, .25))
        self.reader.frame.grid(row=0, column=1, rowspan=2, sticky="nsew", padx=(px(14), 0))
        self.fit_stage(px(1450))

    def fit_stage(self, width):
        self.stage.columnconfigure(0, minsize=max(self.px(360), min(self.px(500), round(width * .34))))

    def build_search(self, line):
        entry = self.search = SearchField(line, self.looks, self.text("Lexikon durchsuchen", "Search the lexicon"),
                                          variable=self.query, on_clear=self.clear_search)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Return>", lambda _event: self.searched())
        self.put_query(self.query.get())
        watch(entry, self.query, self.typed)

    def _draw_back(self, sheet, width):
        px, colors, size = self.px, self.palette, self.px(42)
        usable = bool(self.past)
        sheet.paint.disc(width / 2, size / 2, size, colors.field if usable else colors.card, tags=("back",))
        sheet.paint.image(sign_icon(sheet, "back", px(20), colors.text if usable else colors.disabled), width / 2,
                          size / 2, tags=("back",))
        if usable:
            sheet.click("back", self.back)
            sheet.tips["back"] = "", self.text("Zurück", "Back")
        return size

    def _draw_kinds(self, sheet, width):
        """The kinds as pills with their picture, the chosen one blue, and what narrows a kind below them."""
        browser, language, searching = self.browser, self.language, bool(self.words())
        here = browser.group, browser.facet
        chosen = None if searching else here if here in PLACES else (browser.group, "")
        chips = [{"text": display_label(labels, language), "art": _tile_art(art, language), "sign": "" if art else icon,
                  "tone": "blue" if (group, facet) == chosen else "plain",
                  "command": lambda group=group, facet=facet: self.pick_kind(group, facet)}
                 for group, facet, labels, art, icon in KINDS]
        y = sheet.chips(0, width, 0, chips, size=11, height=36)
        if searching:
            return y
        less = []
        if browser.base:
            name = (browser.base.get("de") if language == "de" else None) or browser.base["name"]
            less.append({"text": f"{name}  ×", "tone": "blue", "command": lambda: self.pick_kind("mods", "")})
        if browser.group == "passives" or here not in PLACES or not browser.facet:  # "Bosse" narrows to nothing further
            less += [{"text": group_name(browser.group, facet, language), "tone": "blue" if facet == browser.facet else "plain",
                      "command": lambda facet=facet: self.pick_facet(facet)}
                     for facet in FACETS.get(browser.group, ()) if (browser.group, facet) not in PLACES]
        return sheet.chips(0, width, y + self.px(10), less, size=10, height=30) if less else y

    def pick_kind(self, group, facet):
        self.remember()
        self.show_list(group, facet)
        self.remember_place()

    def pick_facet(self, facet):
        """A chosen facet again shows all of its kind."""
        browser = self.browser
        self.remember()
        self.show_list(browser.group, "" if facet == browser.facet else facet, browser.base)

    # Place on the screen ----------------------------------------------------------------------------------------

    def kept_choices(self):
        here = [self.browser.group, self.browser.facet]
        return {"kind": here} if tuple(here) in PLACES else {}

    def close(self):
        self.stop()
        self.hint.hide()
        self.remember_place()
        self.window.destroy()
        if getattr(self.app, "lexicon_window", None) is self:
            self.app.lexicon_window = None
