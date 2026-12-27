"""The head of the Atlas planner's page and the choice of another farm goal.

The head (Fabi, 22.12.2026: "Der Kopf ist gut aber die Namen neben den Ziel Items lassen wir weg … auch musst du
bedenken, dass es für Strategien mehr als 2 Farmen geben könnte") stands in one line: the farm shown, the other farms,
"Andere Ziele" and two buttons. How the farms share the line is worked out from their number (farm_places): wide cards,
then narrow ones, then small ones in two rows, at last "+3 weitere", which opens the goals. The goals take the place of
the columns: a card for each sub-tree with its own tree and its goals.
"""

from __future__ import annotations

import math

from poe2_atlas_looks import TREE_ART
from poe2_atlas_pieces import farm_chips, small_tree, text
from poe2_atlas_strategy_ui import target_art, targets_view
from poe2_atlas_tree import MAIN_TREE, TREE_ORDER, offered_goals
from poe2_language import display_label
from poe2_overlay_theme_art import mix_color

WIDE, SLIM, MINI = "wide", "slim", "mini"
FINDS = 4  # places for what the farm shown finds


def farm_places(room, farms, gap):
    """How farms [(wide, slim, mini) widths] share a room: (kind, [(column x, row, width)], how many are left over).
    row: 0 over the whole height, 1 the upper and 2 the lower half."""
    for index, kind in enumerate((WIDE, SLIM)):
        widths = [farm[index] for farm in farms]
        if sum(widths) + gap * (len(widths) - 1) <= room:
            starts = [sum(widths[:at]) + gap * at for at in range(len(widths))]
            return kind, [(x, 0, width) for x, width in zip(starts, widths)], 0
    width = min(room, max(farm[2] for farm in farms))
    columns = max(1, int((room + gap) // (width + gap)))
    count = len(farms)
    if math.ceil(count / 2) <= columns:
        return MINI, [((at // 2) * (width + gap), 0 if at == count - 1 and count % 2 else 1 + at % 2, width)
                      for at in range(count)], 0
    shown = 2 * columns - 1
    return MINI, [((at // 2) * (width + gap), 1 + at % 2, width) for at in range(shown + 1)], count - shown


def head_plan(room, full, short, farms, gap):
    """The head's line without its fixed cards: (whether the shown farm tells all, its width, kind, places, left
    over). full and short are the least widths of the shown farm with its whole text and without."""
    if not farms:
        return full <= room, room, WIDE, [], 0
    for whole, own in ((True, full), (False, short)):
        for index in ((0, 1) if whole else (1,)):
            widths = [farm[index] for farm in farms]
            others = sum(widths) + gap * (len(widths) - 1)
            if own + gap + others <= room:
                kind, places, over = farm_places(others, [(w, w, w) for w in widths], gap)
                return whole, room - gap - others, (WIDE, SLIM)[index], places, over
    least = max(farm[2] for farm in farms)
    kind, places, over = farm_places(max(least, room - short - gap), [(math.inf, math.inf, farm[2]) for farm in farms],
                                     gap)
    used = max(x + width for x, _row, width in places)
    return False, room - gap - used, kind, places, over


class Head:
    def __init__(self, page):
        self.page, self.owner = page, page.owner

    # What stands in it ------------------------------------------------------------------------------------------
    def shown(self):
        """The farm shown: its pictures with their names, name, chips, headline and the rest of its words."""
        owner, language = self.owner, self.owner.language
        entry, goal = owner.entry(), owner.farm_goal()
        if entry is not None:
            view = targets_view(owner.book, entry, language)
            finds = [(chip.art, chip.label) for chip in view["chips"]]
            if len(finds) > FINDS:
                # The rest by name behind the last place, never left out silently.
                rest = [name for _art, name in finds[FINDS - 1:]]
                finds = [*finds[:FINDS - 1], (f"+{len(rest)}", ", ".join(rest))]
            return {"finds": finds, "name": owner.farm_name(),
                    "chips": farm_chips(entry, language), "headline": view["headline"], "text": view["text"],
                    "more": text("source", language, status=owner.book.status_label(entry["status"], language))}
        if goal is not None:
            return {"finds": [(goal.icon, display_label(goal.labels, language))], "name": owner.farm_name(),
                    "chips": [{"text": owner.tree.tree_name(goal.tree, language), "art": TREE_ART[goal.tree]}],
                    "headline": "", "text": display_label(goal.summaries, language), "more": ""}
        return {"finds": [(TREE_ART[MAIN_TREE], "")], "name": owner.farm_name(), "chips": [],
                "headline": "", "text": text("own_tree", language), "more": ""}

    def others(self):
        return [entry for entry in self.owner.book.strategies if entry["id"] != self.owner.shown]

    # Drawing ----------------------------------------------------------------------------------------------------
    def draw(self, sheet, width):
        m, px = self.page.m, sheet.px
        high, gap = m.at(112, 88), m.at(12, 8)
        buttons, goals = m.at(206, 170), m.at(262, 160)
        info, others = self.shown(), self.others()
        sizes = [self.sizes(sheet, entry) for entry in others]
        full, short, finds = self.needs(sheet, info)
        if m.narrow:
            # Two lines: the farm shown with the buttons, below it the others.
            own = width - buttons - gap
            self.draw_shown(sheet, 0, 0, own, high, info, finds, full <= own)
            y, room, self.over = high + gap, width - goals - gap, 0
            if others:
                kind, places, self.over = farm_places(room, sizes, gap)
                self.draw_others(sheet, 0, y, high, others, kind, places, self.over)
                room = max(x + wide for x, _row, wide in places)
            self.draw_goals_card(sheet, room + gap if others else 0, y, width, high)
            self.draw_buttons(sheet, own + gap, 0, width, high)
            return y + high
        room = width - buttons - goals - 2 * gap
        whole, own, kind, places, over = head_plan(room, full, short, sizes, gap)
        self.over = over
        self.draw_shown(sheet, 0, 0, own, high, info, finds, whole)
        self.draw_others(sheet, own + gap, 0, high, others, kind, places, over)
        self.draw_goals_card(sheet, room + gap, 0, room + gap + goals, high)
        self.draw_buttons(sheet, width - buttons, 0, width, high)
        return high

    over = 0  # how many farms the head has no room for
    goal_high = 0  # how high a goal's row is

    def sizes(self, sheet, entry):
        """The widths of another farm's card: wide, narrow, small."""
        m, px, language = self.page.m, sheet.px, self.owner.language
        name, chips = self.owner.book.title(entry, language), farm_chips(entry, language)
        count = min(3, len(target_art(entry)))
        art = m.at(44, 38) + m.at(30, 26) * (count - 1) if count > 1 else m.at(60, 48)
        words = max(sheet.width_of(name, m.font(18, 17), "bold"),
                    sum(sheet.chip_size(chip) for chip in chips) + px(8) * (len(chips) - 1))
        first = sheet.chip_size(chips[0]) if chips else 0
        slim = max(self.two_lines(sheet, name, m.font(17, 16)), first)
        return (round(px(46) + art + words), round(m.at(52, 44) + px(36) + slim),
                round(max(m.at(36, 30) + px(30) + self.two_lines(sheet, name, 11),
                          m.at(36, 30) + px(36) + first)))

    @staticmethod
    def two_lines(sheet, name, size):
        """The least width in which a name stands in two lines."""
        words = name.split()
        return min((max(sheet.width_of(" ".join(words[:cut]), size, "bold"),
                        sheet.width_of(" ".join(words[cut:]), size, "bold")) for cut in range(1, len(words))),
                   default=sheet.width_of(name, size, "bold"))

    def needs(self, sheet, info):
        """(width of the shown farm's card with all its words, without its text, of its pictures alone)."""
        m, px = self.page.m, sheet.px
        picture, count = m.at(62, 50), len(info["finds"])
        finds = count * picture + (count - 1) * m.at(12, 8) + px(28) if count else 0
        if count and m.share > .5 and info["finds"][0][1]:
            finds = max(finds, sheet.width_of(text("find", self.owner.language), 11) + px(28))
        base = finds + m.at(48, 34)
        chips = sum(sheet.chip_size(chip) + px(10) for chip in info["chips"])
        words = " ".join(filter(None, (info["headline"], info["text"])))
        full = base + max(sheet.width_of(info["name"], m.font(28, 21), "bold") + px(8) + chips + px(26),
                          .56 * sheet.width_of(words, m.font(17, 15)))
        short = base + max(sheet.width_of(info["name"], m.font(25, 20), "bold") + px(34), chips,
                           sheet.width_of(info["headline"], m.font(17, 15), "bold"))
        return round(full), round(short), finds

    def draw_shown(self, sheet, x0, y0, width, high, info, finds, whole):
        """The farm shown on blue: what it finds, its name, its chips, what it is."""
        owner, m, px = self.owner, self.page.m, sheet.px
        colors, pad, pick = owner.palette, m.at(8, 6), owner.palette.pick
        sheet.tile(x0, y0, x0 + width, y0 + high, pick, 16)
        dark = mix_color(pick, colors.shell, .5)
        if finds:
            with sheet.on(pick):
                sheet.tile(x0 + pad, y0 + pad, x0 + pad + finds, y0 + high - pad, dark)
        picture, gap = m.at(62, 50), m.at(12, 8)
        arts = info["finds"]
        middle = y0 + high / 2
        with sheet.on(dark):
            if finds and m.share > .5 and arts[0][1]:
                sheet.line(x0 + pad + finds / 2, y0 + pad + px(16), text("find", owner.language), 11,
                           fill=mix_color(colors.text, dark, .2), align="center")
                middle = y0 + high - pad - picture / 2 - px(3)
            left = x0 + pad + (finds - len(arts) * picture - (len(arts) - 1) * gap) / 2 + picture / 2
            for index, (art, name) in enumerate(arts):
                ident, at = f"find:{index}", left + index * (picture + gap)
                if art.startswith("+"):
                    sheet.tile(at - picture / 2, middle - picture / 2, at + picture / 2, middle + picture / 2,
                               tags=(ident,))
                    sheet.line(at, middle, art, m.font(20, 17), "bold", align="center", tags=(ident,))
                else:
                    sheet.picture(art, at, middle, picture, tags=(ident,))
                if name:
                    sheet.tips[ident] = name, ""
        x = x0 + pad + finds + m.at(20, 14)
        room = x0 + width - x - m.at(18, 12)
        words = "\n".join(filter(None, (" ".join(filter(None, (info["headline"] and info["headline"] + ".",
                                                              info["text"]))), info["more"])))
        tip, words_of_tip = (info["name"], words), words
        chip_high = m.at(34, 28)
        with sheet.on(pick):
            if whole and sheet.step_of(m.font(28, 21), "bold") + px(4) + 2 * sheet.step_of(m.font(17, 15)) <= high:
                size = m.font(28, 21)
                name_high = sheet.step_of(size, "bold")
                parts = [(info["headline"] + ".", "bold", colors.text)] if info["headline"] else []
                if info["text"]:
                    parts.append((info["text"], "normal", mix_color(colors.text, pick, .18)))
                small = m.font(17, 15)
                total = name_high + px(4) + 2 * sheet.step_of(small)
                y = y0 + max(px(3), (high - total) / 2 - px(2))
                at = sheet.line(x, y + name_high / 2, info["name"], size, "bold") + px(16)
                for chip in info["chips"]:
                    at = sheet.chip(at, y + name_high / 2, chip["text"], height=100 * chip_high / px(100),
                                    **{key: chip[key] for key in ("tone", "art", "color") if key in chip}) + px(8)
                sheet.info(at + px(10), y + name_high / 2, pick, tip=tip)
                sheet.runs(x, y + name_high + px(4), room, parts, small)
                return
            size = sheet.fitting(info["name"], m.font(25, 20), room - px(30), least=11)
            lines = [sheet.step_of(size, "bold")]
            headline, small = info["headline"] or info["text"], m.font(17, 15)
            # A goal without a strategy has no headline: its words are plain text, as they are beside one.
            words = [(headline, "bold", colors.text) if info["headline"] else
                     (headline, "normal", mix_color(colors.text, pick, .18))]
            every = [(info["headline"] + ".", "bold", colors.text),
                     (info["text"], "normal", mix_color(colors.text, pick, .18))] \
                if info["headline"] and info["text"] else words
            beside = sheet.width_of(info["name"], size, "bold") + px(34) + sum(
                sheet.chip_size(chip) + px(8) for chip in info["chips"])
            # All of it in two or three lines below the name with its chips where it fits, a little smaller if need
            # be ...
            most, least = next(
                ((most, least) for most, least in ((2, 11), (3, 10)) if headline and beside <= room
                 and (fitted := sheet.runs_fit(room, every, small, most, least))[1][-1][1] < most
                 and lines[0] + px(4) + most * sheet.step_of(fitted[0], "bold") <= high - px(6)), (0, 11))
            if most or headline and sheet.runs_fit(room, words, small, 1, 11)[1][-1][1]:
                # ... else what counts most: more than a line of it stands there too, or behind the i.
                two = lines[0] + px(4) + 2 * sheet.step_of(11, "bold") <= high - px(6)
                words, most = every if most else words, most or (2 if two else 1)
                points, placed = sheet.runs_fit(room, words, small, most, least)
                if beside <= room and placed[-1][1] < most:
                    step = sheet.step_of(points, "bold")
                    y = y0 + max(px(3), (high - lines[0] - px(4) - most * step) / 2)
                    at = sheet.line(x, y + lines[0] / 2, info["name"], size, "bold") + px(12)
                    for chip in info["chips"]:
                        at = sheet.chip(at, y + lines[0] / 2, chip["text"], height=100 * chip_high / px(100),
                                        **{key: chip[key] for key in ("tone", "art", "color") if key in chip}) + px(8)
                    sheet.info(at + px(6), y + lines[0] / 2, pick, tip=tip)
                    sheet.runs(x, y + lines[0] + px(4), room, words, points, most=most, least=least)
                    return
                headline = ""
            lines += [sheet.step_of(small, "bold")] if headline else []
            # Large writing leaves the chips no room: the tip behind the i keeps them.
            chips = info["chips"] if sum(lines) + chip_high + px(8) <= high else ()
            if info["chips"] and not chips:
                tip = info["name"], " · ".join(chip["text"] for chip in info["chips"]) + "\n" + words_of_tip
            y = y0 + max(px(3), (high - sum(lines) - (chip_high + px(4) if chips else 0)) / 2)
            at = sheet.line(x, y + lines[0] / 2, info["name"], size, "bold")
            sheet.info(at + px(18), y + lines[0] / 2, pick, tip=tip)
            y += lines[0]
            if headline:
                sheet.runs(x, y, room, words, small, most=1, least=11)
                y += lines[1]
            if chips:
                at = x
                for chip in chips:
                    if at > x and at + sheet.chip_size(chip) > x + room:
                        break  # the tip behind the i keeps the rest
                    at = sheet.chip(at, y + px(4) + chip_high / 2, chip["text"], height=100 * chip_high / px(100),
                                    **{key: chip[key] for key in ("tone", "art", "color") if key in chip}) + px(8)

    def draw_others(self, sheet, x0, y0, high, farms, kind, places, over):
        gap = self.page.m.at(8, 6)
        half = (high - gap) / 2
        for index, (x, row, width) in enumerate(places):
            top = y0 if row < 2 else y0 + half + gap
            bottom = y0 + high if row != 1 else y0 + half
            if over and index == len(places) - 1:
                sheet.pill_card(x0 + x, top, x0 + x + width, bottom,
                                text("more_farms", self.owner.language, count=over),
                                self.page.toggle_goals)
                continue
            # The last of an odd number has the whole height: with its chip below the name.
            self.draw_farm(sheet, x0 + x, top, x0 + x + width, bottom, farms[index],
                           kind if row else SLIM if kind == MINI else kind)

    def draw_farm(self, sheet, x0, y0, x1, y1, entry, kind, *, chosen=False):
        """Another farm as a card; a click shows it."""
        owner, m, px, language = self.owner, self.page.m, sheet.px, self.owner.language
        ident, middle = f"farm:{entry['id']}", (y0 + y1) / 2
        name, chips, arts = owner.book.title(entry, language), farm_chips(entry, language), target_art(entry)[:3]
        fill = owner.palette.pick if chosen else sheet.ground
        sheet.tile(x0, y0, x1, y1, fill, 16 if y1 - y0 > px(60) else 12, tags=(ident,))
        with sheet.on(fill):
            if kind == WIDE:
                size = m.at(44, 38) if len(arts) > 1 else m.at(60, 48)
                x = x0 + px(14) + size / 2
                for index, art in enumerate(arts):
                    sheet.picture(art, x + index * m.at(30, 26), middle, size, tags=(ident,))
                x = x0 + px(28) + size + m.at(30, 26) * (len(arts) - 1)
                step, high = sheet.step_of(m.font(18, 17), "bold"), m.at(30, 27)
                top = middle - (step + px(6) + high) / 2
                sheet.line(x, top + step / 2, name, m.font(18, 17), "bold", tags=(ident,))
                for chip in chips:
                    x = sheet.chip(x, top + step + px(6) + high / 2, chip["text"], height=100 * high / px(100),
                                   **{key: chip[key] for key in ("tone", "art", "color") if key in chip}) + px(8)
            else:
                size = m.at(52, 44)
                if kind == MINI or chips and size + px(36) + sheet.chip_size(chips[0]) > x1 - x0:
                    size = m.at(36, 30)
                sheet.picture(arts[0] if arts else "", x0 + px(10) + size / 2, middle, size, tags=(ident,))
                x, room = x0 + px(20) + size, x1 - x0 - size - px(28)
                size = m.font(17, 16) if kind == SLIM else 11
                high = m.at(28, 25)
                words = sheet.step_of(size, "bold") * min(2, len(sheet.lines_of(name, size, room)))
                # With large writing the name may need the whole card; its chips stand in the tooltip, too.
                if kind == SLIM and chips and y1 - y0 > max(px(70), words + px(5) + high + px(8)):
                    top = middle - (words + px(5) + high) / 2
                    sheet.block_words(x, top + words / 2, name, size, room, tags=(ident,))
                    sheet.chip(x, top + words + px(5) + high / 2, chips[0]["text"], height=100 * high / px(100),
                               **{key: chips[0][key] for key in ("tone", "color") if key in chips[0]})
                else:
                    sheet.block_words(x, middle, name, size, room, least=9, high=y1 - y0, tags=(ident,))
        summary = targets_view(owner.book, entry, language)
        sheet.tips[ident] = name, "\n".join(filter(None, (summary["headline"], summary["text"],
                                                          " · ".join(chip["text"] for chip in chips))))
        sheet.click(ident, lambda: self.page.pick_farm(entry["id"]))
        # The card answers wherever one points at it, also on its chips.
        sheet.cover(ident, x0, y0, x1, y1)

    def draw_goals_card(self, sheet, x0, y0, x1, high):
        """"Andere Ziele" with the leagues' signs and the own tree; the way back while the goals show."""
        page, owner, m, px, language = self.page, self.owner, self.page.m, sheet.px, self.owner.language
        y1, middle, ident = y0 + high, y0 + high / 2, "goals"
        sheet.tile(x0, y0, x1, y1, None if page.goals_open else sheet.ground, 16, tags=(ident,))
        pad = m.at(16, 12)
        if page.goals_open:
            words = text("back" if m.share > .5 else "back_short", language)
            with sheet.on(sheet.lift()):
                sheet.sign("left", x0 + pad + px(12), middle, px(22), tags=(ident,))
                sheet.block_words(x0 + pad + px(34), middle, words, m.font(18, 17), x1 - x0 - 2 * pad - px(34),
                                  tags=(ident,))
            sheet.cover(ident, x0, y0, x1, y1)
            sheet.click(ident, page.toggle_goals)
            return
        full = m.share > .5
        size = sheet.fitting(text("other_goals", language), m.font(20, 18), x1 - x0 - 2 * pad - px(28))
        chip_high = m.at(30, 28)
        rows = [sheet.step_of(size, "bold"), *([m.at(26, 24)] if full else []), chip_high]
        space = (high - sum(rows)) / (len(rows) + 1)
        y = y0 + space
        sheet.line(x0 + pad, y + rows[0] / 2, text("other_goals", language), size, "bold", tags=(ident,))
        sheet.sign("down", x1 - pad - px(10), y + rows[0] / 2, px(20), tags=(ident,))
        y += rows[0] + space
        if full:
            icon = rows[1]
            step = (x1 - x0 - 2 * pad - icon) / (len(TREE_ORDER) - 1)
            for index, key in enumerate(TREE_ORDER):
                sheet.picture(TREE_ART[key], x0 + pad + icon / 2 + index * step, y + icon / 2, icon, tags=(ident,))
            y += icon + space
        sheet.cover(ident, x0, y0, x1, y1)
        sheet.click(ident, page.toggle_goals)
        own = text("free_plan", language)
        chip = {"text": own, "sign": "pencil"}
        points = 11
        while points > 9 and sheet.chip_size(chip, points) > x1 - x0 - 2 * pad + px(6):
            points -= 1
        chosen = owner.entry() is None and owner.farm_goal() is None
        sheet.chip(x0 + pad - px(2), y + chip_high / 2, own, sign="pencil", size=points,
                   height=100 * chip_high / px(100), command=lambda: owner.plan_freely(),
                   tone="blue" if chosen else "plain")

    def draw_buttons(self, sheet, x0, y0, x1, high):
        """Two buttons: what to do with the farm shown, and everything on Trade; the one that is next in sand."""
        owner, m, language = self.owner, self.page.m, self.owner.language
        gap = m.at(8, 6)
        half, size = (high - gap) / 2, m.font(18, 17)
        specs = []
        entry, goal = owner.entry(), owner.farm_goal()
        trade = (text("all_trade", language), owner.trade_all, "external", False, None)
        if entry is None and goal is None:
            specs.append((text("pick_farm", language), self.page.toggle_goals, "", False, None, "main"))
            if owner.device_plan() is not None:
                specs.append((*trade, "plain"))
        elif owner.current_step() is None if entry is not None else owner.round_done():
            specs += [(text("round", language), owner.next_round, "again", True,
                       (text("round", language), text("round_tip", language)), "main"), (*trade, "plain")]
        elif not owner.applied(entry) if entry is not None else not owner.goal_applied():
            # Taken, but its trees were changed: the button brings the farm's back.
            tip = (text("apply", language), text("apply_goal" if entry is None else "apply_again", language)) \
                if not owner.pending() else None
            specs += [(text("apply", language), owner.apply_shown, "", False, tip, "main"), (*trade, "plain")]
        else:
            specs += [(text("applied", language), None, "check", True, None, "good"), (*trade, "main")]
        if not owner.trade_open:
            specs = [spec for spec in specs if spec[1] != owner.trade_all]
        y = y0 if len(specs) > 1 else y0 + half / 2
        for label, command, sign, lead, tip, tone in specs:
            sheet.pill(x0, y, x1, label, command, tone=tone, size=size, height=half, sign=sign, lead=lead, tip=tip)
            y += half + gap

    # The goals --------------------------------------------------------------------------------------------------
    def draw_goals(self, sheet, width):
        """Every sub-tree with its own tree and its goals, the farms above them where the head has no room for all."""
        owner, m, px = self.owner, self.page.m, sheet.px
        gap, y = m.at(14, 10), 0
        if self.over:
            farms = owner.book.strategies
            columns = max(1, int((width + gap) // (px(224) + gap)))
            wide, high = (width - gap * (columns - 1)) / columns, m.at(96, 84)
            for index, entry in enumerate(farms):
                x, top = (index % columns) * (wide + gap), y + (index // columns) * (high + gap)
                self.draw_farm(sheet, x, top, x + wide, top + high, entry, SLIM, chosen=entry["id"] == owner.shown)
            y += math.ceil(len(farms) / columns) * (high + gap)
        columns = max(2, min(len(TREE_ORDER), int((width + gap) // (px(168) + gap))))
        # All goals without scrolling where a little less height for each does it; a page that scrolls saves nothing.
        rows = max(len(offered_goals(key, self.owner.state.goals.get(key, ""))) for key in TREE_ORDER) + 1
        fixed = 2 * m.at(12, 9) + m.at(36, 30) + px(22) + m.at(214, 150) - px(8)
        each, most = int((sheet.room - y - fixed) / rows) - px(8), m.at(60, 48)
        self.goal_high = min(most, each) if columns == len(TREE_ORDER) and each >= m.at(46, 40) else most
        wide = (width - gap * (columns - 1)) / columns
        for start in range(0, len(TREE_ORDER), columns):
            keys = TREE_ORDER[start:start + columns]
            last = start + columns >= len(TREE_ORDER)
            bottoms = [self.draw_tree_goals(sheet, index * (wide + gap), y, wide, key)
                       for index, key in enumerate(keys)]
            bottom = max(max(bottoms), sheet.room if last else 0)
            for index in range(len(keys)):
                x = index * (wide + gap)
                sheet.behind(x, y, x + wide, bottom, sheet.ground, 16)
            y = bottom + gap
        return y - gap

    def draw_tree_goals(self, sheet, x0, y0, width, key):
        """One sub-tree's card; returns the bottom of what it holds."""
        owner, m, px, language = self.owner, self.page.m, sheet.px, self.owner.language
        pad, icon = m.at(12, 9), m.at(36, 30)
        y = y0 + pad
        sheet.picture(TREE_ART[key], x0 + pad + icon / 2, y + icon / 2, icon)
        name = owner.tree.tree_name(key, language)
        room = width - 2 * pad - icon - px(12)
        sheet.line(x0 + pad + icon + px(12), y + icon / 2, name, sheet.fitting(name, m.font(20, 18), room), "bold")
        y += icon + px(10)
        tree = min(width - 2 * pad, m.at(214, 150))
        small_tree(sheet, key, x0 + width / 2, y + tree / 2, tree * .9, tree * .94)
        y += tree + px(12)
        state, free = owner.state, owner.entry() is None and owner.farm_goal() is None
        chosen = state.goals.get(key, "")
        # The temple's two strategies stand here as goals too.
        shown, served = owner.entry(), {owner.farm()}
        if shown is not None and shown.get("play"):
            served.add(shown["goal"]["atlas_goal"])
        rows = [("", text("free_plan", language), None, (text("free_plan", language), text("own_tree", language)))]
        rows += [(goal.key, display_label(goal.labels, language), goal.icon,
                  (display_label(goal.labels, language), display_label(goal.summaries, language)))
                 for goal in offered_goals(key, chosen)]
        high, art = self.goal_high, m.at(38, 32)
        for goal, label, ref, tip in rows:
            ident = f"goal:{goal or 'own:' + key}"
            # Blue is the farm goal alone, not what a strategy or another goal plans in the other trees.
            on = goal in served if goal else free and not chosen and key in (MAIN_TREE, owner.league_shown())
            fill = owner.palette.pick if on else sheet.lift()
            x = x0 + pad
            sheet.tile(x, y, x0 + width - pad, y + high, fill, tags=(ident,))
            if ref:
                sheet.picture(ref, x + px(10) + art / 2, y + high / 2, art, tags=(ident,))
            else:
                sheet.sign("pencil", x + px(10) + art / 2, y + high / 2, art * .6, tags=(ident,))
            sheet.block_words(x + px(20) + art, y + high / 2, label, m.font(17, 16), width - 2 * pad - art - px(32),
                              least=8, high=high - px(8), tags=(ident,))
            sheet.tips[ident] = tip
            sheet.click(ident, (lambda goal=goal: owner.choose_goal(goal)) if goal else
                        (lambda: owner.plan_freely(key)))
            y += high + px(8)
        return y - px(8) + pad
