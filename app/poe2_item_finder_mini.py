"""The Item-Finder in small over the list of a price check: what is checked there as a Weighted Sum, ready for the Trade site,
and with "Item-Finder öffnen" the same search in the large window (Fabi, 28.12.2026: "stattdessen machen wir das Fenster als
Mini Vorschau des Item Finders mit seinem Design und Funktionen und dann eben den Button Item Finder öffnen wer mehr will").

Rows, columns, prices and clicks are those of the large window (FinderView, FinderDesk), here are the card around them, its
smaller measures and how it lies over the price check. Fabi's draft of 28.12.2026, measured at 100 %.
"""

from dataclasses import dataclass, field
from functools import partial
import tkinter as tk

from poe2_item_actions import less_is_better, market_corruption_scope, trade_league_name
from poe2_item_finder import PREFIX, SIDES, SUFFIX, TOTAL_RESISTANCE, UNITS, Search, finder_data, number_text
from poe2_item_finder_board import WHEEL, Board
from poe2_item_finder_desk import FinderDesk, heavy_writing
from poe2_item_finder_own import Own, own_search
from poe2_item_finder_view import FinderView
from poe2_overlay_controls import bind_own
from poe2_overlay_theme_art import mix_color
from poe2_weighted_ui import NAME

BASE = "Nur diese Basis", "Nur diese Base", "Only this base"
BASE_ON = ("Nur {}. Klick: jede Basis zeigen.", "Nur {}. Klick: jede Base zeigen.", "{} only. Click: show every base.")
BASE_OFF = ("Jede Basis dieser Art. Klick: nur {}.", "Jede Base dieser Art. Klick: nur {}.",
            "Any base of this kind. Click: {} only.")
INFO = ("Findet Items, die insgesamt etwa so stark sind wie deins.\nMelde dich auf der Trade-Seite an. „Sum“ unter einem Angebot "
        "zeigt dort die Besten zuerst.",
        "Finds items about as strong as yours overall.\nSign in on the Trade site. “Sum” below a listing shows the best first "
        "there.")
LARGE = "Item-Finder öffnen", "Item-Finder öffnen", "Open Item Finder"
LARGE_TIP = ("Dieselbe Suche im großen Fenster: mit allen Basen, Vorlagen, „Ohne“ und Snipe Mode.",
             "Dieselbe Suche im großen Fenster: mit allen Bases, Vorlagen, „Ohne“ und Snipe Mode.",
             "The same search in the large window: with all bases, templates, “Without” and Snipe Mode.")
UNCORRUPTED = ("Ohne Verderbte, wie in deiner Liste.", "Ohne Corrupted, wie in deiner Liste.", "No corrupted ones, as in your list.")
# What narrows the list and the finder does not know, by its chip there (DetailMixin._chip_specs).
LEFT_BEHIND = {"sockets", "item_level", "twice_corrupted", "sanctified", "fractured_item", "rarity", "status", "listed",
               "required_level", "quality"}
CARD_WIDTH, ROW_STEP = 536, 44  # the width the names need at 100 %, and what each row takes
NARROW = .8  # a window dragged narrower than that writes smaller, down to this share
AROUND_ROWS = 248  # head, chips, names of the columns, price and buttons, without any air between them
LEAST_ROWS, MOST_ROWS = 4, 5  # the card's size is made for so many; more of them scroll


def card_height(rows):
    return rows * ROW_STEP + AROUND_ROWS


@dataclass
class Kept:
    """What the card shows of the open item, also while it is closed.

    dropped: {side: modifiers a change of the base took away}. numbers: {"share" or a total: its last number}, so a chip
    that is switched off stays in its place. turned: (search, dropped, the search after it) of the last click on the base."""
    own: Own
    search: Search
    price: tuple
    since: tuple  # the list's checks, numbers and base it was made from
    dropped: dict = field(default_factory=dict)
    numbers: dict = field(default_factory=dict)
    turned: tuple | None = None
    rows: int = LEAST_ROWS

    def __post_init__(self):
        lines = [len(picks) + (len(picks) > len(self.search.musts(side)))
                 for side in SIDES for picks in (self.search.picks(side),)]
        self.rows = max(LEAST_ROWS, min(MOST_ROWS, max(lines)))


