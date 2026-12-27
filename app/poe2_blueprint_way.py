"""The reading view's first tab, "Dein Weg": what is new in the phase and what to do next (draft A, Fabi 22.12.2026).

Its page has the phase in two sentences on the left, on the right the up to three big things that are new as cards to
tick, the rest of the gear below them and the way through all phases. "Im Baum zeigen" turns the page into the passive
tree with the points the phase takes back and sets (TreeMap).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
import math
import re
import tkinter as tk

from poe2_atlas_looks import linespace, measure, wrap_money
from poe2_blueprint_art import disc, picture
from poe2_blueprint_data import Step, shorten
from poe2_blueprint_match import telling_mods, wish_label
from poe2_blueprint_pieces import SHARP, PlanTab, brief, fitting, item_art, pill, pill_width, set_name, shown_name, wish
from poe2_build_art import _png, backdrop_icon, build_icon
from poe2_build_items import RARITIES
from poe2_build_tree_ui import BACKDROP_COVER, _arc, _edge_key, _edge_walks, _geometry, _orbits, ascendancy_points
from poe2_mod_icons import sign_icon
from poe2_money import money_art
from poe2_overlay_theme_art import mix_color
from poe2_price_verdict import currency_name
from poe2_sheet import ART_LIMIT, DONE_FILL, GOOD, REST, Sheet, window_rests
from poe2_tree_versions import planner_tree

SIDE = 400  # the column on the left
WIDE = 1180  # from this width of the tab on it has its full width, below it a third and at least NARROW_SIDE
NARROW_SIDE = 290
GAP = 18
COLUMNS = 760  # from this width on the cards stand side by side
ESSENCE = re.compile(r"\b(?:(?:Lesser|Greater|Perfect) )?Essence of (?:the )?\w+")
# How a page makes room in a low window, one step after the other, so that the way through the phases stays in sight.
FULL, REST_AS_CHIP, TIGHT, NO_VARIANTS = range(4)
# The new, kept and returned passives of a phase in the tree.
NEW, KEPT, GONE = "#8fbdee", "#cdd1d6", "#bb655c"
NEW_DISC, GONE_DISC = ("#36506d", "#cfe4fa"), ("#4a2a27", "#f0b3ac")
MAP_GROUND, MAP_LINE, MAP_DOT = "#14161a", "#2a2d32", "#3a3e44"
NAME = "#ece8e0"
SCOPE_PATHS = {"main": "main", "weaponSet1": "I", "weaponSet2": "II", "ascendancy": "asc"}


@dataclass(frozen=True)
class Card:
    """One of the big things of a phase, as the page shows it."""
    step: Step
    kind: str
    title: str
    strong: str = ""  # its best modifier
    line: str = ""  # a whole text: the card shows as much of it as stays a sentence
    short: str = ""  # instead of the line where that is too long
    tip: str = ""  # what a line cut short says in full
    gems: tuple = ()
    chips: tuple = ()
    more: dict | None = None  # the other skills: their number, their pictures and their names
    button: str = ""
    sign: str = ""  # behind the button's text
    command: object = None
    look: object = None  # what a click on the picture does


class WayTab(PlanTab):
    def build(self):
        colors, px = self.owner.palette, self.owner.px
        self.tree = None  # the page with the passive tree, made when it is first asked for
        self.tree_open = self.all_goals = False
        self.best = {}  # (phase, slot): the modifiers an item is bought for
        self.level, self.levels = FULL, {}  # how tight the page is, and what a phase needed at a size
        self.page = tk.Frame(self.frame, bg=colors.shell)
        self.page.pack(fill="both", expand=True)
        self.side = tk.Frame(self.page, bg=colors.shell, width=px(SIDE))
        self.side.pack(side="left", fill="y")
        self.side.pack_propagate(False)
        self.phase_page = self.bare(self.draw_phase, self.side)
        self.news_page = self.bare(self.draw_news, self.page)
        # The gutter of the left column's scrollbar is a part of the gap (the tree's page has the same edges).
        self.news_page.pack(side="left", fill="both", expand=True, padx=(px(GAP - 10), 0))
        self.phase_page.pack(fill="both", expand=True)
        self.frame.bind("<Configure>", self.resized, add="+")

    def bare(self, content, parent):
        """A panel without a card around it: its sheet reaches the edges and lies on the window's ground."""
        panel = self.panel(content, parent=parent, ground=self.owner.palette.shell)
        panel.body.pack_configure(padx=0, pady=0)
        panel.scroll.frame.pack_configure(padx=0)
        return panel

    def side_width(self, width):
        px = self.owner.px
        return px(SIDE) + px(10) if width >= px(WIDE) else max(px(NARROW_SIDE), round(width * .33))

    def resized(self, event):
        width = self.side_width(event.width)
        if int(self.side["width"]) != width:
            self.side.configure(width=width)
            if self.tree is not None:
                self.tree.side.configure(width=width - self.owner.px(10))

    def refresh(self):
        if self.tree_open and not self.phase.nodes:
            self.show_page()
        if self.tree_open:
            self.tree.show()
        else:
            self.phase_page.draw()
            self.news_page.draw()

    def reveal(self, section, target=None, tree_scope=None):
        if section != "passives" or not self.phase.nodes:
            return False
        if target is not None and str(target) not in planner_tree()["nodes"]:
            return False
        self.open_tree(None if target is None else str(target), asc=SCOPE_PATHS.get(tree_scope) == "asc")
        return True

    # What the phase brings ---------------------------------------------------------------------------------------

    def passed(self, index):
        """Whether the player is through with a phase: everything ticked, or the character is beyond it."""
        here = self.owner.here
        return self.owner.data.phase_done(index) or here is not None and index < here

    def tick(self, step, value):
        self.owner.set_done(step.id, value)

    def show_character(self, section, target):
        """The same thing with everything about it, in "Dein Charakter"."""
        self.owner.pick("character").reveal(section, target)

    def cards(self, news):
        kinds = {"skill": self.skill_card, "tree": self.tree_card, "gear": self.gear_card}
        cards = [kinds[step.kind](step) for step in news.steps]
        # The skills without a card of their own stand on the last skill's, and so do the ones that go.
        shown = {step.id for step in news.steps}
        others = [row for row in news.skills if f"skill:{row.skill.id}" not in shown]
        last = max((index for index, card in enumerate(cards) if card.step.kind == "skill"
                    and card.step.news.change != "gone"), default=None)
        if last is not None and (others or news.gone):
            more, chips = self.other_skills(others) if others else None, ()
            if names := list(dict.fromkeys(row.skill.name for row in news.gone)):
                chips = ({"text": self.owner.text(f"{len(names)} {'fällt' if len(names) == 1 else 'fallen'} weg",
                                                  f"{len(names)} to drop"),
                          "tip": (self.owner.text("Brauchst du nicht mehr", "You no longer need"), "\n".join(names))},)
            cards[last] = replace(cards[last], more=more, chips=chips)
        return cards

    def other_skills(self, rows):
        """The skills of a phase that have no card: their number, a few pictures and their names by what they need."""
        text, count = self.owner.text, len(rows)
        heads = {"new": text("Dazu kommen", "Also new"), "supports": text(
                     "Neue Unterstützungen für", "New supports for", "Neue Supports für"),
                 "prepare": text("Zum Vorbereiten", "To prepare")}
        tip = [(head, "\n".join(names)) for change, head in heads.items()
               if (names := dict.fromkeys(row.skill.name for row in rows if row.change == change))]
        tip = (tip[0][0], "\n\n".join((tip[0][1], *("\n".join(part) for part in tip[1:]))))
        label = text(f"und {count} weitere {'Fertigkeit' if count == 1 else 'Fertigkeiten'}",
                     f"and {count} more {'skill' if count == 1 else 'skills'}",
                     f"und {count} {'weiterer Skill' if count == 1 else 'weitere Skills'}")
        return {"text": label, "tip": tip, "gems": tuple(row.skill.gem for row in rows),
                "command": lambda: self.show_character("skills", rows[0].skill.id)}

    def skill_card(self, step):
        owner, text = self.owner, self.owner.text
        skill, change = step.news.skill, step.news.change
        button, note = text("Hab ich", "Got it"), " ".join(skill.gem.note.split())
        if change == "gone":
            line = text("Vorerst ausschalten", "Switch it off for now") if any(
                skill.id == row.id for row in self.phase.skills) else \
                text("Nicht mehr nötig, du kannst sie herausnehmen", "No longer needed, you can take it out")
            button = text("Erledigt", "Done")
        elif change == "prepare":
            line = text("Schon vorbereiten, aber noch nicht einschalten", "Prepare it, but do not switch it on yet")
        elif note:
            line = note
        elif change == "supports":
            line = text("Neue Unterstützungen einsetzen", "Socket the new supports", "Neue Supports einsetzen")
        elif node := self.source(skill):
            line = text(f"Kommt mit {node.name} in der Aszendenz", f"Comes with {node.name} in the Ascendancy")
        else:
            line = skill.gem.text
        return Card(step, text("Fertigkeit", "Skill"), skill.name, line=line, tip=note or skill.gem.text,
                    gems=step.news.added, button=button, command=lambda: self.tick(step, True),
                    look=lambda: self.show_character("skills", skill.id))

    def source(self, skill):
        """The passive of the ascendancy that grants a skill."""
        phase = self.phase
        nodes = (phase.node(ident) for ident, path in phase.nodes.items() if path == "asc")
        return next((node for node in nodes if any(line.endswith(": " + skill.name) for line in node.lines)), None)

    def tree_card(self, step):
        text, change = self.owner.text, step.news
        names = [node.name for node in self.goals(change)[0][:2] or self.leaves(change)]
        towards = [text(f"Hin zu {each}", f"Towards {each}") for each in
                   (f" {text('und', 'and')} ".join(names), names[0] if names else "") if each]
        given, back, added, _taken = self.points(change)
        chips = [{"text": label} for count, label in (
            (back, text(f"{back} zurück", f"Refund {back}")),
            (given, text(f"{given} setzen", f"Allocate {given}")),
            (added, text(f"{added} Aszendenz", f"{added} Ascendancy"))) if count]
        return Card(step, text("Passivbaum", "Passives", "Passives"), self.tree_title(change),
                    line=towards[0] if towards else "", short=towards[-1] if towards else "", chips=tuple(chips),
                    button=text("Im Baum zeigen", "Show in the tree"), command=self.open_tree, look=self.open_tree)

    def leaves(self, change):
        """The last new passive of a phase without a new notable, unless it only gives an attribute."""
        nodes = [self.phase.node(ident) for ident in change.added if ident not in change.ascendancy]
        return [node for node in nodes if node.kind != "attribute"][-1:]

    def tree_title(self, change):
        if not change:
            return self.owner.text("Dein Passivbaum", "Your passive tree")
        return self.owner.text("Baum umbauen", "Rework the tree") if change.removed else \
            self.owner.text("Punkte setzen", "Spend your points")

    @staticmethod
    def points(change):
        """(set, taken back, set in the ascendancy, taken back there) of a phase's points."""
        nodes = planner_tree()["nodes"]
        inside = [ident for ident in change.removed if nodes.get(ident, {}).get("asc")]
        return change.points, change.returned, ascendancy_points(change.ascendancy, nodes), \
            ascendancy_points(inside, nodes)

    @staticmethod
    def goals(change):
        """(goals of the tree, goals of the ascendancy)."""
        inside = set(change.ascendancy)
        return ([node for node in change.goals if node.id not in inside],
                [node for node in change.goals if node.id in inside])

    def gear_card(self, step):
        text, item = self.owner.text, step.news.item
        wanted = self.wanted(step.news)
        chips = [{"text": item.label}]
        if item.rarity == "unique":
            chips.append({"text": text(*RARITIES["unique"][:2]), "color": item.color})
        if item.level and item.level > 1:
            chips.append({"text": text(f"ab Level {item.level}", f"from level {item.level}")})
        for name in dict.fromkeys(found[0] for line in item.priorities if (found := ESSENCE.search(line))):
            chips.append({"text": currency_name(name, self.owner.language), "art": money_art(name)})
        return Card(step, text("Ausrüstung", "Gear", "Gear"), shown_name(item), strong=wanted[0] if wanted else "",
                    line=wanted[1] if len(wanted) > 1 else "", chips=tuple(chips),
                    button=text("Auf Trade suchen", "Search on Trade"), sign="external",
                    command=lambda: self.owner.open_trade(item), look=lambda: self.show_character("craft", item.slot))

    def wanted(self, news):
        """The two modifiers an item is bought for: its own with their values, else the ones the guide names."""
        item, key = news.item, (self.owner.phase, news.item.slot)
        if key not in self.best:
            found = []
            if item.wanted and item.rarity != "unique":
                mods = telling_mods(self.phase, item)
                if news.before and news.change == "better":  # the second line is what makes it better
                    known = {mod.english for mod in news.before.wanted}
                    mods = mods[:1] + sorted(mods[1:], key=lambda mod: mod.english in known)
                found = [mod.text for mod in mods]
            elif item.rarity != "unique":
                found = [label for line in self.priorities(item) if (label := wish_label(line, self.owner.language))]
            self.best[key] = tuple(dict.fromkeys(found))[:2]
        return self.best[key]

    def priorities(self, item):
        """The lines the guide looks for at an item in English, where the catalogue finds them: the part before a
        remark of the author, which the tooltip has in full."""
        rows = self.phase.stat_priorities.get(item.slot) or ()
        lines = [(row.get("textI18n") or {}).get("en") or row.get("text") or "" for row in rows
                 if isinstance(row, dict)]
        return [line.split(" · ")[0] for line in lines]

    def item_tip(self, item):
        """Everything about an item: its lines and below them what the guide says in its own words."""
        lines = [mod.text for mod in item.mods]
        said = [line for text in item.priorities if (line := wish(text)) and "…" not in line]
        if said:
            lines += ["", self.owner.text("Der Guide achtet auf:", "The guide looks for:"), *said]
        return shown_name(item), "\n".join((item.label, *lines))

    def play_text(self):
        """How the phase is played: the order of the skills, else the guide's own words."""
        phase, rows = self.phase, []
        for rotation in phase.rotations:
            names = [name for step in rotation.steps if (name := " + ".join(gem.name for gem in step.gems))]
            names = [name for index, name in enumerate(names) if not index or name != names[index - 1]]
            if names:
                rows.append(f"{rotation.title}\n" + "\n".join(f"{place}.  {name}" for place, name in
                                                              enumerate(names, 1)))
        return "\n\n".join(rows) or "\n\n".join(shorten(text, 260) for text in phase.play[:2])

    # The phase ---------------------------------------------------------------------------------------------------

    def draw_phase(self, sheet, width):
        """Picture, name and two sentences of the phase, and the way to the whole text. The words are drawn first and
        then moved below the picture, which takes what the window has left."""
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        data, phase, card = owner.data, self.phase, colors.card
        left, right = px(24), width - px(24)
        size, _lines = fitting(sheet, phase.title, 22, 16, right - left, 2)
        y = sheet.words(left, 0, phase.title, size, "bold", width=right - left, limit=3) + px(12)
        level = phase.level_text or (owner.text("Variante", "Variant") if phase.variant else "")
        who = phase.ascendancy or phase.class_name
        y = sheet.chips(left, right, y, [{"text": text} for text in (level, who) if text], height=34, size=12,
                        over=card) + px(14)
        if phase.short:
            y = sheet.words(left, y, phase.short, 14, fill=mix_color(colors.text, card, .1), width=right - left,
                            limit=7) + px(16)
        why = "\n\n".join(shorten(text, 260) for text in phase.why[:2])
        chips = [{"text": label, "tip": (label, text)} for label, text in (
            (owner.text("Warum so?", "Why?"), why), (owner.text("So spielst du", "How to play"), self.play_text()))
            if text]
        if chips:
            y = sheet.chips(left, right, y, chips, height=36, size=12, over=card) + px(6)
        foot = px(46 + 24) if phase.explanation or data.about() else px(10)
        soft, least = px(26), px(150)  # the words begin where the picture has run into the card
        height = max(sheet.room, least - soft + y + px(12) + foot)
        high = min(height - foot - px(12) - y + soft, round(width * 2))
        high = max(least, high - high % px(16))
        sheet.move("all", 0, high - soft)
        photo = picture(sheet, phase.art or data.art, width, high, corners=(px(18), px(18), 0, 0), fade=(card, .5),
                        zoom=1.1)
        sheet.paint.box(0, 0, width, height, px(18), card, tags=("ground",))
        if photo is not None:
            sheet.paint.image(photo, 0, 0, "nw", tags=("ground",))
        elif lead := next((skill.gem for skill in phase.skills if skill.main), None):
            sheet.paint.disc(width / 2, high / 2, high * .7, mix_color(card, colors.text, .05), over=card,
                             tags=("ground",))
            sheet.paint.image(build_icon(sheet, lead.icon, round(high * .5), circle=True, limit=ART_LIMIT), width / 2,
                              high / 2, tags=("ground",))
        sheet.tag_lower("ground")
        if foot > px(10):
            pill(sheet, left, height - foot, right, owner.text("Ganze Erklärung", "The whole guide"), owner.explain,
                 over=card)
        return height

    # What is new -------------------------------------------------------------------------------------------------

    def headline(self, count):
        owner, first = self.owner, self.owner.data.before(self.owner.phase) is None
        if first:
            return owner.text("So fängst du an", "How you start") if len(owner.data.phases) > 1 else \
                owner.text("Das Wichtigste zuerst", "First things first")
        return {0: owner.text("Hier bleibt alles, wie es ist", "Nothing changes here"),
                1: owner.text("Eine Sache ist neu", "One thing is new"),
                2: owner.text("Zwei Dinge sind neu", "Two things are new")}.get(count) \
            or owner.text("Drei Dinge sind neu", "Three things are new")

    def draw_news(self, sheet, width):
        """The page as large as the window allows: in a low one it gets tighter until the way below it shows."""
        size = self.owner.phase, width, sheet.room
        cards = self.cards(self.owner.data.news(self.owner.phase))
        for level in range(self.levels.get(size, FULL), NO_VARIANTS + 1):
            self.level = self.levels[size] = level
            bottom = self.draw_page(sheet, width, cards)
            if bottom <= sheet.room + 1 or level == NO_VARIANTS or not sheet.room:
                return bottom
            sheet.paint.reset()
            for drawn in (sheet.commands, sheet.tips, sheet.said):
                drawn.clear()

    def draw_page(self, sheet, width, cards):
        px, gap = sheet.px, sheet.px(16)
        news = self.owner.data.news(self.owner.phase)
        top = self.draw_headline(sheet, width, len(cards), news.rest if self.level else ())
        rest = px(76) if news.rest and not self.level else 0
        way = self.way_height(sheet, width)
        room = sheet.room - top - (rest and rest + gap) - (way and way + gap)
        if not cards:
            y = top - gap
        elif width >= px(COLUMNS):
            y = self.draw_columns(sheet, width, top, room, cards)
        else:
            y = self.draw_rows(sheet, width, top, room, cards)
        if rest:
            y = self.draw_rest(sheet, width, y + gap, rest, news.rest)
        if way:
            y = self.draw_way(sheet, width, y + gap, way)
        return y

    def draw_headline(self, sheet, width, count, rest):
        """How much is new and done. rest: the gear without a row of its own."""
        owner, px = self.owner, sheet.px
        done, _count = owner.data.done_count(owner.phase)
        middle, right = px(21), width
        chips, following = [], owner.data.following(owner.phase)
        if done == count and following is not None:
            label = owner.text("Nächste Phase", "Next phase")
            wide = pill_width(sheet, label)
            pill(sheet, right - wide, middle - px(21), right, label, lambda: owner.select_phase(following), tone="main",
                 over=sheet.ground, height=42)
            right -= wide + px(10)
        if count:
            text = owner.text("Alles geschafft", "All done") if done == count else \
                owner.text(f"{done} von {count} geschafft", f"{done} of {count} done")
            chips.append({"text": text, "tone": "good" if done else "plain"})
        if rest:
            chips.append({"text": owner.text(f"{len(rest)} weitere Items", f"{len(rest)} more items")
                          if len(rest) > 1 else owner.text("1 weiteres Item", "1 more item"),
                          "tip": (self.rest_label(), "\n".join(shown_name(row.item) for row in rest)),
                          "command": lambda: self.show_character("craft", rest[0].item.slot)})
        if not any(step.kind == "tree" for step in owner.data.news(owner.phase).steps) and self.phase.nodes:
            lead = next((node for node in map(self.phase.node, self.phase.nodes) if node.big and node.icon), None)
            chips.append({"text": owner.text("Baum ansehen", "Look at the tree"), "art": lead.icon if lead else "",
                          "command": self.open_tree, "apart": True})
        for chip in chips:
            right -= px(12) if chip.pop("apart", False) and right < width else 0
            wide = sheet.chip_size(chip, 12)
            sheet.chip(right - wide, middle, size=12, height=36, **chip)
            right -= wide + px(8)
        title = self.headline(count)
        size, _lines = fitting(sheet, title, 17, 12, right - px(12))
        sheet.said.append(title)
        sheet.create_text(px(2), middle, text=title, anchor="w", fill=owner.palette.text, font=sheet.font(size, "bold"))
        return px(56)

    def current(self, cards):
        """The card to do next, the first without a tick."""
        done = self.owner.data.done
        return next((card for card in cards if not done(self.owner.phase, card.step.id)), None)

    def draw_columns(self, sheet, width, top, room, cards):
        """The cards side by side, all with the same height and the same size of picture; returns their bottom."""
        px, gap, current = sheet.px, sheet.px(16), self.current(cards)
        wide = (width - gap * (len(cards) - 1)) / len(cards)
        foot = px(52 + 20)
        # The words first, to know how high they get; then they move below the picture.
        blocks = []
        for index, card in enumerate(cards):
            x0 = round(index * (wide + gap))
            first = sheet.create_line(0, 0, 0, 0)
            bottom = self.draw_words(sheet, card, x0 + px(18), round(x0 + wide) - px(18), 0, self.fill(card, current))
            blocks.append((range(first, sheet.create_line(0, 0, 0, 0) + 1), bottom))
        words = max(bottom for _items, bottom in blocks)
        tight = self.level >= TIGHT
        most = min(px(180), round(SHARP / .8))
        least, kind = min(most, px(56 if tight else 84)), px(34 + 8)
        # In a low window the picture starts beside the kind instead of below it.
        used = px(20 + 12 + 12) + words + foot
        beside = tight or room - used - kind < px(130) and wide >= px(300)
        above = 0 if tight else px(16) if beside else kind
        height = max(room, used + above + least)
        free = height - used
        size = max(least, min(most, free - above))
        start = top + px(20) + above + round(max(0, free - above - size) * .4)
        for index, (card, (items, _bottom)) in enumerate(zip(cards, blocks)):
            x0 = round(index * (wide + gap))
            x1, fill = round(x0 + wide), self.fill(card, current)
            for item in items:
                sheet.move(item, 0, start + size + px(12))
            sheet.delete(items[0], items[-1])
            sheet.paint.box(x0, top, x1, top + height, px(18), fill, tags=("ground",))
            self.draw_kind(sheet, card, x0 + px(18), x1 - px(18), top + px(20 + 17), fill,
                           (x0 + x1 - size) / 2 if beside else None)
            self.draw_mark(sheet, card, x1 - px(30), top + px(20 + 17), fill)
            self.draw_picture(sheet, card, (x0 + x1) / 2, start + size / 2, size, fill)
            self.draw_action(sheet, card, x0 + px(18), x1 - px(18), top + height - foot, fill, card is current)
        sheet.tag_lower("ground")
        return top + height

    def draw_rows(self, sheet, width, top, room, cards):
        """The cards below each other, for a narrow window: the button at the right or, without room there, below."""
        px, gap, current, y = sheet.px, sheet.px(12), self.current(cards), top
        size, tall, aside = min(px(72 if self.level >= TIGHT else 92), round(SHARP / .8)), 42, width >= px(620)
        share = max(0, (room - gap * (len(cards) - 1)) / len(cards))
        left = px(16) + size + px(16)
        right = width - (max(self.action_width(sheet, card, True) for card in cards) + px(32) if aside else px(56))
        for card in cards:
            fill = self.fill(card, current)
            bottom = self.draw_words(sheet, card, left, right, y + px(16), fill, align="left") + px(14)
            height = max(bottom - y + (0 if aside else px(tall + 10)), size + px(32), min(share, px(190)))
            self.draw_action(sheet, card, left, width - px(16), y + height - px(tall + 16), fill, card is current, tall,
                             "right" if aside else "left")
            sheet.paint.box(0, y, width, y + height, px(18), fill, tags=("ground",))
            self.draw_mark(sheet, card, width - px(30), y + px(30), fill)
            self.draw_picture(sheet, card, px(16) + size / 2, y + height / 2, size, fill, tight=True)
            y += height + gap
        sheet.tag_lower("ground")
        return y - gap

    def fill(self, card, current):
        colors = self.owner.palette
        return colors.tones["selected"][0] if card is current else colors.card

    def draw_words(self, sheet, card, x0, x1, y, over, align="center"):
        """Name, what it brings, gems and chips of a card from y downwards; returns the bottom."""
        px, colors, room = sheet.px, self.owner.palette, x1 - x0
        x = (x0 + x1) / 2 if align == "center" else x0
        size, _lines = fitting(sheet, card.title, 17, 12, room, 2)
        y = sheet.words(x, y, card.title, size, "bold", align=align, width=room, limit=2) + px(6)
        soft = mix_color(colors.text, over, .12)
        if card.strong:
            text = brief(sheet, sheet.font(13, "bold"), card.strong, room, 3)
            y = sheet.words(x, y, text, 13, "bold", GOOD, align=align, width=room, limit=3) + px(3)
        if card.line:
            font, ident = sheet.font(13), f"line:{card.step.id}"
            long = len(wrap_money(sheet, font, card.line, room)) > 2
            text = brief(sheet, font, card.short if long and card.short else card.line, room, 2)
            y = sheet.words(x, y, text, 13, "normal", soft, align=align, width=room, limit=2, tags=(ident,)) + px(3)
            if text != card.line:
                sheet.tips[ident] = card.title, card.tip or card.line
        if card.gems:
            y = self.draw_gems(sheet, card.gems, x0, x1, y + px(7), align) + px(2)
        tight, more = self.level >= TIGHT, card.more
        chips = [*([{key: more[key] for key in ("text", "tip", "command")}] if more and tight else ()), *card.chips]
        if more and not tight:
            y = self.draw_more(sheet, more, x0, x1, y + px(9), align, over) + px(2)
        if chips:  # one row of them in a low window, else two; the first are the ones that count
            told = []
            while len(chips) > 1 and self.chip_rows(sheet, chips, room) > (1 if tight else 2):
                told = ["\n".join(chips[-1]["tip"]), *told] if chips[-1].get("tip") else told
                chips = chips[:-1]
            if told and chips[0].get("tip"):  # what a chip without room had to say
                head, text = chips[0]["tip"]
                chips = [{**chips[0], "tip": (head, "\n\n".join((text, *told)))}, *chips[1:]]
            y = sheet.chips(x0, x1, y + px(7), chips, align=align, height=32, size=11, over=over)
        return y

    @staticmethod
    def chip_rows(sheet, chips, room):
        rows, used, gap = 1, 0, sheet.px(8)
        for chip in chips:
            wide = sheet.chip_size(chip, 11)
            if used and used + gap + wide > room:
                rows, used = rows + 1, 0
            used += wide + (gap if used else 0)
        return rows

    def draw_more(self, sheet, more, x0, x1, y, align, over):
        """The skills without a card: a few of their pictures, their number and an i with the names."""
        px, colors, height, art = sheet.px, self.owner.palette, sheet.px(40), sheet.px(28)
        fill, ink = sheet.tone("plain", over)
        gems = [gem for gem in more["gems"] if gem.icon][:3]
        size, tail = 12, px(12) + px(18) + px(12)
        width = lambda: px(8) + len(gems) * (art + px(4)) + px(6) + measure(  # noqa: E731
            sheet, sheet.font(size, "bold"), more["text"]) + tail
        while width() > x1 - x0 and (len(gems) > 1 or size > 9):
            gems, size = (gems[:-1], size) if len(gems) > 1 else (gems, size - 1)
        wide, middle = width(), y + height / 2
        x = x0 if align == "left" else (x0 + x1 - wide) / 2
        ident = "more"
        sheet.said.append(more["text"])
        sheet.paint.box(x, y, x + wide, y + height, height / 2, fill, over=over, tags=(ident,))
        left = x + px(8)
        for gem in gems:
            sheet.paint.image(build_icon(sheet, gem.icon, art, circle=True), left + art / 2, middle, tags=(ident,))
            left += art + px(4)
        sheet.create_text(round(left + px(6)), round(middle), text=more["text"], anchor="w", fill=ink,
                          font=sheet.font(size, "bold"), tags=(ident,))
        sheet.info(x + wide - px(21), middle, fill, tags=(ident,))
        sheet.tips[ident] = more["tip"]
        sheet.click(ident, more["command"])
        return y + height

    def draw_gems(self, sheet, gems, x0, x1, y, align):
        """The supports with their names where they fit in two rows, in a low window in one, else their pictures
        alone."""
        px, font, gap = sheet.px, sheet.font(12, "bold"), sheet.px(16)
        size, rows = px(34), [[]]
        for gem in gems:
            wide = size + px(8) + measure(sheet, font, gem.name)
            if rows[-1] and sum(part for _gem, part in rows[-1]) + gap * len(rows[-1]) + wide > x1 - x0:
                rows.append([])
            rows[-1].append((gem, wide))
        most = 1 if self.level >= TIGHT else 2
        named = len(rows) <= most and all(wide <= x1 - x0 for row in rows for _gem, wide in row)
        if not named:
            size = px(40)
            gap = min(px(10), (x1 - x0 - size * len(gems)) / max(1, len(gems) - 1))
            rows = [[(gem, size) for gem in gems]]
        for row in rows:
            used = sum(wide for _gem, wide in row) + gap * (len(row) - 1)
            x = x0 if align == "left" else (x0 + x1 - used) / 2
            for gem, wide in row:
                ident = f"gem{len(sheet.said)}"
                sheet.said.append(gem.name)
                icon = build_icon(sheet, gem.icon, size, circle=True) if gem.icon else None
                if icon is None:
                    icon = sign_icon(sheet, "mod_ring", size, self.owner.palette.muted)
                sheet.paint.image(icon, x + size / 2, y + size / 2, tags=(ident,))
                if named:
                    sheet.create_text(round(x + size + px(8)), round(y + size / 2), text=gem.name, anchor="w",
                                      font=font, fill=self.owner.palette.text, tags=(ident,))
                sheet.tips[ident] = gem.name, gem.text
                x += wide + gap
            y += size + px(6)
        return y - px(6)

    def draw_kind(self, sheet, card, x0, x1, middle, over, before):
        """What a card is about, above its picture or at the left before the x of the picture; without room there the
        picture speaks for itself."""
        chip, size, height = {"text": card.kind}, *((12, 34) if before is None else (11, 30))
        wide = sheet.chip_size(chip, size)
        if before is None:
            sheet.chip((x0 + x1 - wide) / 2, middle, card.kind, size=size, height=height, over=over)
        elif x0 + wide + sheet.px(6) <= before:
            sheet.chip(x0, middle, card.kind, size=size, height=height, over=over)

    def draw_mark(self, sheet, card, x, y, over):
        """The tick, with room for the pointer around it."""
        done, ident = self.owner.data.done(self.owner.phase, card.step.id), f"tick:{card.step.id}"
        sheet.paint.disc(x, y, sheet.px(44), over, over=over, tags=(ident,))
        sheet.mark(x, y, done, over)
        sheet.click(ident, lambda: self.tick(card.step, not done))

    def draw_picture(self, sheet, card, x, y, size, over, tight=False):
        ident = f"look:{card.step.id}"
        tags, text = (ident,), self.owner.palette.text
        dark = mix_color(over, text, .05)
        if card.step.kind == "tree":
            self.draw_goals(sheet, card.step.news, x, y, size, over, tight)
            return
        if card.step.kind == "skill":
            gem, shade = card.step.news.skill.gem, .5 if card.step.news.change == "gone" else 1
            sheet.paint.disc(x, y, size, dark, over=over, tags=tags)
            icon = build_icon(sheet, gem.icon, round(size * .8), circle=True, shade=shade, limit=ART_LIMIT) \
                if gem.icon else None
            sheet.paint.image(icon or sign_icon(sheet, "mod_ring", round(size * .4), self.owner.palette.muted), x, y,
                              tags=tags)
            level = f"{self.owner.text('Gemmenstufe', 'Gem Level', 'Gem Level')} {gem.level}" if gem.level else ""
            sheet.tips[ident] = gem.name, "\n".join(filter(None, (level, gem.text)))
        else:
            item = card.step.news.item
            sheet.tips[ident] = self.item_tip(item)
            if not item.icon:
                sheet.paint.disc(x, y, size, dark, over=over, tags=tags)
            item_art(sheet, item, x, y, size * .94, over, tags=tags)
        sheet.click(ident, card.look)

    def draw_goals(self, sheet, change, x, y, size, over, tight):
        """The largest passives the tree runs towards: one in the middle, two at its sides; tight: within `size`."""
        goals = (sum(self.goals(change), []) or self.leaves(change) or list(change.lost)
                 or [self.phase.node(ident) for ident in change.added[-1:]])[:3]
        places = [(0, 0, .8)] if len(goals) == 1 else [(0, -.17, .64), (-.29, .28, .42), (.29, .28, .42)] if tight \
            else [(0, -.1, .8), (-.62, .26, .48), (.62, .26, .48)]
        for index in reversed(range(len(goals))):
            node, (right, down, part) = goals[index], places[index]
            ident, wide = f"goal{index}", round(size * part)
            icon = build_icon(sheet, node.icon, wide, circle=True, limit=ART_LIMIT) if node.icon else None
            at = x + size * right, y + size * down
            sheet.paint.disc(*at, wide + 2 * sheet.px(3), over, over=over, tags=(ident,))
            sheet.paint.image(icon or sign_icon(sheet, "mod_ring", wide // 2, self.owner.palette.muted), *at,
                              tags=(ident,))
            sheet.tips[ident] = node.name, "\n".join(node.lines)
            sheet.click(ident, lambda ident=node.id: self.open_tree(ident))

    def action_width(self, sheet, card, current):
        return pill_width(sheet, card.button, 15 if current else 13, card.sign) + sheet.px(12)

    def draw_action(self, sheet, card, x0, x1, y, over, current, height=52, align="center"):
        """What to do for a card, or that it is done."""
        owner, px, done = self.owner, sheet.px, self.owner.data.done(self.owner.phase, card.step.id)
        label = owner.text("Erledigt", "Done")
        wide = sheet.chip_size({"text": label}, 12) if done else min(x1 - x0, self.action_width(sheet, card, current))
        x = {"center": (x0 + x1 - wide) / 2, "left": x0, "right": x1 - wide}[align]
        if done:
            sheet.chip(x, y + px(height) / 2, label, tone="good", size=12, height=36, over=over,
                       command=lambda: self.tick(card.step, False))
        else:
            pill(sheet, x, y, x + wide, card.button, card.command, over=over, tone="main" if current else "plain",
                 height=height, size=15 if current else 13, sign=card.sign)

    def rest_label(self):
        return self.owner.text("Rest: nur tauschen, wenn es besser ist", "The rest: only swap it when it is better")

    def draw_rest(self, sheet, width, y, height, rows):
        """The rest of the gear in one row: as many pictures as fit, the others as a number."""
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        card, middle = colors.card, y + height / 2
        sheet.paint.box(0, y, width, y + height, px(18), card)
        label = self.rest_label()
        slot, gap = px(54), px(8)
        size, lines = fitting(sheet, label, 13, 11, width * .42, 2)
        used = min(width * .42, max(measure(sheet, sheet.font(size, "bold"), row) for row in
                                    wrap_money(sheet, sheet.font(size, "bold"), label, width * .42)))
        sheet.words(px(22), middle - lines * round(linespace(sheet, sheet.font(size, "bold")) * 1.1) / 2, label, size,
                    "bold", width=width * .42 + 1, limit=2)
        room = width - px(22) - used - px(24) - px(14)
        count = max(1, int((room + gap) // (slot + gap)))
        if count < len(rows):
            count = max(1, int((room - px(74)) // (slot + gap)))
        x = width - px(14)
        if hidden := rows[count:]:
            chip = {"text": f"+{len(hidden)}", "tip": ("", "\n".join(shown_name(row.item) for row in hidden))}
            x -= sheet.chip_size(chip, 12)
            sheet.chip(x, middle, size=12, height=34, over=card, **chip,
                       command=lambda: self.show_character("craft", hidden[0].item.slot))
            x -= gap
        x -= min(count, len(rows)) * (slot + gap) - gap
        for row in rows[:count]:
            item, ident = row.item, f"rest:{row.item.slot}"
            fill = mix_color(card, colors.text, .06)
            sheet.paint.box(x, middle - slot / 2, x + slot, middle + slot / 2, px(14), fill, over=card, tags=(ident,))
            item_art(sheet, item, x + slot / 2, middle, slot * .8, fill, tags=(ident,))
            sheet.tips[ident] = self.item_tip(item)
            sheet.click(ident, lambda slot=item.slot: self.show_character("craft", slot))
            x += slot + gap
        return y + height

    # The way through the phases ----------------------------------------------------------------------------------

    def way_sizes(self, sheet, width):
        """(room of a stop, its disc)."""
        stops, px = self.owner.data.stops, sheet.px
        room = (width - 2 * px(14)) / max(1, len(stops))
        low = 0 < sheet.room < px(760)
        return room, min(px(60 if low else 70), room - px(14))

    def way_height(self, sheet, width):
        data, px = self.owner.data, sheet.px
        if len(data.stops) < 2:
            return 0
        _room, size = self.way_sizes(sheet, width)
        return round(size + px(14 + 14 + 8 + 26 + 10) + (px(46) if self.names_variants else 0))

    @property
    def names_variants(self):
        """Whether the way has a row for the variants; in a low window the list of phases in the head has them."""
        return self.phase.variant and self.level < NO_VARIANTS

    def stop_icons(self):
        """A picture for every stop: the first of its news that no earlier stop has. -> [(ref, whether it is round)]"""
        data, used, found = self.owner.data, set(), []
        for stop in data.stops:
            rows = []
            for step in data.news(stop.phases[0]).steps:
                if step.kind == "skill" and step.news.change == "gone":
                    continue
                if step.kind == "tree":
                    rows += [(node.icon, True) for node in sum(self.goals(step.news), [])[:2]]
                else:
                    rows.append((step.news.skill.gem.icon, True) if step.kind == "skill"
                                else (step.news.item.icon, False))
            phase = data.phases[stop.phases[0]]
            rows += [(skill.gem.icon, True) for skill in sorted(phase.skills, key=lambda skill: not skill.main)]
            rows += [(item.icon, False) for item in phase.items.values()]
            rows = [row for row in rows if row[0]] or [("", True)]
            pick = next((row for row in rows if row[0] not in used), rows[0])
            used.add(pick[0])
            found.append(pick)
        return found

    def draw_way(self, sheet, width, y, height):
        owner, px, colors, data = self.owner, sheet.px, self.owner.palette, self.owner.data
        card = colors.card
        sheet.paint.box(0, y, width, y + height, px(18), card)
        room, size = self.way_sizes(sheet, width)
        middle = y + px(14) + (size + px(14)) / 2
        line = mix_color(card, colors.text, .1)
        spots = [px(14) + room * (index + .5) for index in range(len(data.stops))]
        for left, right in zip(spots, spots[1:]):
            x0, x1 = left + size / 2 + px(5), right - size / 2 - px(5)
            if x1 - x0 >= px(4):
                sheet.paint.box(x0, middle - px(1.5), x1, middle + px(1.5), px(2), line, over=card)
        for index, (stop, x, icon) in enumerate(zip(data.stops, spots, self.stop_icons())):
            self.draw_stop(sheet, stop, index, icon, x, middle, size, room, card)
        if self.names_variants:
            chips = [{"text": data.phases[index].title, "tone": "blue" if index == owner.phase else "plain",
                      "command": lambda index=index: owner.select_phase(index)} for index in data.stops[-1].phases]
            sizes = [sum(sheet.chip_size(chip, size) for chip in chips) + px(8) * (len(chips) - 1)
                     for size in (12, 11, 10, 9)]
            size = next((size for size, wide in zip((12, 11, 10, 9), sizes) if wide <= width - px(28)), 9)
            if sizes[-1] > width - px(28):
                chips = [{**chip, "text": str(place)} if chip["tone"] != "blue" else chip
                         for place, chip in enumerate(chips, 1)]
                size = 11
            sheet.chips(px(14), width - px(14), y + height - px(46), chips, align="center", size=size, height=34,
                        over=card)
        return y + height

    def draw_stop(self, sheet, stop, index, icon, x, y, size, room, card):
        owner, px, colors, data = self.owner, sheet.px, self.owner.palette, self.owner.data
        phase, here = data.phases[stop.phases[0]], owner.here
        current, passed = owner.phase in stop.phases, not stop.variants and self.passed(stop.phases[0])
        ident = f"stop{index}"
        tags, wide = (ident,), size + px(12) if current else size
        fill = colors.tones["selected"][0] if current else mix_color(card, colors.text, .05)
        sheet.paint.disc(x, y, wide, fill, over=card, tags=tags)
        ref, whole = icon
        lit = current or passed or here in stop.phases
        image = build_icon(sheet, ref, round(wide * (.82 if whole else .66)), circle=whole, shade=1 if lit else .55) \
            if ref else None
        sheet.paint.image(image or sign_icon(sheet, "mod_ring", round(wide * .4), colors.muted), x, y, tags=tags)
        if passed:
            at = x + wide * .36, y + wide * .36
            sheet.paint.disc(*at, px(24), DONE_FILL, over=card, tags=tags)
            sheet.paint.image(sign_icon(sheet, "check", px(14), GOOD), *at, tags=tags)
        label = f"Lv {phase.level}" if phase.level else str(index + 1)
        title, line = phase.title, phase.level_text
        if stop.variants:
            count = len(stop.phases)
            label = owner.text(f"{count} Varianten", f"{count} variants") if count > 1 else \
                owner.text("Variante", "Variant")
            title, line = label, "\n".join(data.phases[index].title for index in stop.phases)
        if here in stop.phases:
            line = "\n".join(filter(None, (line, owner.text(f"Hier ist dein Charakter, Level {owner.level}",
                                                            f"Your character is here, level {owner.level}"))))
        below = y + (size + px(14)) / 2 + px(8 + 13)
        weight, font_size = "bold" if current else "normal", 11
        while font_size > 8 and measure(sheet, sheet.font(font_size, weight), label) > room - px(2):
            font_size -= 1
        if measure(sheet, sheet.font(font_size, weight), label) > room - px(2):
            label, font_size = f"+{len(stop.phases)}" if stop.variants else str(phase.level or index + 1), 11
        if here in stop.phases and sheet.chip_size({"text": label}, 11) <= room:
            sheet.chip(x - sheet.chip_size({"text": label}, 11) / 2, below, label, tone="good", size=11, height=26,
                       over=card)
        else:
            sheet.said.append(label)
            sheet.create_text(round(x), round(below), text=label, font=sheet.font(font_size, weight), tags=tags,
                              fill=colors.text if current else colors.muted)
        sheet.tips[ident] = title, line
        sheet.click(ident, lambda: owner.select_phase(stop.phases[0]))

    # The tree ----------------------------------------------------------------------------------------------------

    def open_tree(self, focus=None, asc=False):
        """The page with the passive tree; focus: the passive it shows first."""
        if self.tree is None:
            self.tree = TreePage(self)
        self.owner.hint.hide()
        self.tree_open, self.all_goals = True, False
        self.page.pack_forget()
        self.tree.frame.pack(fill="both", expand=True)
        self.tree.show(focus, asc, again=True)

    def close_tree(self, done=False):
        """Back to what is new; done: with a tick for the tree."""
        self.owner.hint.hide()
        self.show_page()
        if done:
            self.owner.set_done("tree")
        else:
            self.refresh()

    def show_page(self):
        self.tree_open = False
        self.tree.frame.pack_forget()
        self.page.pack(fill="both", expand=True)


class TreePage:
    """The passive tree of a phase beside what to do in it (draft a2)."""

    def __init__(self, tab):
        self.tab, self.owner = tab, tab.owner
        colors, px = self.owner.palette, self.owner.px
        self.frame = tk.Frame(tab.frame, bg=colors.shell)
        self.side = tk.Frame(self.frame, bg=colors.shell, width=int(tab.side["width"]) - px(10))
        self.side.pack(side="left", fill="y")
        self.side.pack_propagate(False)
        self.steps = tab.panel(self.draw_steps, self.draw_next, parent=self.side)
        self.steps.pack(fill="both", expand=True)
        self.map = TreeMap(self.frame, tab)
        self.map.pack(side="left", fill="both", expand=True, padx=(px(GAP), px(10)))
        self.shown = None

    def show(self, focus=None, asc=False, again=False):
        """The tree of the open phase. again: from where it starts, also for the phase it showed last."""
        data, index = self.owner.data, self.owner.phase
        phase, before = data.phases[index], data.before(index)
        if again or self.shown != index:
            self.shown = index
            old = data.phases[before] if before is not None else phase
            self.map.take(phase, old, data.tree_change(before, index), focus, asc)
        self.steps.draw()

    @property
    def change(self):
        return self.owner.data.tree_change(self.owner.data.before(self.owner.phase), self.owner.phase)

    @property
    def step(self):
        """The place of the tree among the steps of the phase, None where the tree is none of them."""
        steps = self.owner.data.news(self.owner.phase).steps
        return next((index for index, step in enumerate(steps, 1) if step.kind == "tree"), None)

    def draw_steps(self, sheet, width):
        owner, text, px, change = self.owner, self.owner.text, sheet.px, self.change
        right, phase = width - px(8), self.tab.phase
        pill(sheet, 0, 0, px(40), "‹", self.tab.close_tree, over=sheet.ground, height=38)
        count = len(owner.data.news(owner.phase).steps)
        label = text(f"Schritt {self.step} von {count}", f"Step {self.step} of {count}") if self.step else phase.title
        sheet.chips(px(50), right, px(2), [{"text": label}], height=34, size=12)
        title = self.tab.tree_title(change)
        size, _lines = fitting(sheet, title, 22, 14, right, 2)
        y = sheet.words(0, px(52), title, size, "bold", width=right, limit=2) + px(12)
        rows, nodes, slim = [], planner_tree()["nodes"], right < px(280)
        count, back, points, taken = self.tab.points(change)

        def named(number, one, many):
            return str(number) if slim else f"{number} {one if number == 1 else many}"

        if back:
            gone = [ident for ident in change.removed if not nodes.get(ident, {}).get("asc")]
            rows.append((GONE_DISC, text(f"{named(back, 'Punkt', 'Punkte')} zurücknehmen",
                                         f"Refund {named(back, 'point', 'points')}"),
                         text("Beim Verhüllten, kostet Gold", "At the Hooded One, costs gold",
                              "Beim Hooded One, kostet Gold"), lambda: self.map.look(gone), None))
        if count:
            added = [ident for ident in change.added if ident not in change.ascendancy]
            sets = [(path, sum(phase.nodes[ident] == path for ident in added)) for path in ("I", "II")]
            tip = "\n".join(f"{set_name(owner, path)}: {number}" for path, number in sets if number)
            rows.append((NEW_DISC, text(f"{named(count, 'Punkt', 'Punkte')} setzen",
                                        f"Allocate {named(count, 'point', 'points')}"),
                         text("Den blauen Linien nach", "Follow the blue lines"), lambda: self.map.look(added),
                         (text("Davon für ein Waffenset", "For one weapon set only", "Davon für ein Weapon Set"), tip)
                         if tip else None))
        if points or taken:
            line = text(f"{points} Aszendenz", f"{points} Ascendancy") if slim else \
                text(named(points, "Aszendenzpunkt", "Aszendenzpunkte"),
                     named(points, "Ascendancy point", "Ascendancy points"),
                     named(points, "Ascendancy-Punkt", "Ascendancy-Punkte"))
            inside = self.tab.goals(change)[1]
            tip = "\n\n".join("\n".join((node.name, *node.lines)) for node in inside)
            below = ", ".join(node.name for node in inside) or phase.ascendancy
            if taken:
                line = text("Aszendenz umbauen", "Rework the Ascendancy")
                below = text(f"{taken} zurücknehmen, {points} setzen", f"Refund {taken}, allocate {points}")
            rows.append((NEW_DISC, line, below, lambda: self.map.pick("asc"),
                         (phase.ascendancy, tip) if tip else None))
        for place, (tone, line, below, command, tip) in enumerate(rows, 1):
            y = self.draw_step(sheet, right, y, place, tone, line, below, command, tip) + px(12)
        nodes, heading = self.tab.goals(change)[0], text("Darauf läufst du zu", "What you run towards")
        if not change:
            nodes = [node for node in map(phase.node, phase.nodes) if node.big and node.path != "asc"]
            heading = text("Das hast du schon", "What you have")
        if nodes:
            y = sheet.words(0, y + px(8), heading, 14, "bold", width=right) + px(10)
            y = self.draw_goals(sheet, right, y, nodes)
        return y

    def draw_step(self, sheet, right, y, place, tone, line, below, command, tip):
        px, colors, ident = sheet.px, self.owner.palette, f"step{place}"
        fill, tags, height = mix_color(sheet.ground, colors.text, .045), (ident,), px(66)
        sheet.paint.box(0, y, right, y + height, px(14), fill, tags=tags)
        middle, left = y + height / 2, px(64)
        sheet.paint.disc(px(34), middle, px(38), tone[0], over=fill, tags=tags)
        sheet.create_text(px(34), round(middle), text=str(place), fill=tone[1], font=sheet.font(13, "bold"), tags=tags)
        room = right - left - px(38 if tip else 12)
        size, _lines = fitting(sheet, line, 13, 10, room)
        sheet.words(left, middle - px(24), line, size, "bold", width=room, limit=1, tags=tags)
        size, _lines = fitting(sheet, below, 12, 10, room, weight="normal")
        sheet.words(left, middle + px(1), below, size, fill=colors.muted, width=room, limit=1, tags=tags)
        sheet.click(ident, command)
        if tip:
            sheet.info(right - px(22), middle, fill, tip=tip)
        return y + height

    def draw_goals(self, sheet, right, y, nodes):
        """The new notables and keystones: the first few, all of them after a click on the number."""
        px, colors = sheet.px, self.owner.palette
        limit = 4 if sheet.room >= px(560) else 3
        shown = nodes if self.tab.all_goals or len(nodes) <= limit + 1 else nodes[:limit]
        size = px(52)
        for node in shown:
            ident = f"goal:{node.id}"
            tags, left = (ident,), size + px(14)
            full, font = node.lines[0] if node.lines else "", sheet.font(11)
            line = brief(sheet, font, full, right - left, 2)
            lines = len(wrap_money(sheet, font, line, right - left)) if line else 0
            high = max(size, px(24) + lines * round(linespace(sheet, font) * 1.1))
            sheet.create_rectangle(0, y, right, y + high, fill=sheet.ground, width=0, tags=tags)
            icon = build_icon(sheet, node.icon, size, circle=True) if node.icon else None
            sheet.paint.image(icon or sign_icon(sheet, "mod_ring", size // 2, colors.muted), size / 2, y + size / 2,
                              tags=tags)
            below = sheet.words(left, y, node.name, 13, "bold", width=right - left, limit=1, tags=tags)
            if line:
                below = sheet.words(left, below, line, 11, fill=colors.muted, width=right - left, limit=2, tags=tags)
            if len(node.lines) > 1 or line != full:
                sheet.tips[ident] = node.name, "\n".join(node.lines)
            sheet.click(ident, lambda ident=node.id: self.map.go_to(ident))
            y = max(y + high, below) + px(12)
        if len(shown) < len(nodes):
            y = sheet.chips(0, right, y, [{"text": f"+{len(nodes) - len(shown)}", "command": self.more}], height=32,
                            size=12) + px(8)
        return y

    def more(self):
        self.tab.all_goals = True
        self.steps.draw()

    def draw_next(self, sheet, width):
        owner, text = self.owner, self.owner.text
        right = width - sheet.px(8)
        open_step = self.step and not owner.data.done(owner.phase, "tree")
        label = text("Alles gesetzt, weiter", "All set, go on") if open_step else text("Zurück", "Back")
        return pill(sheet, 0, 0, right, label, lambda: self.tab.close_tree(bool(open_step)), over=sheet.ground,
                    tone="main" if open_step else "plain", height=54, size=15)


# The drawing of the passive tree -----------------------------------------------------------------------------------

# Radii in the tree's own units, and the least ones on the screen for what a phase changes or keeps.
RADII = {"small": 31, "attribute": 31, "jewel": 45, "notable": 56, "keystone": 81, "root": 85}
LEAST = {"small": 9, "attribute": 9, "jewel": 11, "notable": 16, "keystone": 19, "root": 22}
ICONS = (12, 16, 20, 24, 32, 40, 48)  # diameters of the art pack: no icon of the background is ever scaled
ARC = 45  # units of the tree per straight piece of a curved link
CLOSEST, FARTHEST = .5, .02
NEAR = 1000  # the start shows with the news of a phase when one of them is this near
SETTLE = 110  # ms the wheel rests before the tree is drawn in its new size


@lru_cache(maxsize=40)
def background_lines(asc):
    """The links of the tree without its ascendancies, or of one of them, as lines in the tree's units."""
    nodes, edges = _geometry()
    allowed = {ident for ident, node in nodes.items() if node.get("asc") == asc}
    lines = []
    for _kind, walk in _edge_walks([edge for edge in edges if edge[0] in allowed and edge[1] in allowed], allowed,
                                   lambda *_edge: 0):
        points = [(nodes[walk[0]]["x"], nodes[walk[0]]["y"])]
        for first, second in zip(walk, walk[1:]):
            points += link(first, second)
        lines.append(points)
    return lines


def link(first, second):
    """The points of a link after its first passive, on the orbit where it is curved."""
    nodes = _geometry()[0]
    orbit, end = _orbits().get(_edge_key(first, second)), nodes[second]
    return [*(_arc(orbit, nodes[first], end, ARC) if orbit else ()), (end["x"], end["y"])]


def outside_corner(master, radius, color, which):
    """What lies outside a rounded corner, to lay over the corner of a canvas."""
    cache = master._root().__dict__.setdefault("_blueprint_corners", {})
    key = radius, color, which
    if key not in cache:
        pixels, rgb = bytearray(), tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))
        for row in range(radius):
            y = row if which[0] == "n" else radius - 1 - row
            for column in range(radius):
                x = column if which[1] == "w" else radius - 1 - column
                distance = ((radius - x - .5) ** 2 + (radius - y - .5) ** 2) ** .5
                pixels += bytes((*rgb, round(255 * min(1, max(0, distance - radius + .5)))))
        cache[key] = tk.PhotoImage(master=master._root(), data=_png(bytes(pixels), radius), format="png")
    return cache[key]


class TreeMap(Sheet):
    """The passive tree with what a phase changes: new passives blue, kept ones light, returned ones red, the rest of
    the tree dark behind them. Drag to move, wheel or buttons to zoom."""

    def __init__(self, parent, tab):
        super().__init__(parent, tab.owner, None, MAP_GROUND)
        self.configure(takefocus=True)
        self.nodes = _geometry()[0]
        self.phase = self.old = self.change = None
        self.states, self.asc, self.target, self.view = {}, None, None, "new"
        self.center, self.zoom, self.wanted = (0., 0.), .1, None  # wanted: the passives to fit in the next drawing
        self.held = self.job = None
        self.moved, self.pad, self.drawn_size = (0, 0), 0, None
        self.icons, self.spots = {}, {}
        for name in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind(name, self.wheel)
        self.bind("<B1-Motion>", self.pan)
        self.bind("<Destroy>", lambda _event: self.cancel(), add="+")

    # What it shows -----------------------------------------------------------------------------------------------

    def take(self, phase, old, change, focus=None, asc=False):
        """The passives of a phase against the ones of the phase before it, `old`."""
        self.phase, self.old, self.change = phase, old, change
        states = {**{ident: "kept" for ident in phase.nodes}, **{ident: "new" for ident in change.added},
                  **{ident: "gone" for ident in change.removed}}
        self.states = {ident: state for ident, state in states.items() if ident in self.nodes}
        self.asc = None
        if focus in self.nodes:
            self.go_to(focus)
        elif asc:
            self.pick("asc")
        else:
            self.pick("new" if self.own("new", "gone") else "whole")

    @property
    def ascendancy(self):
        """The ascendancy of the phase as the tree names it, None without its passives."""
        name = self.phase.raw.get("ascendancy")
        return name if name in planner_tree()["ascRoots"] else None

    def root(self):
        tree = planner_tree()
        if self.asc:
            return str(tree["ascRoots"][self.asc])
        return str(tree["classes"].get(self.phase.raw.get("className"), {}).get("root") or "")

    def own(self, *states):
        """The marked passives of the part of the tree that shows."""
        return [ident for ident, state in self.states.items() if (not states or state in states)
                and self.nodes.get(ident, {}).get("asc") == self.asc]

    def pick(self, view, focus=None):
        """"new": what changes, "whole": every passive of the build, "asc": the ascendancy."""
        self.asc = self.nodes[focus].get("asc") if focus else self.ascendancy if view == "asc" else None
        self.view, self.target = "whole" if view == "asc" and not self.asc else view, focus
        if self.asc:
            self.wanted = [ident for ident, node in self.nodes.items() if node.get("asc") == self.asc]
        else:
            root = self.root()
            self.wanted = self.own("new", "gone") if self.view == "new" else self.own("new", "kept")
            if root in self.nodes and (self.view == "whole" or any(
                    math.dist(*((self.nodes[each]["x"], self.nodes[each]["y"]) for each in (ident, root))) < NEAR
                    for ident in self.wanted if ident in self.nodes)):
                self.wanted.append(root)
        self.wanted = [ident for ident in self.wanted if ident in self.nodes] or self.own()
        self.draw()

    def look(self, idents):
        """Shows some passives of the tree."""
        self.asc, self.target, self.view = None, None, ""
        self.wanted = [ident for ident in idents if ident in self.nodes]
        self.draw()

    def go_to(self, ident):
        """Goes close to one passive and names it."""
        node = self.nodes[ident]
        if node.get("asc"):
            self.pick("asc", ident)
            return
        self.asc, self.target, self.view, self.wanted = None, ident, "", None
        self.center, self.zoom = (node["x"], node["y"]), .2 * self.scale_factor
        self.draw()

    @property
    def scale_factor(self):
        return self.px(100) / 100

    # Moving ------------------------------------------------------------------------------------------------------

    def cancel(self):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None

    def _configured(self, event):
        if (event.width, event.height) != self.drawn_size:
            if window_rests(self) or not self.drawn_size:
                self.refit()
            else:
                self.cancel()
                self.job = self.after(REST, self.refit)

    def refit(self):
        if self.view:
            self.pick(self.view)
        else:
            self.draw()

    def _press_at(self, event):
        super()._press_at(event)
        if self.pressed is None:
            self.focus_set()
            self.held = event.x, event.y
            self.owner.hint.hide()

    def pan(self, event):
        if self.held is None:
            return
        dx, dy = event.x - self.held[0], event.y - self.held[1]
        self.held, self.view = (event.x, event.y), ""
        self.center = self.center[0] - dx / self.zoom, self.center[1] - dy / self.zoom
        self.moved = self.moved[0] + dx, self.moved[1] + dy
        if max(map(abs, self.moved)) > self.pad:
            self.draw()
        else:
            self.move("map", dx, dy)

    def _release_at(self, event):
        grabbed, self.held = self.held, None
        if grabbed is None:
            super()._release_at(event)
        elif self.moved != (0, 0):
            self.draw()

    def wheel(self, event):
        turns = getattr(event, "delta", 0) / 120 or (1 if event.num == 4 else -1)
        self.rescale(1.22 ** max(-3, min(3, turns)), event.x, event.y)
        return "break"

    def rescale(self, factor, x=None, y=None):
        """Zooms around a point: what is drawn moves at once, its new size follows when the wheel rests."""
        width, height = self.winfo_width(), self.winfo_height()
        x, y = width / 2 if x is None else x, height / 2 if y is None else y
        zoom = max(FARTHEST, min(CLOSEST * self.scale_factor, self.zoom * factor))
        factor, self.view = zoom / self.zoom, ""
        self.center = tuple(middle + (at - size / 2) * (1 / self.zoom - 1 / zoom) for middle, at, size in (
            (self.center[0], x, width), (self.center[1], y, height)))
        self.zoom = zoom
        self.scale("map", x, y, factor, factor)
        self.owner.hint.hide()
        self.cancel()
        self.job = self.after(SETTLE, self.draw)

    # Drawing -----------------------------------------------------------------------------------------------------

    def draw(self):
        self.cancel()
        width, height = self.winfo_width(), self.winfo_height()
        if self.phase is None or width <= 1 or height <= 1:
            return
        self.drawn_width, self.drawn_size = width, (width, height)
        self.paint.reset()
        self.commands.clear()
        self.tips.clear()
        self.said.clear()
        self.moved, self.pad = (0, 0), min(width, height) // 3
        if self.wanted:
            self.fit(width, height)
        self.draw_backdrop(width, height)
        self.draw_links(width, height)
        self.draw_nodes(width, height)
        self.draw_names(width, height)
        self.draw_tools(width, height)

    def fit(self, width, height):
        xs, ys = ([self.nodes[ident][axis] for ident in self.wanted] for axis in "xy")
        aside, above = self.px(90), self.px(76)  # room for the names and the buttons in the corners
        self.center = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        self.zoom = max(FARTHEST, min(.3 * self.scale_factor, max(50, width - 2 * aside) / max(1, max(xs) - min(xs)),
                                      max(50, height - 2 * above) / max(1, max(ys) - min(ys))))
        self.wanted = None

    def at(self, x, y):
        width, height = self.drawn_size
        return (x - self.center[0]) * self.zoom + width / 2, (y - self.center[1]) * self.zoom + height / 2

    def draw_backdrop(self, width, height):
        if self.asc:
            ref = planner_tree()["ascArt"].get(self.asc)
            photo = backdrop_icon(self, ref, round(height * BACKDROP_COVER), MAP_GROUND)
            self.paint.image(photo, width / 2, height / 2)

    def draw_links(self, width, height):
        zoom = self.zoom
        dx, dy = width / 2 - self.center[0] * zoom, height / 2 - self.center[1] * zoom
        call, path = self.tk.call, self._w
        thin = max(1, self.px(1.5))
        for line in background_lines(self.asc):
            points = [value for x, y in line for value in (round(x * zoom + dx, 1), round(y * zoom + dy, 1))]
            if len(points) > 2:
                call(path, "create", "line", *points, "-fill", MAP_LINE, "-width", thin, "-tags", "map")
        marked, root = {*self.own()}, self.root()
        rows = {"gone": [], "kept": [], "new": []}
        for first, second in _geometry()[1]:
            if not {first, second} <= marked | {root}:
                continue
            states = {self.states.get(first, "kept"), self.states.get(second, "kept")}
            if states == {"new", "gone"}:
                continue
            kind = "gone" if "gone" in states else "new" if "new" in states else "kept"
            rows[kind].append(((self.nodes[first]["x"], self.nodes[first]["y"]), *link(first, second)))
        for kind, color, wide, dash in (("gone", GONE, 3, (self.px(6), self.px(5))), ("kept", KEPT, 3.5, ()),
                                        ("new", NEW, 4.5, ())):
            for line in rows[kind]:
                self.create_line(*(value for point in line for value in self.at(*point)), fill=color,
                                 tags=("map", "lit"), width=self.px(wide), dash=dash,
                                 capstyle="butt" if dash else "round")

    def radius(self, ident):
        """A marked passive's radius on the screen."""
        kind = self.nodes[ident].get("kind", "small")
        return max(self.px(LEAST.get(kind, 9)), min(self.px(40), RADII.get(kind, 31) * self.zoom * 1.6))

    def icon(self, ref, size, shade):
        key = ref, size, shade
        if key not in self.icons:
            if len(self.icons) > 2500:
                self.icons.clear()
            self.icons[key] = build_icon(self, ref, size, shade=shade, circle=True)
        return self.icons[key]

    def draw_nodes(self, width, height):
        self.spots.clear()
        pad, root, call, path = self.pad + self.px(30), self.root(), self.tk.call, self._w
        marked = {*self.own(), root}
        for ident, node in self.nodes.items():
            if ident in marked or node.get("asc") != self.asc or node.get("kind") == "root":
                continue
            x, y = self.at(node["x"], node["y"])
            if not (-pad < x < width + pad and -pad < y < height + pad):
                continue
            size = 2.8 * RADII.get(node.get("kind"), 31) * self.zoom
            if size >= 6.5 and node.get("icon", -1) >= 0:
                size = min(ICONS, key=lambda each: abs(each - size))
                photo = self.icon(f"tree/{node['icon']}", size, .55 if self.asc else .42)
                call(path, "create", "image", round(x), round(y), "-image", photo.name, "-tags", "map")
                self.spots[ident] = x, y, size / 2 + 2
            elif size >= 3:
                size = max(1, size / 5)
                call(path, "create", "oval", x - size, y - size, x + size, y + size, "-fill", MAP_DOT, "-outline", "",
                     "-tags", "map")
        if root in self.nodes and not self.asc:
            self.draw_start(root)
        order = {"gone": 0, "kept": 1, "new": 2}
        own = sorted(self.own(), key=lambda ident: (order[self.states[ident]], self.radius(ident)))
        for ident in own:
            self.draw_marked(ident, self.states[ident])

    def draw_start(self, root):
        """The class at the start of the tree."""
        x, y = self.at(self.nodes[root]["x"], self.nodes[root]["y"])
        size = max(self.px(52), min(self.px(150), round(4 * 85 * self.zoom)))
        photo = disc(self, self.phase.raw.get("className") or "", size - size % self.px(8))
        self.paint.disc(x, y, size + 2 * self.px(3), KEPT, tags=("map",))
        if photo is not None:
            self.paint.image(photo, x, y, tags=("map",))
        self.spots[root] = x, y, size / 2

    def draw_marked(self, ident, state):
        node, tags = self.nodes[ident], ("map",)
        x, y = self.at(node["x"], node["y"])
        size, edge = round(2 * self.radius(ident)), max(2, self.px(2.5))
        color = {"new": NEW, "kept": KEPT, "gone": GONE}[state]
        if ident == self.target:
            size, edge = round(size * 1.3), self.px(4)
            color = "#ffffff" if state == "kept" else color
        self.paint.disc(x, y, size + 2 * edge, color, over=MAP_GROUND, tags=tags)
        self.paint.disc(x, y, size, "#1b1d21", over=color, tags=tags)
        shown = (self.old if state == "gone" else self.phase).node(ident)
        if shown.icon:
            self.paint.image(self.icon(shown.icon, size, .8 if state == "gone" else 1), x, y, tags=tags)
        self.spots[ident] = x, y, size / 2 + edge

    def draw_names(self, width, height):
        """The names of the new notables where there is room beside them, right, left, below or above."""
        px, font = self.px, self.font(12, "bold")
        high = linespace(self, font)
        # What a name must not cover, and what it only covers when there is no other place: the lines between them.
        taken, lines = [(x - size, y - size, x + size, y + size) for ident, (x, y, size) in self.spots.items()
                        if self.asc or ident in self.states], []
        for item in self.find_withtag("lit"):
            points = self.coords(item)
            for x0, y0, x1, y1 in zip(points[::2], points[1::2], points[2::2], points[3::2]):
                steps = max(1, round(max(abs(x1 - x0), abs(y1 - y0)) / high))
                spots = [(x0 + (x1 - x0) * step / steps, y0 + (y1 - y0) * step / steps) for step in range(steps + 1)]
                lines += [(x - 2, y - 2, x + 2, y + 2) for x, y in spots]
        # The buttons' corners.
        taken += [(0, height - px(70), px(430), height), (width - px(150), height - px(70), width, height),
                  (width - px(430), 0, width, px(70))]

        def free(box, others):
            return px(6) < box[0] and box[2] < width - px(6) and px(6) < box[1] and box[3] < height - px(6) \
                and not any(box[0] < other[2] and other[0] < box[2] and box[1] < other[3] and other[1] < box[3]
                            for other in others)

        goals = [node.id for node in self.change.goals]
        for ident in dict.fromkeys(filter(None, (self.target, *goals))):
            if ident not in self.spots or self.nodes[ident].get("asc") != self.asc:
                continue
            x, y, size = self.spots[ident]
            name = self.phase.node(ident).name if ident in self.phase.nodes else self.old.node(ident).name
            wide, beside = measure(self, font, name), size + px(7)
            places = [(x + beside, y - high / 2), (x - beside - wide, y - high / 2),
                      (x - wide / 2, y + size + px(3)), (x - wide / 2, y - size - px(3) - high),
                      (x - size, y + size + px(3)), (x + size - wide, y + size + px(3)),
                      (x - size, y - size - px(3) - high), (x + size - wide, y - size - px(3) - high),
                      (x - wide / 2, y + size + px(3) + high)]
            boxes = [(left, top, left + wide, top + high) for left, top in places]
            box = next((box for box in boxes if free(box, taken + lines)), None) \
                or next((box for box in boxes if free(box, taken)), boxes[0] if ident == self.target else None)
            if box is None:
                continue
            taken.append(box)
            self.said.append(name)
            edge = px(2)
            for right, down in ((-edge, 0), (edge, 0), (0, -edge), (0, edge), (-edge, -edge), (edge, edge),
                                (-edge, edge), (edge, -edge)):
                self.create_text(round(box[0]) + right, round(box[1]) + down, text=name, anchor="nw", fill=MAP_GROUND,
                                 font=font, tags="map")
            self.create_text(round(box[0]), round(box[1]), text=name, anchor="nw", fill=NAME, font=font, tags="map")

    def draw_tools(self, width, height):
        """What the colours mean, the parts of the tree and the zoom, in the corners; and the round corners."""
        px, text, colors = self.px, self.owner.text, self.owner.palette
        x, middle = px(16), height - px(33)
        present = {self.states[ident] for ident in self.own()}
        for state, color, label in (("new", NEW, text("Neu", "New")), ("kept", KEPT, text("Bleibt", "Stays")),
                                    ("gone", GONE, text("Zurücknehmen", "Refund"))):
            if state in present:
                font = self.font(12, "bold")
                wide = measure(self, font, label) + px(46)
                self.paint.box(x, middle - px(17), x + wide, middle + px(17), px(17), colors.field)
                self.paint.disc(x + px(20), middle, px(14), color, over=colors.field)
                self.create_text(round(x + px(34)), round(middle), text=label, anchor="w", font=font, fill=colors.text)
                self.said.append(label)
                x += wide + px(8)
        for label, factor, left in (("−", 1 / 1.4, 116), ("+", 1.4, 62)):
            pill(self, width - px(left), height - px(56), width - px(left - 46), label,
                 lambda factor=factor: self.rescale(factor), over=colors.shell, height=42, size=15)
        views = [("new", text("Nur Neues", "What is new")), ("whole", text("Ganzer Baum", "Whole tree"))]
        if not any(state != "kept" and not self.nodes[ident].get("asc") for ident, state in self.states.items()):
            views = views[1:]
        if self.ascendancy and "asc" in self.phase.nodes.values():
            views.append(("asc", text("Aszendenz", "Ascendancy")))
        x = width - px(16)
        for view, label in reversed(views):
            wide = pill_width(self, label, 12) - px(8)
            pill(self, x - wide, px(16), x, label, lambda view=view: self.pick(view), over=colors.shell, height=40,
                 size=12, tone="blue" if view == self.view else "plain")
            x -= wide + px(8)
        for which, x, y in (("nw", 0, 0), ("ne", width, 0), ("sw", 0, height), ("se", width, height)):
            self.paint.image(outside_corner(self, px(18), colors.shell, which), x, y, which)

    # The words at a passive --------------------------------------------------------------------------------------

    def spot(self, x, y):
        """The passive below the pointer."""
        found = [((x - a) ** 2 + (y - b) ** 2, ident) for ident, (a, b, size) in self.spots.items()
                 if abs(x - a) <= size and abs(y - b) <= size]
        return min(found)[1] if found else None

    def _motion(self, event):
        tags = self.tags_at(event.x, event.y)
        ident = None if any(tag in self.commands for tag in tags) else self.spot(event.x, event.y)
        if ident is None:
            super()._motion(event, tags)
        else:
            self.configure(cursor="")
            self.owner.hint.later((self, ident), *self.words_at(ident), event.x_root, event.y_root)

    def words_at(self, ident):
        """(name, what it does and what happens to it)."""
        text, state = self.owner.text, self.states.get(ident)
        if ident == self.root():
            return self.phase.class_name, text("Hier beginnt dein Baum", "Your tree starts here")
        node = (self.old if state == "gone" else self.phase).node(ident)
        lines = list(node.lines)
        if state:
            lines += ["", {"new": text("Neu in dieser Phase", "New in this phase"), "kept": text("Bleibt", "Stays"),
                           "gone": text("Zurücknehmen", "Refund")}[state]]
        if state != "gone" and node.path in ("I", "II") and state:
            lines.append(set_name(self.owner, node.path))
        return node.name, "\n".join(lines).strip()
