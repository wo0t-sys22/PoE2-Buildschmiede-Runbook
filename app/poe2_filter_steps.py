"""Pages of the item filter window (poe2_filter_window) that no tab leads to: what the search finds while the player
builds a filter, what to do in the game once it is saved (draft v5, Fabi's choice of 22.12.2026), and the two ways on
where there is no FilterBlade filter to adjust."""

from __future__ import annotations

import webbrowser

import poe2_filter_state
from poe2_atlas_looks import SAND, SAND_TEXT, SELECT, fit, linespace, measure
from poe2_filter_ground import NO_LOOT, FilterTab
from poe2_filter_loot import LYING
from poe2_filter_state import STAYS, base_words, class_words, item_art, plan_rule, plan_rule_words
from poe2_item_filter_rules import DIVINE, class_of_base
from poe2_item_filter_search import search
from poe2_item_filter_ui import text as filter_text
from poe2_mod_icons import sign_icon
from poe2_overlay_theme_art import mix_color
from poe2_sheet import GOOD, GOOD_FILL

TEXT = {
    "no_hit": ("Nichts gefunden. Probier eine Item-Klasse oder „Bögen weg“.",
               "Nichts gefunden. Probier eine Item Class oder „Bows weg“.",
               "Nothing found. Try an item class or “hide bows”."),
    "hide": ("Ausblenden", "Ausblenden", "Hide"),
    "show": ("Zeigen", "Zeigen", "Show"),
    "is_hidden": ("Ausgeblendet", "Ausgeblendet", "Hidden"),
    "is_shown": ("Wird gezeigt", "Wird gezeigt", "Shown"),
    "loot": ("So liegt deine Beute", "So liegt deine Beute", "How your loot lies"),
    "new_loot": ("Neue Beute", "Neue Beute", "New loot"),
    "open": ("Öffnen", "Öffnen", "Open"),
    "to_loot": ("In die Beute", "In die Beute", "Into the loot"),
    "kept": ("Beste bleiben: {names}", "Top-Bases bleiben: {names}", "Top bases stay: {names}"),
    "saved": ("Gespeichert", "Gespeichert", "Saved"),
    "choose": ("Einmal auswählen", "Einmal auswählen", "Choose it once"),
    "reload": ("Später nur neu laden", "Später nur neu laden", "Later just reload"),
    "path": ("Optionen · Spiel · Gegenstandsfilter", "Options · Game · Item Filter", "Options · Game · Item Filter"),
    "field": ("Gegenstandsfilter", "Item Filter", "Item Filter"),
    "is_done": ("Schon erledigt", "Schon erledigt", "Already done"),
    "first_time": ("Nur beim ersten Mal", "Nur beim ersten Mal", "Only the first time"),
    "every_time": ("Nach jeder Änderung", "Nach jeder Änderung", "After every change"),
    "no_folder": ("Der Spielordner „Path of Exile 2“ fehlt", "Der Spielordner „Path of Exile 2“ fehlt",
                  "The game folder “Path of Exile 2” is missing"),
    "start_once": ("Starte das Spiel einmal", "Starte das Spiel einmal", "Start the game once"),
    "build": ("Selber bauen", "Selber bauen", "Build my own"),
    "alone": ("Geht ohne FilterBlade", "Geht ohne FilterBlade", "Works without FilterBlade"),
    "export": ("Bei FilterBlade exportieren", "Bei FilterBlade exportieren", "Export at FilterBlade"),
    "export_how": ("Danach „Neu suchen“", "Danach „Neu suchen“", "Then “Search again”"),
    "export_tip": ("Lade deinen Filter bei FilterBlade in den Spielordner (Dokumente/My Games/Path of Exile 2) oder "
                   "synchronisiere ihn mit deinem Konto und starte das Spiel.",
                   "Lade deinen Filter bei FilterBlade in den Spielordner (Dokumente/My Games/Path of Exile 2) oder "
                   "sync ihn mit deinem Account und starte das Spiel.",
                   "At FilterBlade, download your filter into the game folder (Documents/My Games/Path of Exile 2), or "
                   "sync it to your account and start the game."),
    "pick_here": ("Hier einen wählen", "Hier einen wählen", "Choose one here"),
    "again": ("Neu suchen", "Neu suchen", "Search again"),
}
SHOWN = 10  # hits
FILTERBLADE = "https://www.filterblade.xyz/?game=Poe2"