class Place:
    """A part of the card, for the price check's tooltip: it asks a widget only where it stands."""

    def __init__(self, board, box):
        self.board, self.box = board, tuple(map(round, box))

    def winfo_exists(self):
        return self.board.winfo_exists()

    def winfo_rootx(self):
        return self.board.winfo_rootx() + self.box[0]

    def winfo_rooty(self):
        return self.board.winfo_rooty() + self.box[1]

    def winfo_width(self):
        return self.box[2] - self.box[0]

    def winfo_height(self):
        return self.box[3] - self.box[1]


class PartTips:
    """The price check's own tooltip at the part below the pointer: Board and the fields ask it as they ask the large
    window's. From the rows on it stands above the part, so that what comes next stays in sight."""
    shown = None

    def __init__(self, finder):
        self.finder = finder

    @property
    def window(self):
        tip = self.finder.dialog.tip
        return tip if self.shown is not None and tip is not None and tip.winfo_exists() and tip.winfo_ismapped() else None

    def _place(self, key):
        """(what it belongs to, what it stands on instead or None)."""
        finder, board = self.finder, self.finder.board
        if (spot := board.find_spot(key)) is not None:
            box = spot.box
        else:
            entry = board.nametowidget(key)
            box = entry.winfo_x(), entry.winfo_y(), entry.winfo_x() + entry.winfo_width(), entry.winfo_y() + entry.winfo_height()
        left, top, right, bottom = box
        above = Place(board, (left, top - finder.u(6), right, bottom)) if top >= finder.rows_top else None
        return Place(board, box), above

    def later(self, key, title, text, _x, _y, *_card):
        part, above = self._place(key)
        self.shown = key
        self.finder.dialog._tip_later(part, (title, text), above)

    def show(self, title, text, _x, _y, *_card):
        part, above = self._place(self.shown)
        self.finder.dialog._show_tip(part, (title, text), above)

    def hide(self):
        if self.shown is not None:
            self.shown = None
            self.finder.dialog._hide_tip()


