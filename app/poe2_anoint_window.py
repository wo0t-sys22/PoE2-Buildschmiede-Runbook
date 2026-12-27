"""The amulet's anointments as a large window, in the look of the crafting workbench (Fabi, 24.12.2026).

Two ways through the same recipes: pick the notable and read which three liquid emotions it takes, or say which emotions
one owns and see what they are enough for. What one owns comes from the Delirium tab (Runbook key,
poe2_stash_value_ui) or a click on the emotion. The recipes are poe2_anoints'.
"""

from functools import partial
import tkinter as tk

from poe2_atlas_looks import linespace, measure
from poe2_build_import_interface_controls import PlanLooks
from poe2_build_import_interface_workspace import chrome_family, plan_palette, schmiedeplan_theme
from poe2_hotkeys import display_hotkey, reading_key
from poe2_language import display_label
from poe2_mod_icons import sign_icon
from poe2_overlay_controls import bind_own, brand_title, watch
from poe2_overlay_layout import text_share
from poe2_overlay_theme_art import mix_color
from poe2_sheet import HeadBar, Hint, KeptPlace, ModeTrack, Panel, SearchField, Sheet
from poe2_ssf import ssf_mode
from poe2_tool_dock import tool_window
import poe2_anoints as logic

TITLE = "Einflößungen", "Anointments", "Anointments"
FIND, OWN = "find", "own"
PAGE = 40  # rows drawn at once; a button at the end shows as many more
RECIPE_WIDTH = 460
MARKET_WAIT, MARKET_TRIES = 700, 45  # ms between looks at prices still on their way, and how many


