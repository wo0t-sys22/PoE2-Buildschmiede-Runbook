"""Tab "Nach Preis" of the item filter window (Fabi's choice D, 22.12.2026; draft v4): from which price on a drop
shows, on a scale where the well-known currencies lie at what they cost right now, and below it eight kinds of loot,
each with a switch and its own limit. The loot beside them follows. It works on the player's own filter only:
plan.min_price and plan.switches (poe2_item_filter_build), changed through poe2_filter_state.

A value the three questions would give by themselves is never written into the plan, so it goes on following them; the
chip "Wieder wie deine drei Fragen" gives all of them back. Without market prices nothing is hidden for its price, and
the tab says so in place of the scale. The Divine Orb stays bright wherever the knob stands: no limit reaches it.

What the window counts on: PricesTab(owner, parent) with frame, changed(what) and said(), as
poe2_filter_ground.FilterTab gives them. The rest is this module's own.
"""

from __future__ import annotations

from dataclasses import replace
from math import floor, log10
import time

from poe2_atlas_looks import draw_money, linespace, measure, measure_money, money_icon
from poe2_build_art import build_icon
from poe2_filter_ground import NO_LOOT, FilterTab
from poe2_filter_state import STAYS, base_words, item_art, sample_base
from poe2_item_filter_build import (DIVINE, GOLD, SWITCH_STOPS, SWITCHES, Switch, resolve, stack_cut, stacks_of,
                                    step_limit)
from poe2_mod_icons import sign_icon
from poe2_money import EXALTED, money_art, money_word
from poe2_overlay_theme_art import mix_color
from poe2_sheet import REST, Sheet