class HitsPage(FilterTab):
    """What the search finds while the player builds a filter: a wish or an item to hide or show at one click."""

    def build(self):
        self.found = []
        self.frame.rowconfigure(0, weight=1)
        self.frame.columnconfigure(0, weight=830, uniform="half")
        self.frame.columnconfigure(1, weight=602, uniform="half")
        self.list = self.page(self.content)
        self.list.frame.grid(row=0, column=0, sticky="nsew", padx=(0, self.owner.px(4)))
        self.loot = self.ground(head=self.head)
        self.loot.grid(row=0, column=1, sticky="nsew")

    def head(self):
        return ({"text": self.w(TEXT["loot"])},
                {"text": self.w(TEXT["new_loot"]), "sign": "refresh", "side": "right", "command": self.state.new_loot})

    def hits(self):
        """[(hit, the plan's rule for it or None)] of the search; every rule once."""
        owner, state, seen, found = self.owner, self.state, set(), []
        source = state.source()
        document = state.owner.document(source) if source is not None else None  # for its best bases
        hits = search(owner.query, owner.language, document, limit=24, sections=False)
        # What has neither a price nor a picture hardly drops any more: behind everything else.
        hits.sort(key=lambda hit: hit.kind == "base" and not self.known(hit.rule))
        for hit in hits:
            rule = plan_rule(hit.rule) if hit.rule is not None else None
            if rule is not None and rule.key() not in seen:
                seen.add(rule.key())
                found.append((hit, rule))
            elif hit.rule is None and (hit.kind == "kind" or hit.target in (("option", "source"),
                                                                            ("option", "colors"))):
                found.append((hit, None))
        return found[:SHOWN]

    def known(self, rule):
        name, built = rule.bases[0], self.state.built
        return bool(item_art(name) or built is not None and built.prices.of(name))

    def standing(self, rule):
        """The rule of the plan that does just this already."""
        return next((old for old in self.state.plan.rules if old.enabled and old.key() == rule.key()
                     and old.level == rule.level and bool(old.keep) == bool(rule.keep)), None)

    def grant(self, rule):
        """Take the wish into the plan, or back out of it."""
        made = self.standing(rule)
        self.state.change(lambda plan: plan.drop(made.id) if made is not None else plan.put(rule))

    def to_loot(self, rule):
        """The base, or one of the class, among the loot, where its look has more than two states."""
        self.owner.end_search()
        self.owner.show_page("loot")
        self.owner.tab("loot").fetch(self.state.rule_example(rule),
                                     rule.rarities[0] if len(rule.rarities) == 1 else "")

    def go(self, hit):
        """Where a kind or an option lives while the filter is built."""
        what, value = (hit.target + (None,))[:2]
        self.owner.end_search()
        if what == "option":
            self.owner.open_colors() if value == "colors" else self.owner.open_menu()
        else:
            self.owner.show_page("prices")

    def content(self, sheet, width):
        px, colors, owner = self.owner.px, self.owner.palette, self.owner
        self.found = self.hits()
        if not self.found:
            sheet.paint.box(0, 0, width, sheet.room, px(18), colors.card, over=colors.shell)
            sheet.words(width / 2, sheet.room / 2 - px(30), self.w(TEXT["no_hit"]), 14, fill=colors.muted,
                        align="center", width=width - px(80))
            return sheet.room
        y, tall = 0, px(84)
        for hit, rule in self.found:
            middle = y + tall / 2
            sheet.paint.box(0, y, width, y + tall, px(18), colors.card, over=colors.shell)
            art, title, chips = "", hit.title, []
            if rule is not None:
                example = self.state.rule_example(rule)
                art = item_art(example, class_of_base(example))
                title = self.state.rule_title(rule) if hit.kind == "offer" else plan_rule_words(rule, owner.language)
                if hit.kind == "base" and hit.detail:
                    chips.append({"text": class_words(hit.detail, owner.language), "tone": "dim"})
                kept = [base_words(base, owner.language) for base in rule.keep]
                if kept:
                    names = ", ".join(kept[:3]) + (f" +{len(kept) - 3}" if len(kept) > 3 else "")
                    chips.append({"text": self.w(TEXT["kept"], names=names), "tone": "good"})
            sheet.paint.disc(px(48), middle, px(58), colors.field, over=colors.card)
            if art:
                sheet.art(art, px(48), middle, px(48))
            else:
                sign = "settings" if hit.kind == "option" else "inventory"
                sheet.paint.image(sign_icon(sheet, sign, px(26), colors.muted), px(48), middle)
            made = self.standing(rule) if rule is not None else None
            if rule is not None and rule.names == (DIVINE,):  # no rule may touch it
                title = base_words(DIVINE, owner.language)
                chip = {"text": self.w(STAYS), "tone": "dim", "sign": "locked"}
            elif rule is None:
                chip = {"text": self.w(TEXT["open"]), "command": lambda hit=hit: self.go(hit)}
            else:
                hide = rule.level == "hide"
                key = ("is_hidden" if hide else "is_shown") if made else ("hide" if hide else "show")
                chip = {"text": self.w(TEXT[key]), "tone": "blue" if made else "plain",
                        "sign": "check" if made else "", "command": lambda rule=rule: self.grant(rule)}
            left = width - px(20) - sheet.chip_size(chip, 13)
            sheet.chip(left, middle, chip.pop("text"), size=13, height=44, over=colors.card, **chip)
            if rule is not None and class_of_base(example) in LYING:
                chip = {"text": self.w(TEXT["to_loot"]), "tone": "dim", "command": lambda rule=rule: self.to_loot(rule)}
                left -= px(8) + sheet.chip_size(chip, 13)
                sheet.chip(left, middle, chip.pop("text"), size=13, height=44, over=colors.card, **chip)
            x, room = px(92), left - px(16) - px(92)
            line = linespace(sheet, owner.font(14, "bold"))
            if chips:
                sheet.words(x, y + px(12), title, 14, "bold", width=room, limit=1)
                sheet.chips(x, x + room, y + px(16) + line * 1.1, chips, size=10, height=24, over=colors.card)
            else:
                sheet.words(x, middle - line * .55, title, 14, "bold", width=room, limit=1)
            y += tall + px(10)
        return y

    def changed(self, what):
        if what in ("plan", "show"):
            self.list.draw()
        if what in ("loot", "show"):
            self.show_loot(self.loot)