class AnointWindow(KeptPlace):
    """app: the Runbook."""
    place_key = "anoint_window"
    first_size, least_size = (1400, 940), (1020, 680)

    def __init__(self, app, mode=FIND):
        self.app, self.jobs = app, {}
        self.load_place()
        self.window = tool_window(app)
        self.query = tk.StringVar(self.window)
        self.hint = Hint(self)
        self.mode, self.shown, self.chosen = mode, PAGE, None
        self.stock = logic.own_stock(app.prefs)
        self.reforge = app.prefs.get(logic.REFORGE_PREF) is not False
        self.prices, self.tries = logic.Prices(), 0
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.dress()
        self.place()
        self.build()
        self.window.bind("<Escape>", self.escape)
        for sequence in ("<Control-f>", "<Control-F>"):
            self.window.bind(sequence, lambda _event: self.search.focus_search())
        bind_own(self.window, "<Configure>", lambda: self.run("place", 600, self.remember_place))
        bind_own(self.window, "<Destroy>", self.gone)
        self.window.lift()
        self.looks.dress(self.window, caption=self.palette.bar)
        self.load_prices()

    # Helpers --------------------------------------------------------------------------------------------------

    def text(self, german, hybrid, english=None):
        return display_label((german, hybrid, english or hybrid), self.language)

    def font(self, size=10, weight="normal"):
        return self.family, self.looks.pt(max(1, round(size))), weight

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

    def gone(self):
        self.stop()
        self.hint.hide()

    def close(self):
        self.remember_place()
        self.window.destroy()
        if getattr(self.app, "anoint_window", None) is self:
            self.app.anoint_window = None

    def escape(self, _event=None):
        if self.query.get():
            self.query.set("")
        else:
            self.close()
        return "break"

    # Prices ---------------------------------------------------------------------------------------------------

    def load_prices(self):
        """The market's Delirium prices as loaded now; what is still on its way is looked at again a moment later."""
        market = getattr(self.app, "market", None)
        if market is None or ssf_mode(self.app.prefs):
            return
        from poe2_device_strip import trade_league

        online, waiting = getattr(self.app, "website_enabled", True) is True, False
        # The item check's league; the website has no prices for a private one, then those of the league it shows itself.
        for options in ({"league": trade_league(self.app)}, {"current": True}):
            try:
                state = market.get("Delirium", online=online, **options)
            except (OSError, ValueError):
                continue
            waiting = state.status == "loading"
            if state.snapshot is not None or waiting:
                prices = logic.Prices(state.snapshot)
                if prices.each != self.prices.each:
                    self.prices = prices
                    self.refresh()
                break
        self.tries += 1
        if waiting and self.tries < MARKET_TRIES:
            self.run("prices", MARKET_WAIT, self.load_prices)

    # Layout -----------------------------------------------------------------------------------------------------

    def style_key(self):
        return self.app.language, repr(self.app.theme), chrome_family(self.app), chrome_family(self.app, heading=True), \
            text_share(self.app)

    def dress(self):
        """Language, colours and fonts of the Runbook as they are now."""
        app = self.app
        self.styled, self.language = self.style_key(), app.language
        self.palette, self.family = plan_palette(schmiedeplan_theme(app.theme)), chrome_family(app)
        scale = max(1.0, self.window.winfo_fpixels("1i") / 96)
        self.looks = PlanLooks.of(self.window, self.palette, self.family, scale,
                                  heading_family=chrome_family(app, heading=True), native=getattr(app, "native", None),
                                  zoom=text_share(app))
        self.px = self.looks.px
        self.window.title(brand_title(display_label(TITLE, self.language)))
        self.window.configure(bg=self.palette.shell)

    def restyle(self):
        """Follows another language, theme or font; the search and the chosen recipe stay."""
        if not self.window.winfo_exists() or self.styled == self.style_key():
            return
        self.hint.hide()
        self.stop("search")
        self.content.destroy()
        self.dress()
        self.build()
        self.looks.dress(self.window, caption=self.palette.bar)

    def build(self):
        colors, px = self.palette, self.px
        content = self.content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        bar = HeadBar(content, self, display_label(TITLE, self.language), alone=True)
        self.brand, self.close_mark = bar.brand, bar.close_mark

        head = tk.Frame(content, bg=colors.shell)
        head.pack(fill="x", padx=px(26), pady=(px(16), px(14)))
        self.track = ModeTrack(head, self, (
            (FIND, self.text("Rezept suchen", "Rezept suchen", "Find a recipe")),
            (OWN, self.text("Mit meinen Emotionen", "Mit meinen Emotions", "With my emotions"))), self.set_mode)
        self.track.frame.pack(side="left")
        place = tk.Frame(head, bg=colors.shell, width=px(RECIPE_WIDTH), height=px(44))
        place.pack_propagate(False)
        place.pack(side="right")
        self.search = SearchField(place, self.looks, (
            self.text("Name oder Wirkung, etwa Blitzschaden", "Name oder Wirkung, etwa Lightning Damage",
                      "Name or effect, such as lightning damage"),
            self.text("Name oder Wirkung", "Name oder Wirkung", "Name or effect")), variable=self.query,
            on_clear=lambda: self.query.set(""))
        self.search.pack(fill="both", expand=True)

        self.owned = tk.Frame(content, bg=colors.shell)
        self.owned.pack(fill="x", padx=px(26))
        self.own_sheet = Sheet(self.owned, self, self.draw_owned, colors.shell)

        self.stage = stage = tk.Frame(content, bg=colors.shell)
        stage.pack(fill="both", expand=True, padx=px(26), pady=(0, px(20)))
        stage.grid_propagate(False)
        stage.rowconfigure(0, weight=1)
        stage.columnconfigure(0, weight=1)
        stage.columnconfigure(1, minsize=px(RECIPE_WIDTH))
        self.rows = Panel(stage, self, self.draw_rows)
        self.rows.grid(row=0, column=0, sticky="nsew")
        self.recipe = Panel(stage, self, self.draw_recipe)
        self.beside = None  # whether the recipe stands beside the rows
        watch(self.search, self.query, lambda *_: self.run("search", 120, self.searched))
        self.show_mode()
        self.find()
        self.show_recipe()

    def show_mode(self):
        self.track.show(self.mode)
        if self.mode == OWN:
            self.own_sheet.pack(fill="x", pady=(0, self.px(14)))
        else:
            self.own_sheet.pack_forget()
            self.owned.configure(height=1)  # an empty frame keeps the height of what stood in it

    def set_mode(self, mode):
        if mode != self.mode:
            self.mode = mode
            self.show_mode()
            self.searched()

    # What it shows ----------------------------------------------------------------------------------------------

    def find(self):
        """The rows of the search: the anoints one's emotions are enough for by their worth, the others by name with
        those no passive tree holds before them."""
        own = self.mode == OWN
        rows = logic.matches(self.query.get(), logic.possible(self.stock, self.reforge) if own else None)
        if own and self.prices:
            rows = sorted(rows, key=lambda row: -(self.prices.of(row.recipe) or 0))
        elif own:
            rows = sorted(rows, key=lambda row: -sum(row.recipe))
        elif not self.query.get().strip():
            rows = sorted(rows, key=lambda row: (not row.only, row.label(self.language).casefold()))
        self.found = rows
        if self.chosen not in rows:
            self.chosen = rows[0] if rows else None

    def searched(self):
        self.shown = PAGE
        self.find()
        self.rows.top()
        self.recipe.top()
        self.refresh()

    def show_recipe(self):
        """The recipe's card goes while no row is there to have one: an empty card beside an empty one says nothing."""
        beside = self.chosen is not None
        if beside == self.beside:
            return
        self.beside, px = beside, self.px
        self.stage.columnconfigure(1, minsize=px(RECIPE_WIDTH) if beside else 0)
        if beside:
            self.recipe.grid(row=0, column=1, sticky="nsew", padx=(px(16), 0))
        else:
            self.recipe.grid_remove()

    def refresh(self):
        self.find()
        self.show_recipe()
        self.rows.draw()
        self.recipe.draw()
        if self.mode == OWN:
            self.own_sheet.draw()

    def choose(self, row):
        self.chosen = row
        self.rows.draw()
        self.recipe.top()
        self.recipe.draw()

    def more(self):
        self.shown += PAGE
        self.rows.draw()

    def set_stock(self, stock):
        """Other emotions than before, read from the tab or clicked."""
        self.stock = stock
        self.app.save_preferences(**{logic.STOCK_PREF: dict(stock)})
        self.refresh()

    def show_stock(self):
        """The Delirium tab was read: its emotions and what they are enough for."""
        self.stock = logic.own_stock(self.app.prefs)
        self.set_mode(OWN)
        self.refresh()

    def switch_reforge(self):
        self.reforge = not self.reforge
        self.app.save_preferences(**{logic.REFORGE_PREF: self.reforge})
        self.refresh()

    def count(self, emotion, step):
        count = min(logic.MOST, max(0, self.stock.get(emotion.id, 0) + step))
        self.set_stock({**{key: value for key, value in self.stock.items() if key != emotion.id},
                        **({emotion.id: count} if count else {})})

    # Drawing ----------------------------------------------------------------------------------------------------

    def draw_owned(self, sheet, width):
        """All emotions with how many one owns; a click adds one, the small minus takes one off."""
        px, colors, names = self.px, self.palette, logic.emotions()
        gap = px(8)
        each = (width - gap * (len(names) - 1)) / len(names)
        size, high = min(px(54), each - px(20)), px(104)
        for place, emotion in enumerate(names):
            x, count, tag = place * (each + gap), self.stock.get(emotion.id, 0), f"own:{place}"
            fill = colors.tones["selected"][0] if count else colors.card
            sheet.paint.box(x, 0, x + each, high, px(14), fill, tags=(tag,))
            sheet.material(emotion.name, x + each / 2, px(14) + size / 2, size, shade=1 if count else .45, tags=(tag,))
            sheet.said.append(str(count))
            sheet.create_text(round(x + each / 2), round(high - px(18)), text=str(count), font=self.font(13, "bold"),
                              fill=colors.text if count else colors.muted, tags=(tag,))
            sheet.click(tag, partial(self.count, emotion, 1))
            price = self.prices.each.get(place)
            sheet.tips[tag] = (emotion.label(self.language), " · ".join(filter(None, (
                f"≈ {self.prices.text(price, self.language)}" if price else "",
                self.text("Klick: eine mehr", "Klick: eine mehr", "Click: one more")))))
            if count:
                less = f"less:{place}"
                sheet.paint.disc(x + each - px(15), px(15), px(20), mix_color(fill, colors.text, .16), over=fill,
                                 tags=(less,))
                sheet.create_text(round(x + each - px(15)), round(px(14)), text="−", font=self.font(12, "bold"),
                                  fill=colors.text, tags=(less,))
                sheet.click(less, partial(self.count, emotion, -1))
        chips = [{"text": self.text("3 zu 1 umschmieden", "3 zu 1 reforgen", "Reforge 3 to 1"), "sign": "check" if
                  self.reforge else "", "tone": "blue" if self.reforge else "plain", "command": self.switch_reforge,
                  "tip": self.bench_tip()}]
        if getattr(getattr(self.app, "native", None), "runeshape_reading", False):
            key = display_hotkey(reading_key(self.app), self.language == "en")
            if key:
                chips.append({"text": self.text(f"Deliriumfach öffnen und {key} drücken: liest alles ein",
                                                f"Delirium-Tab öffnen und {key} drücken: liest alles ein",
                                                f"Open the Delirium tab and press {key} to read them all"),
                              "sign": "inventory"})
        if self.stock:
            chips.append({"text": self.text("Leeren", "Leeren", "Clear"), "sign": "close",
                          "command": partial(self.set_stock, {})})
        return sheet.chips(0, width, high + px(12), chips)

    def bench_tip(self):
        return self.text("Schmiedemeister-Werkbank", "Forgemaster's Bench"), self.text(
            "Drei gleiche Emotionen werden dort zur nächstbesseren, bis zur Isolation. Die wirkungsvollen gibt es so "
            "nicht. Eingeschaltet zählt mit, was du so herstellen kannst.",
            "Drei gleiche Emotions werden dort zur nächstbesseren, bis Isolation. Die Potent Emotions gibt es so nicht. "
            "Eingeschaltet zählt mit, was du so herstellen kannst.",
            "Three of the same emotion become the next better one there, up to Isolation. Potent emotions cannot be made "
            "that way. Switched on, what you can make so counts too.")

    def draw_rows(self, sheet, width):
        px, colors, rows = self.px, self.palette, self.found
        if not rows:
            return self.draw_nothing(sheet, width)
        y = 0
        if self.mode == OWN:
            many = len(rows)
            y = sheet.words(px(6), y, self.text(
                f"{many} Einflößungen möglich" if many > 1 else "1 Einflößung möglich",
                f"{many} Anointments möglich" if many > 1 else "1 Anointment möglich",
                f"{many} anointments possible" if many > 1 else "1 anointment possible"), 14, "bold") + px(10)
        grouped = self.mode == FIND and not self.query.get().strip()
        for index, row in enumerate(rows[:self.shown]):
            if grouped and (index == 0 or rows[index - 1].only != row.only):
                y = sheet.words(px(6), y + (px(12) if index else 0), self.text(
                    "Gibt es nur auf dem Amulett", "Gibt es nur auf dem Amulet", "Only on an amulet") if row.only else
                    self.text("Auch im Passivbaum", "Auch im Passive Tree", "Also on the passive tree"),
                    14, "bold") + px(10)
            y = self.draw_row(sheet, width, y, index, row) + px(8)
        if len(rows) > self.shown:
            y = sheet.button(px(80), y + px(6), width - px(80), self.text(
                "Weitere anzeigen", "Weitere anzeigen", "Show more"), self.more, tone="plain", size=12, height=44)
        return y + px(10)

    def draw_row(self, sheet, width, y, index, row):
        """The notable with its effect, at the right the three emotions and what they cost."""
        px, colors, tag = self.px, self.palette, f"row:{index}"
        size, gap = px(40), px(4)
        cost = self.prices.of(row.recipe)
        right = width - px(16) - 3 * size - 2 * gap
        left, room = px(74), right - px(16) - px(74)
        top = y + px(12)
        chosen = row is self.chosen
        fill = colors.tones["selected"][0] if chosen else mix_color(colors.card, colors.text, .05)
        first = len(sheet.find_all())
        bottom = sheet.words(left, top, row.label(self.language), 13, "bold", width=room, limit=1, tags=(tag,))
        bottom = sheet.words(left, bottom + px(2), " · ".join(row.lines(self.language)), 10.5,
                             fill=mix_color(colors.text, fill, .3), width=room, limit=2, tags=(tag,))
        line = linespace(sheet, self.font(11, "bold"))
        bottom = max(bottom + px(12), y + px(12) + size + (line + px(6) if cost else 0) + px(10), y + px(70))
        words = sheet.find_all()[first:]
        sheet.paint.box(0, y, width - px(2), bottom, px(14), fill, tags=(tag,))
        for item in words:
            sheet.tag_raise(item)
        middle = (y + bottom) / 2
        sheet.art(row.icon, px(38), middle, px(50), tags=(tag,))
        supply = logic.supply(row.recipe, self.stock, self.reforge) if self.stock else logic.Supply({}, {})
        above = middle - ((line + px(6)) / 2 if cost else 0)
        for place, emotion in enumerate(row.recipe):
            x = right + place * (size + gap)
            sheet.material(logic.emotions()[emotion].name, x + size / 2, above, size,
                           shade=.45 if emotion in supply.missing else 1, tags=(tag,))
            if emotion in supply.made and emotion not in supply.missing:
                blue, ink = sheet.tone("blue", fill)
                sheet.paint.disc(x + px(6), above - size / 2 + px(6), px(24), mix_color(blue, ink, .16), over=fill,
                                 tags=(tag,))
                sheet.create_text(round(x + px(6)), round(above - size / 2 + px(6)), text="3:1", fill=ink,
                                  font=self.font(7.5, "bold"), tags=(tag,))
        if cost:
            sheet.words(right + (3 * size + 2 * gap) / 2, above + size / 2 + px(4),
                        f"≈ {self.prices.text(cost, self.language)}", 11, "bold", align="center", tags=(tag,))
        sheet.click(tag, partial(self.choose, row))
        return bottom

    def draw_nothing(self, sheet, width):
        px = self.px
        if self.query.get().strip():
            title, text = self.text("Nichts gefunden", "Nichts gefunden", "Nothing found"), self.text(
                "Anderes Wort versuchen, etwa Blitz oder Leben.", "Anderes Wort versuchen, etwa Lightning oder Life.",
                "Try another word, such as lightning or life.")
        elif self.stock:
            title, text = self.text("Reicht noch nicht", "Reicht noch nicht", "Not enough yet"), self.text(
                "Eine Einflößung braucht drei Emotionen.", "Ein Anointment braucht drei Emotions.",
                "An anointment takes three emotions.")
        else:
            title, text = self.text("Welche Emotionen hast du?", "Welche Emotions hast du?",
                                    "Which emotions do you own?"), self.text(
                "Oben anklicken, was du hast.", "Oben anklicken, was du hast.", "Click above what you own.")
        y = max(px(40), sheet.room / 2 - px(60))
        y = sheet.words(width / 2, y, title, 18, "bold", align="center", width=width - px(40))
        return sheet.words(width / 2, y + px(6), text, 12, fill=self.palette.muted, align="center",
                           width=width - px(40))

    def draw_recipe(self, sheet, width):
        """The chosen notable: what it does and its emotions in their order."""
        px, colors, row = self.px, self.palette, self.chosen
        if row is None:
            return 1
        sheet.art(row.icon, width / 2, px(48), px(84))
        y = sheet.words(width / 2, px(100), row.label(self.language), 18, "bold", align="center", width=width - px(20))
        y += px(14)
        soft = mix_color(colors.card, colors.text, .05)
        for line in row.lines(self.language):
            first = len(sheet.find_all())
            bottom = sheet.words(px(16), y + px(9), line, 11.5, width=width - px(34)) + px(9)
            words = sheet.find_all()[first:]
            sheet.paint.box(0, y, width - px(2), bottom, px(12), soft)
            for item in words:
                sheet.tag_raise(item)
            y = bottom + px(6)

        y += px(16)
        heading = self.text("Rezept", "Rezept", "Recipe")
        sheet.words(px(4), y, heading, 14, "bold")
        high = linespace(sheet, self.font(14, "bold"))
        sheet.info(px(4) + measure(sheet, self.font(14, "bold"), heading) + px(18), y + high * .55, colors.card, tip=(
            self.text("Die Reihenfolge zählt", "Die Reihenfolge zählt", "The order matters"), self.text(
                "Von links nach rechts in die drei Felder der Einflößung legen. Dieselben Emotionen in anderer "
                "Reihenfolge geben etwas anderes. Eine neue Einflößung ersetzt die alte.",
                "Von links nach rechts in die drei Felder legen. Dieselben Emotions in anderer Reihenfolge geben etwas "
                "anderes. Ein neues Anointment ersetzt das alte.",
                "Put them into the three slots from left to right. The same emotions in another order give something "
                "else. A new anointment replaces the old one.")))
        y += high + px(14)
        gap = px(8)
        each = (width - px(2) - 2 * gap) / 3
        left, supply = dict(self.stock), logic.supply(row.recipe, self.stock, self.reforge)
        makes = dict(supply.made)
        bottoms, tiles = [], []
        for place, index in enumerate(row.recipe):
            emotion, x = logic.emotions()[index], place * (each + gap)
            have = left.get(emotion.id, 0) > 0
            left[emotion.id] = left.get(emotion.id, 0) - 1
            made = not have and makes.get(index, 0) > 0
            if made:
                makes[index] -= 1
            first = len(sheet.find_all())
            sheet.paint.disc(x + px(18), y + px(18), px(22), mix_color(colors.card, colors.text, .16), over=soft)
            sheet.create_text(round(x + px(18)), round(y + px(18)), text=str(place + 1), font=self.font(10, "bold"),
                              fill=colors.text)
            sheet.material(emotion.name, x + each / 2, y + px(50), px(64), shade=1 if have or made or not self.stock else .5)
            bottom = sheet.words(x + each / 2, y + px(90), emotion.label(self.language), 11, "bold", align="center",
                                 width=each - px(12))
            if (price := self.prices.each.get(index)) is not None:
                bottom = sheet.words(x + each / 2, bottom + px(4), self.prices.text(price, self.language), 11,
                                     fill=mix_color(colors.text, soft, .2), align="center")
            if self.stock:
                word = (self.text("hast du", "hast du", "owned") if have else
                        self.text("umschmieden", "reforgen", "reforge") if made else
                        self.text("fehlt", "fehlt", "missing"))
                sheet.chip(x + (each - sheet.chip_size({"text": word}, 10)) / 2, bottom + px(18), word,
                           tone="good" if have else "blue" if made else "bad", size=10, height=26, over=soft)
                bottom += px(32)
            bottoms.append(bottom + px(12))
            tiles.append((x, sheet.find_all()[first:]))
        bottom = max(bottoms)
        for x, words in tiles:
            sheet.paint.box(x, y, x + each, bottom, px(14), soft)
            for item in words:
                sheet.tag_raise(item)
        y = bottom + px(14)
        if cost := self.prices.of(row.recipe):
            text = self.text("Zusammen", "Zusammen", "Together") + f" ≈ {self.prices.text(cost, self.language)}"
            chip = {"text": text}
            y = sheet.chips(0, width, y, [chip], align="center", size=13, height=38)
        if supply.made:
            y = self.draw_bench(sheet, width, y + px(20), supply.made)
        return y + px(8)

    def draw_bench(self, sheet, width, y, made):
        """What to reforge before, the lowest emotion first: "9 of these become 3 of those"."""
        px, colors, names = self.px, self.palette, logic.emotions()
        soft, font = mix_color(colors.card, colors.text, .05), self.font(14, "bold")
        heading = self.text("Vorher umschmieden", "Vorher reforgen", "Reforge first")
        sheet.words(px(4), y, heading, 14, "bold")
        high = linespace(sheet, font)
        sheet.info(px(4) + measure(sheet, font, heading) + px(18), y + high * .55, colors.card, tip=self.bench_tip())
        y += high + px(12)
        row, half = px(50), (width - px(2)) / 2
        for place, count in made.items():
            sheet.paint.box(0, y, width - px(2), y + row, px(12), soft)
            middle = y + row / 2
            sheet.said.append(f"{count * logic.REFORGED} > {count}")
            for right, index, many in ((half - px(30), place - 1, count * logic.REFORGED),
                                       (width - px(2) - px(30), place, count)):
                ident = f"bench:{place}:{index}"
                sheet.create_text(round(right - px(66)), round(middle), text=f"{many} ×", anchor="e",
                                  font=self.font(13, "bold"), fill=colors.text)
                sheet.material(names[index].name, right - px(32), middle, px(42), tags=(ident,))
                sheet.tips[ident] = names[index].label(self.language), ""
            sheet.paint.image(sign_icon(sheet, "right", px(18), colors.muted), half, middle)
            y += row + px(6)
        return y