TEXT = {
    "worth": ("Ab welchem Preis willst du es sehen?", "Ab welchem Preis willst du es sehen?",
              "From which price on do you want to see it?"),
    "from": ("ab {value}", "ab {value}", "from {value}"),
    "any": ("jeder Preis", "jeder Preis", "any price"),
    "count": ("{shown} von {total} Drops mit Marktpreis", "{shown} von {total} Drops mit Marktpreis",
              "{shown} of {total} drops with a market price"),
    "count_tip": ("So viele liegen schon als einzelnes Stück da. {stacks} weitere siehst du erst als Stapel, {never} "
                  "gar nicht. Was keinen Marktpreis hat, blendet der Regler nie aus.",
                  "So viele liegen schon als einzelnes Stück da. {stacks} weitere siehst du erst als Stack, {never} "
                  "gar nicht. Was keinen Marktpreis hat, blendet der Regler nie aus.",
                  "That many show as a single piece. {stacks} more show only as a stack, {never} not at all. The "
                  "slider never hides what has no market price."),
    "market": ("Preise vom {day}", "Preise vom {day}", "Prices from {day}"),
    "market_tip": ("Mit „Im Spiel benutzen“ schreibt das Runbook deine Filterdatei mit diesen Preisen neu. Im Spiel "
                   "gelten sie, sobald du den Filter dort neu lädst.",
                   "Mit „Im Spiel benutzen“ schreibt das Runbook deine Filterdatei mit diesen Preisen neu. Im Spiel "
                   "gelten sie, sobald du den Filter dort neu lädst.",
                   "“Use in game” writes your filter file again with these prices. The game takes them once you "
                   "reload the filter there."),
    "as_of": ("Preise von {day}, {hour} Uhr", "Preise von {day}, {hour} Uhr", "Prices from {day}, {hour}"),
    "today": ("heute", "heute", "today"),
    "old": ("Marktpreise sind {days} Tage alt", "Marktpreise sind {days} Tage alt",
            "Market prices are {days} days old"),
    "partly_old": ("Preise teils {days} Tage alt", "Preise teils {days} Tage alt", "Some prices are {days} days old"),
    "partly_old_one": ("Preise teils einen Tag alt", "Preise teils einen Tag alt", "Some prices are a day old"),
    "old_one": ("Marktpreise sind einen Tag alt", "Marktpreise sind einen Tag alt", "Market prices are a day old"),
    "old_tip": ("Der Regler rechnet noch mit diesen Preisen. Öffne im Runbook die Marktpreise, dann holt es neue.",
                "Der Regler rechnet noch mit diesen Preisen. Öffne im Runbook die Marktpreise, dann holt es neue.",
                "The slider still works with these prices. Open the market prices in the Runbook to get new ones."),
    "none": ("Keine Marktpreise da", "Keine Marktpreise da", "No market prices yet"),
    "none_tip": ("Öffne im Runbook die Marktpreise, dann holt es sie. Bis dahin zeigt dein Filter mehr.",
                 "Öffne im Runbook die Marktpreise, dann holt es sie. Bis dahin zeigt dein Filter mehr.",
                 "Open the market prices in the Runbook to get them. Until then your filter shows more."),
    "none_scale": ("Ohne Marktpreise blendet der Regler nichts aus", "Ohne Marktpreise blendet der Regler nichts aus",
                   "Without market prices the slider hides nothing"),
    "back": ("Wieder wie deine drei Fragen", "Wieder wie deine drei Fragen", "Back to your three questions"),
    "seen": ("Siehst du immer.", "Siehst du immer.", "Always shows."),
    "stack": ("Siehst du erst ab {count} Stück.", "Siehst du erst ab {count} Stück.", "Shows only from {count} on."),
    "gone": ("Ist ausgeblendet.", "Ist ausgeblendet.", "Is hidden."),
    "click": ("Klick: ab hier zeigen", "Klick: ab hier zeigen", "Click: show from here on"),
    "still": ("nur noch ab {value}", "nur noch ab {value}", "only from {value}"),
    "maps_only": ("Zählt erst auf Maps", "Zählt erst auf Maps", "Counts from maps on"),
    "new_loot": ("Neue Beute", "Neue Beute", "New loot"),
}
ALL, EVERYTHING = ("alle", "alle", "all"), ("alles", "alles", "everything")
# The eight kinds: name, picture, the words of a limit and of none; {value} is the number.
KINDS = {
    "gear": (("Ausrüstung", "Gear", "Gear"), "", ("ab Tier {value}", "ab Tier {value}", "from tier {value}"),
             EVERYTHING),
    "uniques": (("Einzigartige", "Uniques", "Uniques"), "Headhunter", TEXT["from"], ALL),
    "waystones": (("Wegsteine", "Waystones", "Waystones"), "Waystone (Tier 15)",
                  ("ab Level {value}", "ab Tier {value}", "from tier {value}"), ALL),
    "gold": (("Gold", "Gold", "Gold"), GOLD, TEXT["from"], EVERYTHING),
    "gems": (("Ungeschnittene Gemmen", "Uncut Gems", "Uncut Gems"), "Uncut Spirit Gem",
             ("ab Stufe {value}", "ab Level {value}", "from level {value}"), ALL),
    "bases": (("Basen zum Craften", "Bases zum Craften", "Bases to craft on"), "Stellar Amulet",
              ("ab Gegenstandsstufe {value}", "ab Itemlevel {value}", "from item level {value}"), ALL),
    "jewels": (("Juwelen", "Jewels", "Jewels"), "Sapphire", ("nur Seltene", "nur Rare", "Rare only"), ALL),
    "flasks": (("Fläschchen und Phiolen", "Flasks und Charms", "Flasks and Charms"), "Thawing Charm", ALL, ALL),
}
BRIEF = {"bases": ("ab Stufe {value}", "ab Level {value}", "from level {value}")}  # where the whole one has no room
YOUR_GEAR = ("Ausrüstung für deinen Build", "Gear für deinen Build", "Gear for your build")
# The currencies on the scale, the ones that matter most first: each takes its place only where it has room. Greater
# and Perfect Orbs look like the plain one and would make its price look wrong, so none of them is here.
MARKS = ("Exalted Orb", "Chaos Orb", DIVINE, "Orb of Annulment", "Vaal Orb", "Orb of Augmentation", "Fracturing Orb",
         "Regal Orb", "Orb of Chance", "Gemcutter's Prism", "Perfect Jeweller's Orb", "Orb of Extraction")