class EmptyPage(FilterTab):
    """ "FilterBlade anpassen" without a FilterBlade filter: build one's own, or get one there."""

    def build(self):
        self.ways = self.page(self.content, gutter=False)
        self.ways.frame.pack(fill="both", expand=True)

    def to_choose(self, sheet, width):
        """Filters are there, the game has none of them chosen: choose it there, or here."""
        px, colors, owner = self.owner.px, self.owner.palette, self.owner
        height, why = max(px(400), sheet.room), owner.owner.why
        sheet.paint.box(0, 0, width, height, px(18), colors.card, over=colors.shell)
        y = max(px(24), height / 2 - px(130))
        y = sheet.words(width / 2, y, filter_text(why, owner.language), 17, "bold", align="center",
                        width=width - px(60)) + px(8)
        y = sheet.words(width / 2, y, filter_text(why + "_hint", owner.language), 13, align="center",
                        width=width - px(60), fill=colors.muted) + px(26)
        wide = px(300)
        left, below = (width - wide) / 2, y + px(62)
        sheet.button(left, y, left + wide, self.w(TEXT["pick_here"]), lambda: owner.open_menu(
            (round(sheet.winfo_rootx() + left), round(sheet.winfo_rooty() + below))), tone="main", size=14, height=56)
        chip = {"text": self.w(TEXT["again"]), "sign": "refresh"}
        start = (width - sheet.chip_size(chip, 12)) / 2
        sheet.chip(start, y + px(98), chip["text"], sign="refresh", size=12, height=40, over=colors.card,
                   command=owner.refresh)
        return height

    def content(self, sheet, width):
        if self.owner.to_choose():
            return self.to_choose(sheet, width)
        px, colors, owner = self.owner.px, self.owner.palette, self.owner
        height, missing = max(px(400), sheet.room), owner.owner.folder() is None
        sheet.paint.box(0, 0, width, height, px(18), colors.card, over=colors.shell)
        tall = px(290)
        y = max(px(24), (height - tall - px(130)) / 2)
        y = sheet.words(width / 2, y, self.w(TEXT["no_folder"] if missing else NO_LOOT), 17, "bold", align="center",
                        width=width - px(60)) + px(24)
        gap = px(14)
        wide = min(px(430), (width - px(80) - gap) / 2)
        left = (width - 2 * wide - gap) / 2
        ways = (("build", "Divine Orb", {"text": self.w(TEXT["alone"]), "tone": "good"}, "main",
                 lambda: owner.set_mode("build")),
                ("export", "Chaos Orb", {"text": self.w(TEXT["start_once" if missing else "export_how"]),
                                         "tip": ("", self.w(TEXT["export_tip"]))}, "plain",
                 lambda: webbrowser.open(FILTERBLADE)))
        if not poe2_filter_state.OWN_FILTER:
            ways = ((*ways[1][:3], "main", ways[1][4]),)
            left = (width - wide) / 2
        for index, (key, art, chip, tone, command) in enumerate(ways):
            x = left + index * (wide + gap)
            middle = x + wide / 2
            sheet.paint.box(x, y, x + wide, y + tall, px(16), colors.field, over=colors.card)
            sheet.art(item_art(art), middle, y + px(74), px(96))
            sheet.button(x + px(22), y + px(146), x + wide - px(22), self.w(TEXT[key]), command, tone=tone, size=14,
                         height=56)
            start = middle - sheet.chip_size(chip, 12) / 2
            sheet.chip(start, y + px(246), chip.pop("text"), size=12, height=36, over=colors.field, **chip)
        chip = {"text": self.w(TEXT["again"]), "sign": "refresh"}
        start = (width - sheet.chip_size(chip, 12)) / 2
        sheet.chip(start, y + tall + px(42), chip["text"], sign="refresh", size=12, height=40, over=colors.card,
                   command=owner.refresh)
        return height