class MiniFinder(FinderDesk, FinderView):
    """dialog: the price check. The card fills the page from below its item to the foot, nothing of the page moves."""
    ROW_SIGN, SIGN_SIZE, ROW_TEXT = 21, 20, 40
    HEAD_WORDS, HEAD_NOTE = 17, False
    ADD_HIGH, ADD_PAD = 30, 13
    CHIP_HIGH, CHIP_GAP, CHIP_NUMBER, CHIP_CROSS = 30, 5, 0, 27
    CHIP_BEFORE, CROSS_SIGN = 0, 12
    COIN_ART, COIN_WORDS = 28, (14.5, 14, 13)
    GO_WORDS, GO_SIGN = (16, 15, 14), 18

    def __init__(self, dialog, kept):
        self.dialog, self.kept = dialog, kept
        self.app, self.window, self.language = dialog.app, dialog.window, dialog.language
        self.data, self.own = kept.search.data, kept.own
        self.palette = dialog.colors._replace(shell=dialog.shell, card=dialog.panel, field=dialog.field)
        self.family, self.px, self.inks = dialog.family, dialog.px, {}
        self.heavy, self.colors = heavy_writing(self.window, self.family), self.shades()
        self.slim, self.choosing = True, False
        self.spot, self.scale, self.air, self.rows_top = None, 1, 0, 0
        self.set_out(self.window)
        self.hint = PartTips(self)
        self.frame = tk.Frame(dialog.viewport, bg=dialog.shell)
        self.board = Board(self.frame, self, dialog.shell)
        self.board.pack(fill="both", expand=True)
        self.build_fields()
        # They tell when the window or the place below the item changes: the card has no part in that itself.
        self.probes = [tk.Frame(dialog.viewport, bg=dialog.shell) for _ in range(2)]
        self.probes[0].place(x=0, y=0, width=1, relheight=1)
        self.probes[1].place(in_=dialog.chip_row, x=0, y=0, relwidth=1, height=1)
        for probe in self.probes:
            probe.lower()
            probe.bind("<Configure>", lambda _event: self.run("fit", 1, self.fit))
        bind_own(self.frame, "<Destroy>", self.stop)
        self.search, self.lost = kept.search, self.gone(kept.search)
        self.show_price()
        self.load_rates()
        self.fit()

    def drop(self):
        """Takes the card away; what it shows stays in `kept`."""
        self.end_edit()
        self.stop()
        self.hint.hide()
        self.kept.search = self.search
        for probe in self.probes:
            probe.destroy()
        self.frame.destroy()

    # Size and place ---------------------------------------------------------------------------------------------------------

    def u(self, value):
        return value * self.scale

    def stand(self):
        """{x, y, width, height} from the first row below the item to the foot. The row is measured on the page itself:
        while the card is laid out behind it, the page may still be scrolled down."""
        dialog, row = self.dialog, self.dialog.chip_row
        x, y, width = dialog.canvas.winfo_x(), dialog.canvas.winfo_y(), max(1, row.winfo_width())
        while row is not dialog.body:
            x, y, row = x + row.winfo_x(), y + row.winfo_y(), row.master
        return {"x": x, "y": y, "width": width, "height": max(1, dialog.viewport.winfo_height() - y)}

    def fit(self):
        """The card in its place, and how large it writes: as the options say as far as it fits, else as at 100 % and the rows
        scroll. It is the same for every number of rows, so a modifier more makes nothing smaller."""
        if (spot := self.stand()) == self.spot:
            return
        self.spot = spot
        self.frame.place(**spot)
        width, height, dots = spot["width"], spot["height"], self.dialog.plain_px(1000) / 1000
        wanted = dots * self.dialog.writing
        plain = min(dots, wanted)
        scale = min(wanted, max(plain, height / card_height(self.kept.rows)), max(NARROW * plain, width / CARD_WIDTH))
        # A window dragged very low: two rows at least.
        scale = min(scale, max(dots / 2, height / card_height(2)))
        if scale != self.scale:
            self.scale, self.inks = scale, {}
        self.air = max(0, min(1, (height / scale - card_height(self.kept.rows) - 10) / 40))
        self.draw()

    # The state --------------------------------------------------------------------------------------------------------------

    def gone(self, search):
        """{side: what is not in the search}: lines of the item no modifier stands for, and what its base does not have."""
        dropped = {side: tuple(mod for mod in self.kept.dropped.get(side, ()) if not self.data.side(search.pool, mod))
                   for side in SIDES}
        return {side: (*self.own.lost[side], *dropped[side]) for side in SIDES}

    def lost_text(self, gone):
        names = ", ".join(self.data.mod_name(name, self.language) if name in self.data.mods else name for name in gone)
        return self.say(f"Diese Suche geht ohne: {names}.", f"This search goes without: {names}.")

    def lost_words(self, count):
        return super().lost_words(count)[0], self.say(f"{count} {'fehlt' if count == 1 else 'fehlen'}", f"{count} missing")

    def change(self, search, _lost=None):
        super().change(search, self.gone(search))

    def toggle_base(self):
        """On the item's base alone or on any of its kind. A second click takes the first one back whole: modifiers only that
        base has come back with it."""
        kept, now = self.kept, (self.search, self.kept.dropped)
        if kept.turned and kept.turned[2] == self.search:
            search, kept.dropped, _after = kept.turned
        else:
            search = self.own.with_base(self.search, not self.search.exact_base)
            dropped = {side: list(mods) for side, mods in kept.dropped.items()}
            for side, mods in self.by_side(self.search, search.gone_since(self.search)).items():
                dropped.setdefault(side, []).extend(mods)
            kept.dropped = dropped
        kept.turned, self.held = (*now, search), {}
        for side in SIDES:
            self.scrolled.pop(side, None)
        self.change(search)

    def switch_on(self, key):
        """A chip that was switched off counts again, with the number it had."""
        number = self.kept.numbers[key]
        self.change(self.search.with_share(number) if key == "share" else self.search.set_total(key, number))

    def offers(self):
        """The item's own modifiers that are not checked first. The single resistances stay in their places as long as the
        total counts them."""
        found, own = super().offers(), [mod for mod, _value in self.search.mine if not self.counted(mod)]
        first = [mod for mod in own if mod in found]
        return (*first, *(mod for mod in found if mod not in first))

    def counted(self, mod):
        """Whether the elemental total of the search has the modifier's number in it."""
        return mod in self.own.summed and any(self.search.pick(side, TOTAL_RESISTANCE) for side in SIDES)

    # What the price check has ------------------------------------------------------------------------------------------------

    def market(self):
        league = trade_league_name(self.dialog.league.get())
        return league, self.dialog._league_rates(league) or {}

    def saved_league(self):
        return self.league

    def show_listings(self):
        self.load_rates()  # the league may be another one since the card has opened
        if self.league:
            super().show_listings()
        else:
            self.dialog._edit_league()

    def open_page(self, address):
        dialog = self.dialog
        opened = dialog._open_browser(address)
        dialog.tell_in_foot("" if opened else dialog.message.cget("text"))
        if opened:
            dialog._remember_league(self.league)

    def open_large(self):
        """The same search in the Item-Finder's window. The price check makes room for it: in the game it lies above every
        other window."""
        self.leave_field()
        self.load_rates()
        self.dialog._remember_league(self.league)
        self.app.open_item_finder(self.search, self.lost)
        self.dialog.close(to_game=False)

    def left_behind(self):
        """What narrows the list and not this search, in the words of the list."""
        dialog = self.dialog
        words = [text.removesuffix("  ✕") for key, text, on, *_ in dialog._chip_specs() if key in LEFT_BEHIND and on]
        states, _uncorrupted = market_corruption_scope(dialog.listing, dialog.both_corruptions.get())
        if states:
            words.append(self.word(("Verderbt", "Corrupted", "Corrupted")))
        if dialog.currency and dialog.price_minimum.get().strip():
            words.append(self.say("Min. Preis", "Min. price"))
        if dialog.currency and dialog.currency not in UNITS and dialog.price_maximum.get().strip():
            words.append(self.say("Max. Preis", "Max. price"))
        return words

    # Keys -------------------------------------------------------------------------------------------------------------------

    def build_fields(self):
        super().build_fields()
        # What the list's field is for, in it as long as it is empty.
        self.find_name = tk.Label(self.find_field, bd=0, padx=0, pady=0, bg=self.colors.dark, fg=self.colors.muted, cursor="xterm")
        self.find_name.bind("<Button-1>", lambda _event: self.focus_find())
        self.explain(self.find_name, str(self.find_field), lambda: (
            self.say("Mod suchen", "Search a mod"), self.say("Ein Wort genügt, etwa „Leben“ oder „Resistance“.",
                                                             "A word is enough, such as “life” or “resistance”.")))
        for sequence in WHEEL:
            self.find_name.bind(sequence, self.board.wheel)
        self.find_field.bind("<KeyRelease>", lambda _event: self.name_find(), add="+")
        for widget in (self.board, self.price_field, self.find_field, self.edit_field):
            widget.bind("<Tab>", partial(self.next_field, 1))
            for sequence in ("<Shift-Tab>", "<<PrevWindow>>"):
                widget.bind(sequence, partial(self.next_field, -1))

    def next_field(self, step, event):
        """Tab stays on the card: the fields of the page are out of sight."""
        fields = [entry for name, entry in (("edit", self.edit_field), ("find", self.find_field), ("price", self.price_field))
                  if name in self.fields_at]
        place = fields.index(event.widget) if event.widget in fields else -1 if step > 0 else 0
        target = fields[(place + step) % len(fields)]
        self.end_edit()
        target.focus_set()
        return "break"

    def escape(self):
        """Closes the field that is open, then the list of "+ Mod"; whether there was one."""
        self.hint.hide()
        if self.editing:
            self.end_edit(keep=False)
        elif self.adding is not None:
            self.close_list()
        else:
            return False
        return True

    def name_find(self):
        if self.adding is None or self.find_text.get():
            self.find_name.place_forget()
        else:
            self.find_name.configure(font=self.ink(14), text=self.say(f"{self.side_name(self.adding)} suchen",
                                                                      f"Find a {self.side_name(self.adding).lower()}"))
            self.find_name.place(x=max(2, self.px(2)), rely=.5, anchor="w")

    def place_fields(self):
        super().place_fields()
        self.name_find()

    # The card ---------------------------------------------------------------------------------------------------------------

    def draw(self, width=None, height=None):
        if self.spot is not None:
            super().draw(self.spot["width"], self.spot["height"])

    def draw_search(self, width, height):
        board, u, air = self.board, self.u, self.air
        left, middle, right, gap = u(16), width / 2, width - u(16), u(7)
        head, top = u(96 + 10 * air), u(116 + 12 * air)
        buttons = height - u(14 + 4 * air + 46)
        price = buttons - u(10 + 4 * air + 42)
        self.rows_top = top
        board.part("card", lambda: (board.box(0, 0, width, height, 18, self.colors.card),
                                    board.words(left, u(25), NAME, 18, self.colors.text, True)))
        board.part("info", partial(self.draw_info, left + board.wide(NAME, 18, True) + u(20), u(25)))
        board.part("close", partial(self.round_button, "close", (right - u(28), u(11), right, u(39)), "close",
                                    self.dialog.close_weighted_form,
                                    lambda: (self.say("Zurück zur Liste", "Back to the list"), ""), 12))
        self.draw_pills(left, right, u(58 + 5 * air))
        for side, start, end in ((PREFIX, left, middle - gap), (SUFFIX, middle + gap, right)):
            if self.adding in (None, side):
                self.draw_column(side, start, end, head, top, price - u(14), u(38))
        if self.adding is not None:
            start, end = (u(8), middle + u(1)) if self.adding == SUFFIX else (middle - u(1), width - u(8))
            self.draw_list(start, head - u(19), end, price - u(6))
        label = self.say("Preis", "Price")
        board.part("price-name", lambda: board.words(left, price + u(21), label, 17, self.colors.text, True))
        start, field_at = left + max(u(62), board.wide(label, 17, True) + u(16)), right - u(126)
        self.draw_coins(self.tracks(start, field_at - u(8), (1,) * 4, 8), price, u(42))
        board.part("price", partial(self.draw_price, field_at, price, right, price + u(42)))
        board.part("large", partial(self.draw_large, (left, buttons, middle - gap, buttons + u(46))))
        board.part("go", partial(self.draw_go, (middle + gap, buttons, right, buttons + u(46))))

    def draw_info(self, x, y):
        board, u, half = self.board, self.u, self.u(10)
        board.disc(x, y, 20, self.colors.field)
        board.create_text(round(x), round(y), text="i", font=("Georgia", -round(u(13)), "bold italic"), fill=self.colors.text,
                          tags=(board.now,))

        def tip():
            text = self.say(*INFO)
            if self.search.lone:
                text += "\n" + self.word(("Gesucht werden magische Items, wie deins.", "Gesucht werden Magic Items, wie deins.",
                                          "It looks for magic items, like yours."))
            return NAME, text
        board.spot((x - half, y - half, x + half, y + half), "info", None, tip)

    # Base, share and totals

    def chip_parts(self, key, whole):
        """(words before the number, the number, words behind it) of a chip, switched off with the number it had."""
        number = self.kept.numbers[key]
        if key != "share":
            return self.total_parts(key, number)
        before, _number, name = self.share_parts(whole)
        return before, number_text(number, self.language) + self.say(" %", "%"), name

    def draw_pills(self, left, right, y):
        """Whether only the item's base counts, how strong a listing has to be and the totals it has to reach."""
        board, u, search, numbers = self.board, self.u, self.search, self.kept.numbers
        on = {**({} if search.share is None else {"share": search.share}), **dict(search.totals)}
        numbers.update(on)
        label = self.word(BASE)
        base = self.own.spot != (self.own.wide, "")  # a kind with a single base leaves nothing to choose
        # Too much for the row: the letters get smaller and some of the air goes, then "deines Items".
        for size, pad, gap, whole in ((13.5, 12, 8, True), (13, 11, 6, True), (12.5, 10, 6, True), (12, 9, 6, True),
                                      (11.5, 9, 6, True), (11.5, 9, 6, False)):
            chips = [(key, self.chip_parts(key, whole)) for key in numbers]
            chips = [(key, parts, self.chip_width(parts, pad, size)) for key, parts in chips]
            wide = board.wide(label, size, True) + 2 * u(pad) if base else 0
            if wide + sum(room for *_, room in chips) + u(gap) * (len(chips) - (not base)) <= right - left:
                break
        x = left
        if base:
            board.part("base", partial(self.draw_base, label, x, y, pad, size))
            x += wide + u(gap)
        for key, parts, room in chips:
            if key not in on:
                draw = partial(self.draw_off, key, parts)
            elif key == "share":
                draw = partial(self.draw_share, whole)
            else:
                draw = partial(self.draw_total, key, numbers[key])
            board.part(f"chip:{key}", partial(draw, x, y, room, pad, size))
            x += room + u(gap)

    def draw_base(self, label, x, y, pad, size):
        colors, on = self.colors, bool(self.search.exact_base)
        name = self.data.name(self.data.bases[self.own.base], self.language)
        self.pill("base", x, y, [(label, colors.text if on else colors.quiet, True)], self.toggle_base,
                  lambda: (label, self.word(BASE_ON if on else BASE_OFF).format(name)), high=self.CHIP_HIGH, pad=pad, size=size,
                  fill=colors.chosen if on else None, lit=colors.chosen_lit if on else None)

    def draw_off(self, key, parts, x, y, wide, pad, size):
        """A chip that does not count, pale in its place; a click switches it on again."""
        board, u, colors, half = self.board, self.u, self.colors, self.CHIP_HIGH / 2
        spot = key if key == "share" else f"total:{key}"
        hot, box = board.is_hot(spot), (x, y - u(half), x + wide, y + u(half))
        board.box(*box, half, colors.field if hot else colors.sunk)
        at = x + u(pad)
        for words, heavy in zip(parts, (False, True, False)):
            if words:
                at += board.words(at, y, words, size, colors.dim, heavy) + u(self.CHIP_GAP)
        board.sign("plus", x + wide - u(15), y, 12, colors.text if hot else colors.muted)
        title = (self.search.share_tip(self.language) if key == "share" else self.search.total_tip(key, self.language))[0]
        board.spot(box, spot, partial(self.switch_on, key), lambda: (title, self.say(
            "Zählt gerade nicht. Klick: wieder einschalten.", "Does not count right now. Click: switch it on again.")))

    # The list of "+ Mod"

    def draw_list(self, left, top, right, bottom):
        """Over the other column: the one that gets the modifier stays in sight."""
        board, u, colors, side = self.board, self.u, self.colors, self.adding
        start, end, area = left + u(12), right - u(12), top + u(52)
        offers, high, gap = self.offers(), u(38), u(6)
        shown = max(1, int((bottom - area - u(12) + gap + 1) // (high + gap)))
        bottom = area + shown * (high + gap) - gap + u(12)

        def panel():
            board.box(left, top, right, bottom, 14, mix_color(colors.card, colors.field, .5))
            board.box(start, top + u(10), end - u(36), top + u(42), 16, colors.dark)
            board.sign("lookup", start + u(18), top + u(26), 14, colors.muted)
            self.fields_at["find"] = start + u(34), top + u(14), end - u(36 + 12) - start - u(34), u(24), 14, colors.dark
        board.part("offers", panel)
        board.part("offers-close", partial(
            self.round_button, "close-list", (end - u(28), top + u(12), end, top + u(40)), "close", self.close_list, lambda: (
                self.say("Schließen", "Close"), self.say("Klick: zurück. Deine Mods bleiben, wie sie sind.",
                                                         "Click: back. Your mods stay as they are.")), 12))
        first = self.first("offers", shown, len(offers))
        for place, mod in enumerate(offers[first:first + shown]):
            y = area + place * (high + gap)
            board.part(f"offer:{mod}", partial(self.draw_offer, (start, y, end - u(8), y + high), side, mod))
        if not offers:
            text = (self.say("Schon dabei", "Already chosen") if self.search.has_already(side, self.find_text.get())
                    else self.say("Nichts gefunden", "Nothing found"))
            board.part("offers-none", lambda: board.words(start + u(2), area + high / 2, text, 14, colors.muted))
        board.part("offers-bar", lambda: board.thumb(end - u(3), area, area + shown * (high + gap) - gap, shown, first, len(offers)))
        board.lanes.append(((left, top, right, bottom), partial(self.scroll, "offers", shown, len(offers))))

    def draw_offer(self, box, side, mod):
        """A modifier to take, with its number on the item where that is not in the search yet."""
        board, u, colors, key = self.board, self.u, self.colors, f"offer:{mod}"
        left, top, right, bottom = box
        y, hot = (top + bottom) / 2, board.is_hot(key)
        board.box(*box, 11, colors.lit if hot else colors.field)
        self.mod_sign(mod, left + u(22), y)
        own, end = "" if self.counted(mod) else self.search.own_typed(mod, self.language), right - u(32)
        if own:
            end -= board.wide(own, 13) + u(8)
            board.words(right - u(32), y, own, 13, colors.muted, anchor="e")
        name, size = board.lines(self.data.mod_name(mod, self.language), end - left - u(42), (14, 13.5, 13, 12.5, 12), True)
        board.block(left + u(42), y, name, size, colors.text, True)
        board.sign("plus", right - u(17), y, 13, colors.text if hot else colors.muted)
        board.spot(box, key, partial(self.take, side, mod), partial(self.search.mod_tip, side, mod, self.language))

    # The foot

    def price_note(self, state, end, y):
        """The field is short: the currency's picture alone says that only listings in it come up, and what is no number is
        red. The tooltip has the words."""
        if state != "alone":
            return end
        self.coin(self.search.unit, end - self.u(9), y, 18)
        return end - self.u(24)

    def draw_large(self, box):
        board, u, colors = self.board, self.u, self.colors
        left, top, right, bottom = box
        y, text = (top + bottom) / 2, self.word(LARGE)
        board.box(*box, 23, colors.lit if board.is_hot("large") else colors.field)
        shown, size = board.lines(text, right - left - u(28 + 24), (15, 14, 13), True, 1)
        x = (left + right - board.wide(shown[0], size, True) - u(28)) / 2
        board.sign("expand", x + u(9), y, 17, colors.text)
        board.words(x + u(28), y, shown[0], size, colors.text, True)
        board.spot(box, "large", self.open_large, lambda: (text, self.word(LARGE_TIP)))

    def go_tip(self):
        title, text = super().go_tip()
        lines = [text]
        if self.search.uncorrupted:
            lines.append(self.word(UNCORRUPTED))
        if words := self.left_behind():
            lines.append(self.say("Nicht übernommen: ", "Not taken along: ") + ", ".join(words) + ".")
        return title, "\n".join(lines)


class WeightedFormMixin:
    """The card over the page of a price check (poe2_price_detail.DetailMixin). weighted_form is it while it is open."""
    weighted_form = None
    form_offset, form_leads, link_rest = 0, False, ""
    form_since = 0  # when it opened (poe2_weighted_ui.open_weighted)
    form_kept = None  # what it shows of the open item

    def _typed_least(self, controls):
        """The number a row has to reach because the player has fixed or typed it, "" for none. Bounds taken over from another
        view count as set by hand, too, although most of them only follow the tolerance."""
        end = less_is_better(controls.modifier)
        text = (controls.minimum, controls.maximum)[end].get().strip()
        if controls.saved_bounds is not None:
            return text
        if not controls.manual_bounds:
            return ""
        free = self._free_bounds(controls)
        return "" if free is not None and text == self._number(free[end]) else text

    def _list_state(self):
        """(rows, base, whether only uncorrupted listings count) of the list for own_search."""
        rows = tuple((controls.modifier, controls.checked.get(), controls.saved_bounds is not None, self._typed_least(controls))
                     for controls in self.filter_rows)
        _states, uncorrupted = market_corruption_scope(self.listing, self.both_corruptions.get())
        return rows, self._base_value() or "", uncorrupted

    def item_search(self):
        """The list as it stands as a Kept, None where the finder does not know the base. What the player has changed on the
        card stays as long as checks, padlocks, numbers and base of the list are the same."""
        since = self._list_state()
        unit = self.currency if self.currency in UNITS else ""
        price = unit, self.price_maximum.get().strip() if unit else ""
        kept = self.form_kept
        if kept is None or kept.since != since:
            rows, base, uncorrupted = since
            own = own_search(finder_data(), self.listing, rows, base, *price, uncorrupted)
            kept = self.form_kept = own and Kept(own, own.search, price, since)
        elif kept.price != price:
            kept.search, kept.price = kept.search.with_price(*price), price
        return kept

    def show_weighted_form(self, _kept=None):
        """Built and drawn behind the page, then brought to the front in one step; the page goes to its top under it. Neither
        the window's size nor anything on the page changes."""
        window, canvas = self.window, self.canvas
        if (kept := self.item_search()) is None:
            return
        self._close_preview()
        self.form_offset = canvas.canvasy(0)
        form = self.weighted_form = MiniFinder(self, kept)
        form.frame.lower()
        window.update_idletasks()
        form.fit()
        form.frame.lift()
        canvas.yview_moveto(0)
        self.scrollbar.lower()
        self._light_weighted_link(True)
        self._look_for_button()
        if not self.form_leads:
            self.form_leads = True
            window.bind("<Escape>", lambda _event: self.step_back())
        form.board.focus_set()

    def _drop_weighted_form(self):
        form, self.weighted_form = self.weighted_form, None
        if form is None:
            return False
        if form.frame.winfo_exists():
            form.drop()
            self.tell_in_foot("")
        self._hide_tip()
        if self.scrollbar.winfo_exists():
            self.scrollbar.lift()
        self._light_weighted_link(False)
        return True

    def close_weighted_form(self):
        """Back to the list as it was. Whether there was a card to close."""
        if self.weighted_form is None:
            return False
        canvas = self.canvas
        region = float(str(canvas.cget("scrollregion")).split()[3])
        canvas.yview_moveto(self.form_offset / max(1.0, region))
        self.window.update_idletasks()  # the page is where it was before anyone sees it
        self._drop_weighted_form()
        self.window.focus_set()
        self._look_for_button()
        return True

    def step_back(self):
        """Escape, or B on a controller: a field or the list that is open on the card first, then the card, then the window."""
        if self.weighted_form is None:
            self.close()
        elif not self.weighted_form.escape():
            self.close_weighted_form()

    def _light_weighted_link(self, on):
        """The button in the foot is blue while its card is open."""
        link = getattr(self, "weighted_link", None)
        if link is None or not link.winfo_exists():
            return
        if on:
            text, tones = self.colors.text, self.looks.palette.tones
            tones["weighted-open"] = (self.active, self.active, text, mix_color(self.active, text, .1))
            self.link_rest = link.cget("style")
        link.configure(style=self.looks.button("weighted-open", self.colors.bar, size=self.FOOT_POINTS, bold=False)
                       if on else self.link_rest)

    def tell_in_foot(self, words):
        """Why nothing opened, in place of the number of modifiers: the page's own line lies under the card. "" for the number
        again."""
        if self.count is None or not self.count.winfo_exists():
            return
        words = words or self._count_text(sum(controls.checked.get() for controls in self.filter_rows), len(self.filter_rows))
        if self.count.cget("text") != words:
            self.count.configure(text=words)

    # ---- what the page does meanwhile

    def _scroll(self, event, direction):
        if self.weighted_form is not None:
            return "break"
        return super()._scroll(event, direction)

    def _render_item(self):
        self._drop_weighted_form()
        self.form_kept = None
        super()._render_item()

    def _toggle_import(self):
        self.close_weighted_form()
        super()._toggle_import()

    def _restyle_now(self):
        form, content, offset, kept = self.weighted_form, self.content, self.form_offset, self.form_kept
        same = kept is not None and self.listing is not None and kept.since == self._list_state()
        super()._restyle_now()
        if self.content is not content:
            if same:
                # The list went over as it was; the numbers in its new fields count as set by hand.
                self.form_kept, kept.since = kept, self._list_state()
            if form is not None:
                self.show_weighted_form()
                self.form_offset = offset