LOWEST, LEAST_END = .1, 100  # Exalted Orbs: the first price on the scale, and the least its end may be
START = .045  # share of the scale left of the first price: "jeder Preis"
STEPS = (1, 1.5, 2, 3, 4, 5, 7)
DAY = 86400  # seconds; prices this old are called old
FILLED, TRACK, KNOB = "#3d6288", "#2b2f35", "#f0ede7"  # as the slider of the three questions
OFF, OFF_KNOB = "#2f343a", "#8b9198"
# The loot beside it is small: what the slider and the cards decide about comes first, as far as there is room.
LOOT = ("currency", "gold", "currency", "gems", "uniques", "waystones", "jewels", "gear")
LOW = 600  # logical pixels: a tab no higher has the scale beside the loot, with smaller pictures
TILE = (84, 200)  # least and largest height of a kind's card, logical pixels


def amount(value, language):
    """A number as the scale writes it: whole from 10 on, one decimal below, one digit that counts below 1."""
    if value >= 10:
        text = f"{round(value):,}"
    elif value >= 1:
        text = f"{value:.1f}".removesuffix(".0")
    elif value > 0:
        text = f"{value:.{-floor(log10(value))}f}"
        text = text.rstrip("0").rstrip(".")
    else:
        text = "0"
    return text if language == "en" else text.translate(str.maketrans(",.", ".,"))


def scale_end(divine):
    """The last price on the scale: a round one a few Divine Orbs high, so dear drops have room in every league."""
    wanted, size = max(LEAST_END, 3 * divine), LEAST_END
    while size * 10 <= wanted:
        size *= 10
    return next(step * size for step in (1, 2, 5, 10) if step * size >= wanted)


def stops(end):
    """The prices the knob stops at, 0 (every price) first."""
    found, size = [0], LOWEST
    while size <= end:
        found += [round(step * size, 2) for step in STEPS if step * size <= end and (size >= 1 or step != 1.5)]
        size = round(size * 10, 2)
    return found


def share(value, end):
    """Where a price lies on the scale, 0 to 1: every tenfold takes the same room, so cheap and dear ones are equally
    easy to set."""
    if value <= 0:
        return 0.0
    return min(1.0, max(START, START + (1 - START) * log10(value / LOWEST) / log10(end / LOWEST)))


def kind(drop):
    """Which of the cards decides about a drop; "currency" is the slider's."""
    item = drop.item
    if item.rarity == "Unique":
        return "uniques"
    if item.item_class == "Stackable Currency":
        return "gold" if item.base == GOLD else "currency"
    if item.gem_level:
        return "gems"
    return {"Waystones": "waystones", "Jewels": "jewels", "Charms": "flasks"}.get(
        item.item_class, "other" if not drop.mine else "bases" if item.rarity == "Normal" else "gear")