class DonePage(FilterTab):
    """What happens after "Im Spiel benutzen": saved, chosen once in the game, later only reloaded."""

    def build(self):
        self.steps = self.page(self.content, gutter=False)
        self.steps.frame.pack(fill="both", expand=True)

    def content(self, sheet, width):
        px, active = self.owner.px, self.state.in_game()
        gap, height = px(14), max(px(380), min(px(640), sheet.room))
        wide = (width - 2 * gap) / 3
        steps = (("saved", self.saved, "is_done", True),
                 ("choose", self.choose, "is_done" if active else "first_time", active),
                 ("reload", self.reload, "every_time", False))
        for index, (title, draw, chip, good) in enumerate(steps):
            self.card(sheet, index * (wide + gap), wide, height, index + 1, self.w(TEXT[title]), draw,
                      self.w(TEXT[chip]), good)
        return height

    def card(self, sheet, x, width, height, number, title, draw, chip, good):
        px, colors = self.owner.px, self.owner.palette
        sheet.paint.box(x, 0, x + width, height, px(18), colors.card, over=colors.shell)
        size, middle = 15, px(40)
        while size > 10 and measure(sheet, self.owner.font(size, "bold"), title) > width - px(96):
            size -= 1
        font = self.owner.font(size, "bold")
        left = x + (width - measure(sheet, font, title) - px(44)) / 2
        sheet.paint.disc(left + px(16), middle, px(32), mix_color(colors.card, colors.text, .12), over=colors.card)
        sheet.create_text(round(left + px(16)), middle, text=str(number), fill=colors.text,
                          font=self.owner.font(12, "bold"))
        sheet.said.append(title)
        sheet.create_text(round(left + px(44)), middle, text=title, anchor="w", fill=colors.text, font=font)
        x0, y0, x1, y1 = x + px(22), px(74), x + width - px(22), height - px(70)
        sheet.paint.box(x0, y0, x1, y1, px(14), colors.shell, over=colors.card)
        draw(sheet, x0 + px(18), y0, x1 - px(18), y1)
        entry = {"text": chip, "tone": "good" if good else "plain", "sign": "check" if good else ""}
        left = x + (width - sheet.chip_size(entry, 12)) / 2
        sheet.chip(left, height - px(35), entry.pop("text"), size=12, height=36, over=colors.card, **entry)

    def saved(self, sheet, x0, y0, x1, y1):
        px, middle = self.owner.px, (x0 + x1) / 2
        size = min(px(120), (y1 - y0) * .4)
        line = linespace(sheet, self.owner.font(16, "bold")) * 1.1
        top = (y0 + y1 - size - px(16) - line) / 2
        sheet.paint.disc(middle, top + size / 2, size, GOOD_FILL, over=self.owner.palette.shell)
        sheet.paint.image(sign_icon(sheet, "check", round(size * .56), GOOD), middle, top + size / 2)
        sheet.words(middle, top + size + px(16), self.state.file_name(), 16, "bold", align="center", width=x1 - x0,
                    limit=1)

    def entry(self, sheet, x0, y, x1, text, chosen):
        px, colors = self.owner.px, self.owner.palette
        sheet.paint.box(x0, y, x1, y + px(46), px(10), SELECT if chosen else colors.field, over=colors.shell)
        sheet.said.append(text)
        font = self.owner.font(13, "bold")
        sheet.create_text(round(x0 + px(18)), round(y + px(23)), anchor="w", fill=colors.text, font=font,
                          text=fit(sheet, font, text, x1 - x0 - px(30)))
        return y + px(54)

    def choose(self, sheet, x0, y0, x1, y1):
        """The game's list of filters, this one chosen."""
        px, muted = self.owner.px, self.owner.palette.muted
        line = linespace(sheet, self.owner.font(12)) * 1.1
        names = self.state.listed(max(3, min(8, int((y1 - y0 - line - px(90)) // px(54)))))
        y = (y0 + y1 - line - px(10) - len(names) * px(54) + px(8)) / 2
        y = sheet.words(x0 + px(4), y, self.w(TEXT["path"]), 12, fill=muted, width=x1 - x0, limit=1) + px(10)
        for index, name in enumerate(names):
            y = self.entry(sheet, x0, y, x1, name, not index)

    def reload(self, sheet, x0, y0, x1, y1):
        """The game's field with its reload button."""
        px, muted = self.owner.px, self.owner.palette.muted
        line, knob = linespace(sheet, self.owner.font(12)) * 1.1, px(58)
        y = (y0 + y1 - line - px(10) - px(46)) / 2
        y = sheet.words(x0 + px(4), y, self.w(TEXT["field"]), 12, fill=muted, width=x1 - x0, limit=1) + px(10)
        self.entry(sheet, x0, y, x1 - knob - px(12), self.state.file_name(), True)
        middle = y + px(23)
        sheet.paint.box(x1 - knob, middle - knob / 2, x1, middle + knob / 2, px(12), SAND,
                        over=self.owner.palette.shell)
        sheet.paint.image(sign_icon(sheet, "refresh", px(30), SAND_TEXT), x1 - knob / 2, middle)