class PricesTab(FilterTab):
    def build(self):
        px = self.owner.px
        self.touched, self.lying, self.lying_for, self.job = "", (), None, None  # the loot shown, see show_loot
        self.low = None  # whether the scale lies beside the loot
        self.drawn = None  # what the cards were drawn for
        self.knob = {}  # stop: x, while the scale shows prices
        self.top = Sheet(self.frame, self.owner, self.scale, self.owner.palette.shell)
        self.left = self.page(self.tiles)
        self.loot = self.ground(head=self.head)
        self.frame.columnconfigure(0, weight=692, uniform="part")
        self.frame.columnconfigure(1, weight=308, uniform="part")
        self.frame.rowconfigure(1, weight=1)
        self.arrange(False)
        self.frame.bind("<Configure>", lambda event: self.arrange(event.height <= px(LOW)))
        self.loot.bind("<Configure>", self.resized, add="+")
        self.loot.bind("<Destroy>", lambda _event: self.cancel(), add="+")
        self.top.bind("<ButtonPress-1>", self.slide, add="+")
        self.top.bind("<B1-Motion>", self.slide, add="+")
        self.top.bind("<ButtonRelease-1>", lambda _event: self.state.settle(), add="+")

    def arrange(self, low):
        """The scale over the whole width as in the draft, or beside the loot where the window is low."""
        px = self.owner.px
        if low == self.low:
            return
        self.low = low
        self.top.grid(row=0, column=0, columnspan=1 if low else 2, sticky="ew", pady=(0, px(14)),
                      padx=(0, px(14) if low else 0))
        self.left.frame.grid(row=1, column=0, sticky="nsew", padx=(0, px(4)))  # the page keeps a gutter of its own
        self.loot.grid(row=0 if low else 1, column=1, rowspan=2 if low else 1, sticky="nsew")
        self.top.draw()

    def head(self):
        return ({"text": self.w(TEXT["new_loot"]), "sign": "refresh", "side": "right",
                 "command": self.state.new_loot},)

    # What it shows --------------------------------------------------------------------------------------------

    @property
    def prices(self):
        """The prices of the filter shown, None before the first one is there."""
        built, read = self.state.built, self.state.prices
        if built is None:
            return None
        return built.prices or (built.prices if read is None else read)  # an empty one keeps its date only there

    def settings(self):
        """The plan with every open value worked out: at once, before the filter is built anew."""
        return resolve(self.state.plan, self.prices)

    def price(self, value, unit=EXALTED):
        """A price as poe2_money draws it: the number with the currency's picture."""
        return f"{amount(value, self.owner.language)} {money_word(unit)}"

    def limit_words(self, key, limit, brief=False):
        _names, _art, some, every = KINDS[key]
        value = self.price(limit) if key == "uniques" else amount(limit, self.owner.language)
        return self.w(BRIEF.get(key, some) if brief else some, value=value) if limit else self.w(every)

    def by_hand(self):
        """Whether the player set anything here; else all of it follows the three questions."""
        plan = self.state.plan
        return plan.min_price is not None or any(switch != Switch() for switch in plan.switches.values())

    def market_chip(self):
        """How far the prices can be trusted: their day, that they are old, or that there are none. Each category has a
        time of its own: the oldest one used counts, in red only where the newest is old, too. Prices with a date but
        no entry are too old to hide anything."""
        prices = self.prices
        if prices is None:
            return None
        if not prices.timestamp:
            return {"text": self.w(TEXT["none"]), "tone": "bad",
                    "tip": (self.w(TEXT["none_scale"]), self.w(TEXT["none_tip"]))}
        oldest = prices.oldest or prices.timestamp
        then, now = time.localtime(oldest), time.localtime()
        day = self.w(TEXT["today"]) if then[:3] == now[:3] else time.strftime("%d.%m.", then)
        stand = self.w(TEXT["as_of"], day=day, hour=time.strftime("%H:%M", then))
        days = int((time.time() - oldest) // DAY)
        if days < 1 and prices:
            return {"text": self.w(TEXT["market"], day=time.strftime("%d.%m.", then)), "tone": "good",
                    "tip": (stand, self.w(TEXT["market_tip"]))}
        partly = bool(prices) and time.time() - prices.timestamp < DAY
        key = ("partly_old" if partly else "old") + ("" if days > 1 else "_one")
        return {"text": self.w(TEXT[key], days=days), "tone": "plain" if partly else "bad",
                "tip": (stand, self.w(TEXT["old_tip"] if prices else TEXT["none_tip"]))}

    def count_chip(self):
        shown, total = self.state.price_count()
        if not total:
            return None
        never = sum(not cut for cut in self.state.built.builder.cuts.values())
        return {"text": self.w(TEXT["count"], shown=shown, total=total),
                "tip": ("", self.w(TEXT["count_tip"], stacks=total - shown - never, never=never))}

    # The scale ------------------------------------------------------------------------------------------------

    def scale(self, sheet, width):
        px, colors = self.owner.px, self.owner.palette
        side, middle, font = px(24), px(32), self.owner.font(15, "bold")
        title = self.w(TEXT["worth"])
        back = {"text": self.w(TEXT["back"]), "sign": "undo", "command": self.follow} if self.by_hand() else None
        news = [chip for chip in (self.count_chip(), self.market_chip()) if chip]
        beside = [back, *news] if back else news
        sheet.said.append(title)
        sheet.create_text(side, middle, text=title, anchor="w", fill=colors.text, font=font)
        y, right, size = px(60), width - px(20), 12
        start = side + measure(sheet, font, title) + px(14)
        if start + sum(sheet.chip_size(chip, size) + px(10) for chip in beside) > right:
            # A narrow card has the news in a row of its own, and only the way back beside the title.
            y = sheet.chips(side, right, px(54), news, height=30, over=colors.card) + px(10) if news else y
            beside, size = [back] if back else [], 11
            if back and start + sheet.chip_size(back, size) > right:
                y = sheet.chips(side, right, y - px(2), beside, height=30, over=colors.card) + px(10)
                beside = []
        for chip in reversed(beside):
            left = right - sheet.chip_size(chip, size)
            sheet.chip(left, middle, size=size, height=36 if size == 12 else 30, over=colors.card, **chip)
            right = left - px(10)
        bottom = self.marks(sheet, width, y, px(46 if self.low else 62))
        sheet.paint.box(0, 0, width, bottom, px(18), colors.card, over=colors.shell, tags=("card",))
        sheet.tag_lower("card")
        return bottom

    def marks(self, sheet, width, top, picture):
        """The currencies at their prices and the slider below them; returns the bottom of the card."""
        px, colors, prices = self.owner.px, self.owner.palette, self.prices
        left, right = px(52), width - px(52)
        chip = top + picture + px(4) + px(14)
        line, half = chip + px(42), px(12) / 2
        bottom = line + px(30)
        self.knob = {}
        if not prices:
            sheet.paint.box(left - half, line - half, right + half, line + half, half, TRACK, over=colors.card)
            if prices is not None:
                sheet.words(width / 2, top + px(26), self.w(TEXT["none_scale"]), 14, "bold", colors.muted,
                            align="center", width=width - 2 * px(24))
            return bottom
        limit, end = self.settings().min_price, scale_end(prices.divine)
        self.knob = {stop: left + share(stop, end) * (right - left) for stop in stops(end)}
        for name, value, x in self.places(sheet, left, right, end, picture):
            self.mark(sheet, name, value, x, top, picture, chip, limit)
        knob, tags = left + share(limit, end) * (right - left), ("slider",)
        # The whole strip takes the pointer, not only the thin line.
        sheet.create_rectangle(px(6), line - px(24), width - px(6), line + px(24), fill=colors.card, width=0, tags=tags)
        sheet.paint.box(left - half, line - half, right + half, line + half, half, FILLED, over=colors.card, tags=tags)
        if limit > 0:
            sheet.paint.box(left - half, line - half, knob + half, line + half, half, TRACK, over=colors.card,
                            tags=tags)
        said = self.w(TEXT["from"], value=self.price(limit)) if limit > 0 else self.w(TEXT["any"])
        font = self.owner.font(14, "bold")
        room = measure_money(sheet, font, said) + 2 * px(10)
        start = knob + px(23) if knob + px(23) + room <= width - px(16) else knob - px(23) - room
        sheet.said.append(said)
        sheet.create_rectangle(round(start), line - px(14), round(start + room), line + px(14), fill=colors.card,
                               width=0, tags=tags)
        draw_money(sheet, start + px(10), line, said, font, colors.text, tags=tags)
        sheet.paint.disc(knob, line, px(38), KNOB, over=FILLED, tags=tags)
        sheet.click("slider", lambda: None)  # the press has moved the knob already (slide)
        return bottom

    def places(self, sheet, left, right, end, picture):
        """[(currency, price, x)] of those that find room beside the more important ones."""
        px, font, found = self.owner.px, self.owner.font(11, "bold"), []
        for name in MARKS:
            value = self.prices.of(name)
            if not value or not LOWEST <= value <= end or not item_art(name):
                continue
            x = left + share(value, end) * (right - left)
            half = max(picture, measure_money(sheet, font, self.price(value)) + px(20)) / 2
            if all(abs(x - other) >= half + taken + px(8) for _name, _value, other, taken in found):
                found.append((name, value, x, half))
        return [(name, value, x) for name, value, x, _half in found]

    def mark(self, sheet, name, value, x, top, picture, middle, limit):
        """A currency at its price: bright when a single one shows, dark when not. A click starts the scale there."""
        px, colors, language = self.owner.px, self.owner.palette, self.owner.language
        stays, tag = name == DIVINE, f"mark:{name}"
        cut = 1 if stays else stack_cut(value, limit, stacks_of(name))
        shown = cut == 1
        sheet.art(item_art(name), x, top + picture / 2, picture, shade=1.0 if shown else .32, tags=(tag,))
        text, font = amount(value, language), self.owner.font(11, "bold")
        size, gap = money_icon(sheet, font)
        lock = px(18) if stays and limit > value else 0  # left of the knob, and still bright
        wide = lock + measure(sheet, font, text) + size + 2 * gap + px(20)
        fill = mix_color(colors.card, colors.text, .07 if shown else .03)
        ink = colors.text if shown else mix_color(colors.card, colors.text, .42)
        sheet.paint.box(x - wide / 2, middle - px(14), x + wide / 2, middle + px(14), px(14), fill, over=colors.card,
                        tags=(tag,))
        start = x - wide / 2 + px(10)
        if lock:
            sheet.paint.image(sign_icon(sheet, "locked", px(13), ink), start + px(6), middle, tags=(tag,))
        start += lock
        sheet.create_text(round(start), round(middle), text=text, anchor="w", fill=ink, font=font, tags=(tag,))
        sheet.paint.image(build_icon(sheet, money_art(EXALTED), size, shade=1.0 if shown else .45),
                          start + measure(sheet, font, text) + gap + size / 2, middle, tags=(tag,))
        sheet.said.append(self.price(value))
        fate = f"{self.w(STAYS)}." if stays else self.w(TEXT["seen"]) if shown else self.w(TEXT["gone"]) if not cut \
            else self.w(TEXT["stack"], count=cut)
        sheet.tips[tag] = base_words(name, language), f"{fate}\n{self.w(TEXT['click'])}"
        # The stop at its price or right below, so the currency itself still shows.
        stop = max(stop for stop in self.knob if stop <= value * 1.0001)
        sheet.click(tag, lambda: self.choose(stop))

    def slide(self, event):
        """The knob goes to the pointer and follows it from stop to stop."""
        if self.top.pressed != "slider" or not self.knob:
            return
        nearest = min(self.knob, key=lambda stop: abs(self.knob[stop] - event.x))
        if nearest != self.settings().min_price:
            self.choose(nearest, "min_price")

    def choose(self, value, key=""):
        self.state.change(lambda plan: setattr(plan, "min_price", value), key=key)

    def follow(self):
        """The slider and the cards go back to what the three questions say."""
        def edit(plan):
            plan.min_price, plan.switches = None, {key: Switch() for key in SWITCHES}

        self.state.change(edit)

    # The eight kinds ------------------------------------------------------------------------------------------

    def tiles(self, sheet, width):
        gap, rows, settings = self.owner.px(12), len(SWITCHES) // 2, self.settings()
        self.drawn = self.drawn_for(settings)
        least, most = map(self.owner.px, TILE)
        wide, tall = (width - gap) / 2, max(least, min(most, (sheet.room - (rows - 1) * gap) / rows))
        for index, key in enumerate(SWITCHES):
            x, y = index % 2 * (wide + gap), index // 2 * (tall + gap)
            self.tile(sheet, key, settings, x, y, x + wide, y + tall)
        return rows * tall + (rows - 1) * gap

    def drawn_for(self, settings):
        """What the cards depend on: while the slider moves they stay as they are."""
        plan, prices = self.state.plan, self.prices
        return (plan.place, plan.weapons, plan.defences, plan.jewellery, bool(prices),
                *((switch.on, switch.limit) for switch in settings.switches.values()))

    def tile(self, sheet, key, settings, x0, y0, x1, y1):
        """A kind of loot: picture, name, limit and switch."""
        px, colors, switch = self.owner.px, self.owner.palette, settings.switches[key]
        campaign = settings.place == "campaign"  # there the area decides about gear, and nobody crafts yet
        dead = campaign and key == "bases"
        on, middle = switch.on and not dead, (y0 + y1) / 2
        sheet.paint.box(x0, y0, x1, y1, px(18), colors.card, over=colors.shell)
        edge = px(20) if x1 - x0 >= px(400) else px(14)
        picture = min(px(104), y1 - y0 - px(28), (x1 - x0) * .17)
        sheet.art(item_art(self.art_of(key)), x0 + edge + picture / 2, middle, picture, shade=1.0 if on else .38)
        left, right = x0 + edge + picture + px(14), x1 - edge - px(52)
        self.toggle(sheet, key, on, dead, right, middle, (right - px(10), y0 + px(18), x1 - px(1), y1 - px(18)))
        right -= px(12)
        name = self.w(KINDS[key][0])
        titles = [self.w(YOUR_GEAR), name] if key == "gear" and not settings.everything_mine else [name]
        # Smaller letters, then the short name, at last two lines.
        title, size = next(((title, size) for title in titles for size in range(15, 9, -1)
                            if measure(sheet, self.owner.font(size, "bold"), title) <= right - left), (name, 11))
        font = self.owner.font(size, "bold")
        chip, steps = "", on and len(SWITCH_STOPS[key]) > 1 and not (campaign and key == "gear")
        if dead:
            chip = self.w(TEXT["maps_only"])
        elif not on and key in ("uniques", "gems") and self.prices:
            chip = self.w(TEXT["still"], value=self.price(1, DIVINE))
        lines = 1 if measure(sheet, font, title) <= right - left else 2
        below = px(36) if steps else px(28) if chip else 0
        high = lines * round(linespace(sheet, font) * 1.1) + (px(6) + below if below else 0)
        y = sheet.words(left, middle - high / 2, title, size, "bold", colors.text if on else colors.muted,
                        width=right - left, limit=2) + px(6)
        if steps:
            self.stepper(sheet, key, switch.limit, left, y + below / 2, right - left)
        elif chip:
            sheet.chips(left, right, y, [{"text": chip, "tone": "dim"}], height=28, over=colors.card)

    def art_of(self, key):
        """The picture of a kind; for gear something the player wears."""
        plan = self.state.plan
        return KINDS[key][1] or sample_base((*plan.defences, *plan.weapons, *plan.jewellery, "ev")[0])

    def toggle(self, sheet, key, on, dead, x, middle, room):
        """The switch; `room` around it takes the click, too."""
        px, colors = self.owner.px, self.owner.palette
        wide, high, tags = px(52), px(30), () if dead else (f"{key}:switch",)
        sheet.create_rectangle(*map(round, room), fill=colors.card, width=0, tags=tags)
        fill = FILLED if on else mix_color(colors.card, OFF, .5) if dead else OFF
        sheet.paint.box(x, middle - high / 2, x + wide, middle + high / 2, high / 2, fill, over=colors.card, tags=tags)
        sheet.paint.disc(x + (wide - high / 2 if on else high / 2), middle, px(22),
                         KNOB if on else mix_color(fill, OFF_KNOB, .4) if dead else OFF_KNOB, over=fill, tags=tags)
        if not dead:
            sheet.click(tags[0], lambda: self.switch(key, on=not on))

    def stepper(self, sheet, key, limit, x, middle, room):
        """The limit between - and +, as wide as its longest value: the buttons stay below the pointer."""
        px, colors = self.owner.px, self.owner.palette
        button, sides = px(30), 2 * px(30 + 11)
        # The whole words down to a readable size, then the short ones.
        for brief, size in (*((False, size) for size in (13, 12, 11)), *((True, size) for size in range(13, 8, -1))):
            font, said = self.owner.font(size, "bold"), self.limit_words(key, limit, brief)
            every = {said, *(self.limit_words(key, stop, brief) for stop in SWITCH_STOPS[key])}
            wide = max(measure_money(sheet, font, each) for each in every) + sides
            if wide <= room:
                break
        sheet.paint.box(x, middle - px(18), x + wide, middle + px(18), px(18), colors.field, over=colors.card)
        draw_money(sheet, x + wide / 2, middle, said, font, mix_color(colors.text, colors.field, .1), anchor="center")
        sheet.said.append(said)
        long, thick = px(11), max(2, px(2))
        for direction, name, at in ((-1, "less", x + px(3) + button / 2), (1, "more", x + wide - px(3) - button / 2)):
            following = step_limit(key, limit, direction)
            # A unique's limit is a price: without prices it would do nothing.
            dead = following == limit or key == "uniques" and not self.prices
            tags = () if dead else (f"{key}:{name}",)
            fill = colors.field if dead else mix_color(colors.field, colors.text, .09)
            ink = mix_color(colors.field, colors.text, .25) if dead else colors.text
            sheet.paint.disc(at, middle, button, fill, over=colors.field, tags=tags)
            for width, height in ((long, thick), (thick, long))[:1 if direction < 0 else 2]:
                left, top = round(at - width / 2), round(middle - height / 2)
                sheet.create_rectangle(left, top, left + width, top + height, fill=ink, width=0, tags=tags)
            if not dead:
                sheet.click(tags[0], lambda following=following: self.switch(key, limit=following))

    def switch(self, key, **value):
        """Another switch or limit for a kind; what the three questions say anyway is left to them."""
        prices = self.prices

        def edit(plan):
            wanted, plan.switches[key] = replace(plan.switches[key], **value), Switch()
            auto = resolve(plan, prices).switches[key]
            plan.switches[key] = Switch(None if wanted.on == auto.on else wanted.on,
                                        None if wanted.limit == auto.limit else wanted.limit)

        self.touched = key
        self.state.change(edit)

    # What changes ---------------------------------------------------------------------------------------------

    def show_loot(self, ground):
        """The Divine Orb, then a drop of the card used last and what the slider decides about. The choice stays while
        the items and the ground do, so a drop fades where it lies."""
        state = self.state
        note = "" if state.ready else state.error or ("" if state.result is None else self.w(NO_LOOT))
        size = ground.winfo_width(), ground.winfo_height()
        found = tuple(drop.item for drop in state.drops), self.touched, size, self.owner.language
        if found != self.lying_for:
            self.lying_for, self.lying = found, self.choice(ground)
        ground.show([state.drops[index] for index in self.lying], None, note)

    def choice(self, ground):
        """The indexes of the drops that find room on the ground."""
        drops, kinds = self.state.drops, {}
        for index, drop in enumerate(drops[1:], 1):
            kinds.setdefault(kind(drop), []).append(index)
        chosen = [0] if drops else []
        for wanted in (self.touched, *LOOT):
            if kinds.get(wanted):
                tried = [*chosen, kinds[wanted].pop(0)]
                if ground.room_for([drops[index] for index in tried]) == len(tried):
                    chosen = tried
        return tuple(chosen)

    def resized(self, _event):
        """Another size has room for other drops: chosen anew once the window rests."""
        self.cancel()
        self.job = self.frame.after(REST + 10, self.rested)

    def rested(self):
        self.job = None
        self.show_loot(self.loot)

    def cancel(self):
        if self.job is not None:
            self.frame.after_cancel(self.job)
            self.job = None

    def sheets(self):
        return [self.top, *super().sheets()]

    def refresh(self):
        self.top.draw()
        super().refresh()

    def changed(self, what):
        """The scale and the cards follow at once, the loot when it is built."""
        self.top.draw()
        if self.drawn != self.drawn_for(self.settings()):
            self.left.draw()
        if what in ("loot", "show"):
            self.show_loot(self.loot)
