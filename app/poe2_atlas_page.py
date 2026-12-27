"""The Atlas planner's one page (Fabi's choice c2, 22.12.2026: "Reiter Trees: ganz weg"): everything for a farm at a
glance.

Below the head (poe2_atlas_goals) stand three columns, each with its steps in its band:

  1 Verstehen   the Atlas tree and the league tree as in the game with signs on the farm's nodes, the Atlas master
  2 Besorgen    the Waystone, the price levels, the Tablets
  3 Loslegen    the best maps

A click on a step ticks it off; the next one and its block are lighter. What a tree offers besides (points, its goals,
zoom, the suggestion) waits in a card behind the round button at its title, a choice node's options in a card at the
node (poe2_atlas_cards). The page scrolls where a window is too small for it. The planner (poe2_atlas_planner) keeps the
state and does what a click asks for.
"""

from __future__ import annotations

import time
import tkinter as tk

from poe2_atlas_cards import ChoiceCard, TreeTools
from poe2_atlas_goals import Head
from poe2_atlas_looks import TREE_ART, SlimScroll
from poe2_atlas_pieces import (LEVEL_INKS, MOODS, OPEN_MARK, WANTED, WANTED_CHIP, Measures, PageSheet, choice_label,
                               choice_tip, per_map, plain_range, step_name, tablets_title, text, tree_title)
from poe2_atlas_strategy_ui import (WAYSTONE_ART, bonus_count, bonus_title, location_view, master_art, mod_facts, option_art,
                                    text as strategy_text, waystone_view)
from poe2_atlas_tree import CHOICE_LABEL, GOAL_BY_KEY, MAIN_TREE, TREE_ORDER, node_lines
from poe2_atlas_tree_ui import MASTER_POINTS, TREE_TONE, link_chips, text as page_text
from poe2_atlas_tree_view import AtlasTreeView, SignText, waiting_choices
from poe2_build_art import cover_icon
from poe2_build_import_interface_controls import DANGER
from poe2_device_strip import slot_content
from poe2_farm_steps import pillar_tile, tree_hint
from poe2_farming_strategies import UNIQUE_PREFIX, slot_name, tablet_mods, tablet_prices, text as data_text
from poe2_language import display_label
from poe2_overlay_theme_art import mix_color
from poe2_tablets import price_label
from poe2_temple_play import draw_grid, grid_rows, play_view, text as play_text

SIGNS = {"atlas": 8, "league": 4}  # how many nodes of a goal or of the own tree get a sign
SIGN_WORDS = 44  # a longer option is told by its node's name
COLUMNS = {1: ("atlas", "league", "master"), 2: ("waystone", "tablets"), 3: ("map",)}
ASK = 4000  # ms "Wirklich leeren?" stands there
REST = 120  # ms the window keeps its size before the page follows
AHEAD = 700  # ms after the last drawing the signs look for their places for the next step


class AtlasPage:
    def __init__(self, owner, parent):
        self.owner, self.px = owner, owner.px
        colors, px = owner.palette, owner.px
        self.goals_open = False
        self.play_stage = -1  # which of the temple's grids shows (play_view), the finished one first
        self.m = Measures(px, px(1920), px(1000))
        self.scroll = SlimScroll(parent, colors.shell, px, thumb=mix_color(colors.shell, colors.text, .25))
        self.frame, self.body = self.scroll.frame, self.scroll.body
        self.head = Head(self)
        kinds = {"head": self.head.draw, "goals": self.head.draw_goals, "learn": self.draw_learn,
                 "get": self.draw_get, "go": self.draw_go}
        self.sheets = {name: PageSheet(self.body, owner, draw, ground=colors.card, back=colors.shell)
                       for name, draw in kinds.items()}
        self.views, self.drawn = {}, {}  # "atlas" and "league": their AtlasTreeView, and what it drew last
        self.spots = {}  # where the trees go: slot -> (x, y, width, height, ground) on the first column
        self.moved = {}  # slot -> whether its title says that the tree is zoomed
        self.blocks = {}  # step -> its top on the page, for scroll_to
        self.popover = None
        self.tile = px(66)  # how large a master's choice is
        self.size, self.job = None, None
        self.asked, self.ask_job = "", None  # the tree whose "Tree leeren" was clicked once
        self.wanted = ""  # the step to scroll to once the page knows its size
        self.ends, self.ahead, self.ahead_job = {}, None, None  # look_ahead: what it needs, its search, the next step
        for sheet in self.sheets.values():
            self.scroll.bind_wheel(sheet)
            sheet.bind("<ButtonPress-1>", lambda event, sheet=sheet: self._beside(sheet, event), add="+")
        self.scroll.bind_wheel(self.scroll.canvas)
        self.scroll.bind_wheel(self.body)
        self.scroll.canvas.bind("<Configure>", self.resized, add="+")

    # Layout -----------------------------------------------------------------------------------------------------
    def resized(self, event):
        """The first size at once; while the window is dragged the page waits until its size rests: a job that ran on
        drew everything again and again (night run 23.12.2026)."""
        size = event.width, event.height
        if size == self.size:
            return
        first, self.size = self.size is None, size
        if first:
            self.draw()
            return
        if self.job is not None:
            self.body.after_cancel(self.job)
        self.job = self.body.after(REST, self._settled)

    def _settled(self):
        self.job = None
        self.close_card()
        self.draw()

    def close(self):
        """The jobs of the page and its trees end with the window; each cancelled by the widget that set it."""
        jobs = [(self.body, self.job), (self.body, self.ask_job), (self.body, self.ahead_job)]
        for view in self.views.values():
            jobs += [(view.canvas, view.settle_job), (view.canvas, view.redraw_job)]
        for widget, job in jobs:
            if job:
                try:
                    widget.after_cancel(job)
                except tk.TclError:
                    pass
        self.job = self.ask_job = self.ahead_job = None

    def ask_clear(self, key):
        """Every point of an own tree away at once (a tester had to click away about 80 of them, 23.12.2026); it takes
        a second click, as nothing brings them back."""
        if self.ask_job is not None:
            self.body.after_cancel(self.ask_job)
            self.ask_job = None
        if self.asked == key:
            self.asked = ""
            self.owner.clear(key)
            return
        self.asked, self.ask_job = key, self.body.after(ASK, self._unasked)
        self.draw()

    def _unasked(self):
        self.asked, self.ask_job = "", None
        self.draw()

    def show_sheet(self, name, x, y, width, room=0):
        """Draws a sheet at a width with a room it may fill, puts it there and returns its height."""
        sheet = self.sheets[name]
        sheet.room = round(room)
        sheet.show(round(width))
        height = int(sheet["height"])
        sheet.place(x=round(x), y=round(y), width=round(width), height=height)
        return height

    def draw(self):
        if self.size is None or self.size[0] <= 1:
            return
        self.stop_ahead()
        width, height = self.size
        m = self.m = Measures(self.px, width, height)
        self.step = self.owner.current_step()  # once for all that looks different for it
        left, top, gap = m.at(16, 12), m.at(12, 10), m.at(12, 8)
        inner = width - 2 * left
        self.spots, self.blocks = {}, {}
        y = top + self.show_sheet("head", left, top, inner) + gap
        rest = height - y - top
        if self.goals_open:
            y += self.show_sheet("goals", left, y, inner, rest)
            hidden = ("learn", "get", "go")
        else:
            y = self.draw_columns(left, y, inner, rest)
            hidden = ("goals",)
        for name in hidden:
            self.sheets[name].place_forget()
        total = round(max(y + top, height))
        self.body.configure(height=total)
        self.scroll.canvas.configure(scrollregion=(0, 0, width, total))
        if not self.goals_open:
            if not self.views:
                # A window just opened shows its page, then the trees.
                self.body.update_idletasks()
            self.draw_trees()
        if self.wanted:
            step, self.wanted = self.wanted, ""
            self.scroll_to(step)

    def draw_columns(self, left, y, inner, rest):
        """The three columns beside each other; in a narrow window the trees stand over the other two."""
        m, gap = self.m, self.m.at(14, 10)
        if m.narrow:
            y = self.fill({"learn": (left, inner)}, y, max(rest, self.px(620))) + gap
            wide = round((inner - gap) * .6)
            return self.fill({"get": (left, wide), "go": (left + wide + gap, inner - wide - gap)}, y, 0)
        room = inner - 2 * gap
        first = round(room * (.5097 + .0075 * m.share))
        second = round(room * (.301 - .0128 * m.share))
        return self.fill({"learn": (left, first), "get": (left + first + gap, second),
                          "go": (left + first + second + 2 * gap, room - first - second)}, y, rest)

    def fill(self, places, y, room):
        """Columns beside each other, all as high as the highest; returns their bottom."""
        todo = list(places)
        for _round in range(4):
            for name in todo:
                room = max(room, self.show_sheet(name, places[name][0], y, places[name][1], room))
            todo = [name for name in places if int(self.sheets[name]["height"]) < room]
            if not todo:
                break
        for name in places:
            for step in COLUMNS[{"learn": 1, "get": 2, "go": 3}[name]]:
                if step in self.blocks:
                    self.blocks[step] += y
        return y + room

    def scroll_to(self, step):
        """The page at a step's block where it scrolls; a window just opened does so once it knows its size."""
        if self.size is None or self.size[0] <= 1:
            self.wanted = step
        elif step in self.blocks:
            total = max(1, int(self.body["height"]))
            self.scroll.canvas.yview_moveto(max(0, self.blocks[step] - self.px(12)) / total)

    def top(self):
        self.scroll.canvas.yview_moveto(0)

    def show_goals(self, shown=True):
        """The goals in the place of the columns, and back."""
        self.goals_open = shown
        self.top()
        self.refresh()

    def toggle_goals(self):
        self.show_goals(not self.goals_open)

    def pick_farm(self, ident):
        """A farm's card, in the head or among the goals: the way back to its plan too."""
        self.owner.show_strategy(ident)

    def refresh(self):
        if self.popover is not None and not self.popover.keeps():
            self.close_card()
        self.draw()
        if self.popover is not None:
            self.popover.redraw()

    # The trees --------------------------------------------------------------------------------------------------
    def tree_key(self, slot):
        return MAIN_TREE if slot == "atlas" else self.owner.league_shown()

    def view(self, slot):
        """The tree of a slot: "atlas" or "league"."""
        owner, key = self.owner, self.tree_key(slot)
        view = self.views.get(slot)
        if view is None:
            card = owner.palette.card
            view = self.views[slot] = AtlasTreeView(
                self.sheets["learn"], owner.state, mode="planner", px=self.px, language=owner.language, tone=TREE_TONE,
                danger=DANGER, font=owner.font, on_change=lambda kind: owner.view_changed(kind, slot),
                hide_tips=owner.hide_tips, edge=card, surface=card, subtree=key)
            view.bare, view.pick = True, owner.palette.pick
            view.on_view = lambda: self.view_moved(slot)
            view.on_menu = lambda ident: self.open_choice(slot, ident)
            view.guard = owner.may_change
            canvas = view.canvas
            canvas.configure(highlightthickness=0)
            canvas.bind("<Motion>", lambda event: self.hover(slot, event), add="+")
            canvas.bind("<Leave>", lambda _event: owner.hide_tips(), add="+")
            canvas.bind("<ButtonPress-1>", lambda _event: self.close_card(), add="+")
            for name in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                canvas.bind(name, lambda event: self.wheel(slot, event))
        if view.own_subtree != key:
            view.own_subtree = key
            self.whole(slot)
        return view

    def whole(self, slot):
        """The tree whole again, without a ringed node."""
        view = self.views.get(slot)
        if view is not None:
            view.popup, view.zoom, view.center, view.focus = None, 1.0, None, None
            self.drawn.pop(slot, None)

    def wheel(self, slot, event):
        """The wheel zooms a tree; where the page scrolls it scrolls the page, and zooms with Ctrl or once zoomed. A
        page only a little too high keeps the zoom."""
        view, (first, last) = self.views[slot], self.scroll.shown
        scrolls = (1 - last + first) * int(self.body["height"]) > self.px(40)
        if scrolls and view.center is None and not int(event.state) & 4:
            return self.scroll._scroll(event)
        delta = 120 if event.num == 4 else -120 if event.num == 5 else event.delta
        return view.wheel(delta, event.x_root, event.y_root)

    def view_moved(self, slot):
        """The tree drew itself, zoomed or moved: "Übersicht" comes and goes with that."""
        self.drawn.pop(slot, None)
        if self.moved.get(slot) != (self.views[slot].center is not None) and not self.goals_open:
            sheet = self.sheets["learn"]
            sheet.show(sheet.drawn_width)

    def draw_trees(self):
        """Both trees in their places; one that shows the same as before keeps its picture."""
        owner = self.owner
        for slot, (x, y, width, height, ground) in self.spots.items():
            view, state = self.view(slot), owner.shown_state()
            key = view.own_subtree
            own = key == owner.tree_key(slot)  # else another league's tree is looked at beside the farm goal's
            view.state, view.language, view.goal = state, owner.language, owner.advice_goal(key)
            planned = state.is_planned(key)
            following = state.next_nodes(key) if planned and not owner.pending() else ()
            view.progress = state.placed_nodes(key) if planned else None
            view.next_node = (following[0], len(view.progress) + 1) \
                if following and own and self.step == slot else None
            view.marks = not (owner.pending() or own and owner.is_done(slot))
            view.signs, view.sign_size = self.signs(slot, key, state), self.m.font(16, 15)
            allocation = view.allocation
            shown = (key, width, height, ground, view.zoom, view.center, frozenset(allocation.nodes),
                     tuple(sorted(allocation.choices.items())), frozenset(view.progress or ()), planned,
                     view.next_node, view.marks, view.signs, view.goal, view.focus, state.selected, state.highlight,
                     owner.language)
            view.canvas.place(x=x, y=y, width=width, height=height)
            if self.drawn.get(slot) != shown:
                self.drawn[slot] = shown
                view.canvas.configure(bg=ground)
                view.fit_to(width, height)
                view.draw()
        for slot, view in self.views.items():
            if slot not in self.spots:
                view.canvas.place_forget()
        self.stop_ahead()
        if self.spots:
            self.ahead_job = self.body.after(AHEAD, self._look_ahead)

    def stop_ahead(self):
        if self.ahead_job is not None:
            self.body.after_cancel(self.ahead_job)
        self.ahead = self.ahead_job = None

    def next_rooms(self):
        """(slot, width, height) of the trees that get another room once the step at hand is ticked off: the row of the
        next point goes, and comes in the next tree."""
        after, rooms = self.owner.current_step(besides=self.step), []
        for slot, (bottoms, top, row) in self.ends.items():
            _x, _y, width, height, _ground = self.spots[slot]
            then = round(max(self.px(120), bottoms.get(after, bottoms[None]) - top - (row if after == slot else 0)))
            if then != height:
                rooms.append((slot, width, then))
        return rooms

    def _look_ahead(self):
        """While nothing happens the signs look for their places for the next step already, a few milliseconds at a time:
        ticking off a tree stood still for a second (24.12.2026)."""
        self.ahead_job = None
        if self.ahead is None:
            self.ahead = (step for slot, width, height in self.next_rooms()
                          for step in self.views[slot].arranging(width, height))
        end = time.perf_counter() + .004
        while time.perf_counter() < end:
            if next(self.ahead, self) is self:
                return
        self.ahead_job = self.body.after(4, self._look_ahead)

    def signs(self, slot, key, state):
        """What stands beside the nodes of a tree: the strategy's named nodes and choices, a goal's most important
        ones, the choices of the own tree (SignText)."""
        tree, language, entry = self.owner.tree, self.owner.language, self.owner.entry()
        allocation, part = state.allocation_of(key), self.tree_part(key)
        labels, found, most = {}, [], SIGNS[slot]
        if entry is not None and (part.get("choices") or part.get("nodes")):
            labels = {ident: data_text(label, language) for ident, label in part.get("labels", {}).items()}
            idents = [*(ident for ident, option in part.get("choices", {}).items() if option), *part.get("nodes", ())]
            most = len(idents)
        elif goal := GOAL_BY_KEY.get(state.goals.get(key, "")):
            idents = [each.node for each in sorted(goal.keys, key=lambda each: -each.weight)
                      if each.node in allocation.nodes and (tree.nodes[each.node]["kind"] != "small" or each.accept)]
        else:
            idents = [ident for ident in tree.members(key) if allocation.choices.get(ident)]
        for ident in idents:
            if ident not in tree.nodes:
                continue
            option = allocation.choices.get(ident) or part.get("choices", {}).get(ident)
            words = labels.get(option or ident)
            if not words and option:
                words = choice_label(tree, ident, option, language, 200)
                words = words if len(words) <= SIGN_WORDS else ""
            sign = SignText(ident, words or tree.name(ident, language), bool(option))
            if entry is not None or sign.text not in {each.text for each in found}:
                found.append(sign)
        return tuple(found[:most])

    def tree_part(self, key):
        """What the strategy shown says about a tree; {} without a strategy and for another league's tree."""
        entry = self.owner.entry()
        if entry is None:
            return {}
        if key == MAIN_TREE:
            return entry["pillars"]["atlas_tree"]
        part = entry["pillars"]["league_tree"]
        return part if part.get("tree") == key else {}

    def sign_card(self, slot, ident):
        """The i of a sign: (name, why it belongs to the farm, a card with its values), from the game's data and the
        strategy's own notes."""
        owner, tree, language = self.owner, self.owner.tree, self.owner.language
        state, entry, key = owner.shown_state(), owner.entry(), self.tree_key(slot)
        part, node = self.tree_part(key), tree.nodes[ident]
        option = state.allocation_of(key).choices.get(ident) or part.get("choices", {}).get(ident)
        chosen = tree.option_text(ident, option, language).split(" / ") if option else ()
        # The picked option stands on blue: no "Wahl:" before it, nor the node's name behind it.
        lines = [line.removesuffix(f" ({tree.name(ident, language)})")
                 .removeprefix(f"{display_label(CHOICE_LABEL, language)}: ")
                 for line in node_lines(tree, ident, language, option)]
        card = {"art": f"atlas/tree/{node['icon']}" if "icon" in node else "", "where": tree_title(owner, key)}
        facts = entry["pillars"]["tablets"].get("facts") if entry is not None else None
        if facts and str(facts.get("node", "")) == ident:
            # What the farm's Tablets add there stands as chips under one sentence, not as a line of its own each.
            name = slot_name(entry["pillars"]["tablets"]["slots"][0], language, owner.book.tablets)
            lines = [line for line in lines if not line.startswith(name)]
            card["lead"] = data_text(facts.get("lead"), language)
            card["chips"] = [data_text(fact, language) for fact in facts.get("chips", ())]
        card["tiles"] = [(line, any(line in each or each in line for each in chosen)) for line in lines]
        return tree.name(ident, language), data_text(part.get("node_notes", {}).get(ident), language), card

    def hover(self, slot, event):
        owner, view = self.owner, self.views[slot]
        if view.gesture is not None:
            owner.hide_tips()
            return
        if ident := view.sign_at(event.x, event.y):
            owner.tip.hide()
            if owner.hint.shown != (slot, ident):
                title, why, card = self.sign_card(slot, ident)
                owner.hint.later((slot, ident), title, why, event.x_root, event.y_root, card)
            return
        owner.hint.hide()
        ident = view.nearest(event.x, event.y)
        if not ident:
            owner.tip.hide()
            return
        owner.tip.show(ident, view.card(ident), event.x_root, event.y_root)

    # A column ---------------------------------------------------------------------------------------------------
    def band(self, sheet, width, number, title):
        """The column's head: its number, its name and its steps; returns the bottom."""
        owner, m, px = self.owner, self.m, sheet.px
        high, disc, arrow = m.at(62, 46), m.at(32, 28), m.at(26, 16)
        stops = [self.stop(step) for step in COLUMNS[number] if step in owner.steps()]
        # From pictures and two lines down to the bare name, until all steps fit beside the title.
        ways = [(False, False, 12), (False, False, 11), (False, False, 10)]
        if m.share > .4:
            ways = [(True, True, m.font(17, 16)), (True, True, 11), (False, True, 11), *ways[1:]]
        size, right = m.font(24, 20), width - m.at(8, 6)

        def fits(at):
            return next((way for way in ways if at + sum(self.stop_width(sheet, stop, *way) for stop in stops) +
                         arrow * (len(stops) - 1) <= right), None)
        band = sheet.lift()
        with sheet.on(band):
            x = m.at(14, 9)
            sheet.paint.disc(x + disc / 2, high / 2, disc, sheet.lift(.11), over=band)
            sheet.line(x + disc / 2, high / 2, str(number), m.font(18, 17), "bold", align="center")
            x += disc + m.at(12, 8)

            def end_of(size):
                return x + sheet.width_of(title, size, "bold") + m.at(12, 7)
            while (way := fits(end_of(size))) is None and size > 11:
                size -= 1
            sheet.line(x, high / 2, title, size, "bold")
            at, middle, bottom = end_of(size), high / 2, high
            if way is None:
                # No room beside the name: the steps in a line of their own.
                at = m.at(9, 6)
                way, middle = fits(at) or ways[-1], high + m.at(48, 36) / 2 - px(3)
                bottom = high + m.at(48, 36)
            widths = [self.stop_width(sheet, stop, *way) for stop in stops]
            spare = right - at - sum(widths) - arrow * (len(stops) - 1)
            space = min(px(64), arrow + max(0, spare) / max(1, len(stops)))
            for index, (stop, wide) in enumerate(zip(stops, widths)):
                if index:
                    sheet.sign("right", at + space / 2, middle, px(15), owner.palette.muted)
                    at += space
                self.draw_stop(sheet, at, middle, wide, stop, *way)
                at += wide
        # The band's lower corners are square: the card's colour cuts its rounded ones off.
        sheet.create_rectangle(0, bottom, width, bottom + px(16), fill=sheet.ground, width=0, tags=("band",))
        sheet.tag_lower("band")
        sheet.behind(0, 0, width, bottom + px(16), band, 16, tags=("band-fill",))
        return bottom

    def stop(self, step):
        """A step in the band: (step, name, what stands below it, picture, whether it is cut round)."""
        owner, language, state, entry = self.owner, self.owner.language, self.owner.shown_state(), self.owner.entry()
        if step in ("atlas", "league"):
            key = owner.tree_key(step)
            total = len(state.planned_nodes(key))
            below = text("set_of", language, count=len(state.placed_nodes(key)), total=total) \
                if state.is_planned(key) else text("points_of", language, count=total, total=owner.tree.size(key))
            return step, tree_title(owner, key), below, TREE_ART[key], False
        if step == "master":
            master = owner.master_id()
            return (step, self.master_name(master),
                    text("choices_of", language, count=len(owner.shown_choices(master)), total=MASTER_POINTS),
                    master_art(master, True), True)
        if step == "waystone":
            return step, step_name(step, language), self.tier(entry, short=True), WAYSTONE_ART, False
        if step == "tablets":
            if entry is None:
                plan = owner.device_plan()
                slots = [slot for slot in plan.slots if slot[4]]
                return (step, strategy_text("tablet_count", language, count=len(slots)), self.device_price(plan),
                        slots[0][1], False)
            view = owner.tablets()
            price = next((price for _level, _name, price, chosen, _need in view["levels"] if chosen), "")
            count = sum(group["count"] for group in view["groups"])
            return (step, strategy_text("tablet_count", language, count=count), f"≈ {price}" if price else "",
                    view["groups"][0]["art"], False)
        if entry is not None and (play := entry.get("play")):
            return step, data_text(play["label"], language), play_text("do", language), play["art"], True
        city = entry is not None and entry["pillars"]["location"].get("kind") == "city"
        return step, step_name("city" if city else "map", language), text("map_do", language), "", False

    def master_name(self, master):
        return self.owner.book.master_name(master, self.owner.language).split(",")[0]

    @staticmethod
    def device_price(plan):
        """"≈ 1,1 Chaos" out of the suggestion's line."""
        parts = plan.summary.split("  ·  ")
        return " ".join(parts[1].split(" ")[:3]) if len(parts) > 1 and parts[1].startswith("≈") else ""

    def tier(self, entry, short=False):
        """The Waystone in a few words (Fabi, 22.12.2026: "es ist ein T16 oder T15 8 Mod")."""
        tier, language = entry["pillars"]["waystone"]["tier"], self.owner.language
        if entry["pillars"]["waystone"].get("title") and not short:
            return data_text(entry["pillars"]["waystone"]["title"], language)
        if tier < 16:
            return text("tier", language, tier=tier)
        return text("tiers" if short else "best_waystone", language)

    def stop_width(self, sheet, stop, art, below, size):
        m, px = self.m, sheet.px
        _step, name, note, _art, _round = stop
        words = max(sheet.width_of(name, size, "bold"), sheet.width_of(note, 11) if below and note else 0)
        return round(words + m.at(26, 22) + m.at(26, 16) + (m.at(30, 26) + px(8) if art else 0))

    def draw_stop(self, sheet, x, middle, width, stop, art, below, size):
        """A step: its disc to tick off, its picture, its name and what it needs; a click on those leads to it."""
        owner, m, px = self.owner, self.m, sheet.px
        step, name, note, ref, circle = stop
        ident, tick, high = f"step:{step}", f"tick:{step}", m.at(48, 36)
        fill = sheet.lift(.11) if self.step == step else sheet.ground
        sheet.tile(x, middle - high / 2, x + width, middle + high / 2, fill, tags=(ident,))
        disc, pad = m.at(26, 22), m.at(8, 5)
        at = x + pad + disc / 2
        with sheet.on(fill):
            if owner.is_done(step):
                sheet.tick(at, middle, disc, (tick,))
            else:
                sheet.paint.disc(at, middle, disc, sheet.lift(.16), over=fill, tags=(tick,))
            at += disc / 2 + pad
            if art:
                icon = m.at(30, 26)
                if ref:
                    sheet.picture(ref, at + icon / 2, middle, icon, circle=circle, tags=(ident,))
                else:
                    sheet.sign("map", at + icon / 2, middle, icon, tags=(ident,))
                at += icon + px(8)
            if below and note:
                half = sheet.step_of(size, "bold") * .48
                sheet.line(at, middle - half, name, size, "bold", tags=(ident,))
                sheet.line(at, middle + half, note, 11, fill=mix_color(owner.palette.text, fill, .2), tags=(ident,))
            else:
                sheet.line(at, middle, name, size, "bold", tags=(ident,))
        sheet.tips[ident] = name, ("" if below or not note else note + "\n") + text("step_tip", owner.language)
        sheet.click(ident, lambda: owner.go_to(step))
        # The whole start of the step ticks it off, not only its disc.
        sheet.cover(tick, x, middle - high / 2, x + 2 * pad + disc, middle + high / 2)
        sheet.tips[tick] = text("tick", owner.language), text("tick_tip", owner.language)
        sheet.click(tick, lambda: owner.toggle_step(step))

    def finish_column(self, sheet, width, bottom):
        """The column's card behind everything; returns the height of the sheet."""
        height = max(round(bottom), sheet.room)
        # The band and what cuts its corners off go below the ground of the next step, which begins close under them:
        # they hid that ground's round upper corners.
        for tag in ("band", "band-fill"):
            sheet.tag_lower(tag)
        ident = sheet.ident("card")
        sheet.paint.box(0, 0, width, height, sheet.px(16), sheet.ground, over=sheet.back, tags=(ident,))
        sheet.tag_lower(ident)
        return height

    def block(self, sheet, step, x0, y0, x1, y1, draw):
        """A part of a column, lighter while its step is the next one. draw(left, right, top) on its ground returns
        its bottom; y1: how far down the block goes at least. Returns the bottom."""
        self.blocks[step] = y0
        pad, active = self.m.at(8, 6), self.step == step
        fill = sheet.lift() if active else sheet.ground
        with sheet.on(fill):
            bottom = max(y1, draw(x0 + pad, x1 - pad, y0 + pad) + pad)
        if active:
            sheet.behind(x0, y0, x1, bottom, fill)
        return bottom

    # 1 Verstehen ------------------------------------------------------------------------------------------------
    def draw_learn(self, sheet, width):
        m, px = self.m, sheet.px
        gap = pad = m.at(8, 6)
        top = self.band(sheet, width, 1, text("learn", self.owner.language)) + gap
        inner = width - 2 * gap
        right = round(inner * (.47 if m.narrow else .40 + .078 * m.share))
        if not m.narrow and len(self.signs("atlas", MAIN_TREE, self.owner.shown_state())) <= 3:
            right += round(inner * .03 * (1 - m.share))  # few signs beside the Atlas tree: more room for the other
        left = inner - right - gap
        # In a lower window the master's choices give way first: the league tree needs the room.
        self.tile = max(px(42), min(m.at(66, 42), px(66) - .15 * (px(892) - sheet.room)))
        master = self.master_height()
        # The league tree with all its signs, and with the row of its next point; lower windows scroll. A goal without a
        # strategy has more signs or the row of the leagues, and its page scrolls there anyway.
        league, extra = m.at(348, 290), {None: 0, "league": px(40)}
        if self.owner.entry() is None and self.signs("league", self.tree_key("league"), self.owner.shown_state()):
            league += m.at(0, 92)
        ends = {step: max(sheet.room - gap, top + league + more + gap + master) for step, more in extra.items()}
        bottom = ends.get(self.step, ends[None])
        self.moved = {}
        self.block(sheet, "atlas", gap, top, gap + left, bottom,
                   lambda x0, x1, y: self.draw_tree(sheet, "atlas", x0, x1, y, bottom - pad))
        x, split = gap + left + gap, bottom - master - gap
        self.block(sheet, "league", x, top, x + right, split,
                   lambda x0, x1, y: self.draw_tree(sheet, "league", x0, x1, y, split - pad))
        self.block(sheet, "master", x, split + gap, x + right, bottom,
                   lambda x0, x1, y: self.draw_master(sheet, x0, x1, y))
        self.ends = {slot: ({step: end - less - pad for step, end in ends.items()}, *self.ends[slot])
                     for slot, less in (("atlas", 0), ("league", master + gap))}
        return self.finish_column(sheet, width, bottom + gap)

    def draw_tree(self, sheet, slot, x0, x1, y, bottom):
        """A tree's title with its buttons, and the place of its canvas; returns the bottom."""
        owner, m, px, language = self.owner, self.m, sheet.px, self.owner.language
        key, state, pending = self.tree_key(slot), owner.shown_state(), owner.pending()
        high, button = m.at(38, 32), m.at(32, 29)
        middle, right, title = y + high / 2, x1 - px(2), tree_title(owner, key)
        sheet.round_button(right - button / 2, middle, button, "sliders", lambda: self.open_tools(slot),
                           (text("tools", language), text("tools_tip", language)))
        right -= button + px(8)
        view = self.views.get(slot)
        self.moved[slot] = view is not None and view.own_subtree == key and view.center is not None
        allocation, chips = state.allocation_of(key), []
        waiting = waiting_choices(allocation, owner.advice_goal(key), owner.tree.members(key)) \
            if not (pending or key == owner.tree_key(slot) and owner.is_done(slot)) else ()
        if waiting:
            chips.append((text("open_choice", language), "question", OPEN_MARK,
                          lambda: self.open_choice(slot, waiting[0])))
        if not pending and not state.goals.get(key) and allocation.spent(key):
            asked = self.asked == key
            chips.append((text("clear_ask", language) if asked else page_text("clear", language), "trash",
                          DANGER if asked else "", lambda: self.ask_clear(key)))
        if self.moved[slot]:
            chips.append((text("overview", language), "", "", lambda: self.overview(slot)))
        size = m.font(19, 17)
        for label, sign, color, command in chips:
            wide = sheet.chip_size({"text": label, "sign": sign})
            if right - wide - px(8) >= x0 + px(6) + sheet.width_of(title, max(11, size - 2), "bold"):
                sheet.chip(right - wide, middle, label, sign=sign, color=color, command=command)
            elif sign and right - button - px(8) >= x0 + px(6) + sheet.width_of(title, 11, "bold"):
                wide = button  # too narrow for its words: the sign alone
                sheet.round_button(right - wide / 2, middle, wide, sign, command, (label, ""),
                                   **({"tone": "bad"} if color else {}))
            else:
                continue
            right -= wide + px(8)
        entry, note = owner.entry(), None
        if entry is not None and key == MAIN_TREE:
            note = tree_hint(entry, "atlas_tree", language)
            note = note and note[1]
        elif self.tree_part(key):
            note = pillar_tile(entry, "league_tree", title, language)
        room = right - x0 - px(8) - (px(28) if note else 0)
        end = sheet.line(x0 + px(6), middle, title, sheet.fitting(title, size, room), "bold",
                         tags=(f"note:{slot}",))
        if note:
            sheet.tips[f"note:{slot}"] = title, note.plain()
            if end + px(34) <= right:
                sheet.info(end + px(18), middle, sheet.ground, tags=(f"note:{slot}",))
        y += high + px(4)
        own = key == owner.tree_key(slot)
        if slot == "league" and self.others_shown():
            y = self.league_row(sheet, x0, x1, y) + px(4)
        self.ends[slot] = y, 0  # the top of its canvas without the row of the next point, and that row
        if not pending and state.is_planned(key):
            if own:
                self.ends[slot] = y, px(4) + (self.next_height(sheet) if state.next_nodes(key) else 0)
                if self.step == slot:
                    y = self.next_row(sheet, x0, x1, y, key, state) + px(4)
        elif not pending and not allocation.spent(key) and slot in owner.steps():
            # A farm goal that says nothing about this tree, or the own tree before its first point.
            y = self.empty_row(sheet, x0, x1, y, slot) + px(4)
            self.ends[slot] = y, 0
        self.spots[slot] = (round(x0), round(y), round(x1 - x0), round(max(px(120), bottom - y)), sheet.ground)
        return bottom

    def others_shown(self):
        """True while the league tree beside the Atlas tree is not the farm goal's: the leagues stand above it."""
        return self.owner.league_shown() != self.owner.league_key()

    def league_row(self, sheet, x0, x1, y):
        """The leagues to look at while no farm goal fixes one, or beside the farm goal's; a click on that one leads
        back to it."""
        owner, m, px = self.owner, self.m, sheet.px
        keys = TREE_ORDER[1:]
        size = min(m.at(38, 32), (x1 - x0) / len(keys) - px(4))
        step = min((x1 - x0) / len(keys), size + px(14))
        for index, key in enumerate(keys):
            x, ident = x0 + index * step + size / 2 + px(2), f"league:{key}"
            sheet.tile(x - size / 2, y, x + size / 2, y + size, owner.palette.pick if key == owner.league_shown() else
                       sheet.lift(), 10, tags=(ident,))
            sheet.picture(TREE_ART[key], x, y + size / 2, size * .76, tags=(ident,))
            name = owner.tree.tree_name(key, owner.language)
            sheet.said.append(name)
            sheet.tips[ident] = name, ""
            sheet.click(ident, lambda key=key: owner.show_league(key))
        return y + size

    def empty_row(self, sheet, x0, x1, y, slot):
        """A tree without a point: a goal plans it, else each click on a node does."""
        px, language, high = sheet.px, self.owner.language, self.m.at(34, 31)
        label = text("pick_goal", language)
        wide = min(x1 - x0, sheet.width_of(label, 11, "bold") + px(52))
        sheet.pill(x0, y, x0 + wide, label, lambda: self.open_tools(slot), height=high, size=11, sign="down",
                   tip=(text("goal_of", language), text("empty_tree", language)))
        return y + high

    def next_height(self, sheet):
        """How high the row of the next point is: two lines of its smallest letters fit, however large one writes."""
        return max(self.m.at(42, 36), 2 * sheet.step_of(9, "bold"))

    def next_row(self, sheet, x0, x1, y, key, state):
        """The next point to set in the game, and that it is set."""
        owner, m, px, language = self.owner, self.m, sheet.px, self.owner.language
        following = state.next_nodes(key)
        if not following:
            return y
        ident, high, tag, button = following[0], self.next_height(sheet), "next", m.at(34, 31)
        node, option = owner.tree.nodes[ident], state.allocation_of(key).choices.get(ident)
        name, done, size = owner.tree.name(ident, language), text("set_on", language), m.at(34, 30)
        # The option in the strategy's words or the game's, shortened only where even small letters need more room.
        known = data_text(self.tree_part(key).get("labels", {}).get(option), language) if option else ""
        for limit in (200, 60, 44, 30):
            label = known or option and choice_label(owner.tree, ident, option, language, limit)
            words = f"{name}: {label}" if label else name
            if len(sheet.lines_of(words, 9, x1 - x0 - button - size - px(18))) <= 2:
                break
        wide = sheet.width_of(done, 11, "bold") + px(30)
        room = x1 - x0 - wide - size - px(18)
        if len(sheet.lines_of(words, 10, room)) <= 2 and \
                all(sheet.width_of(word, 9, "bold") <= room for word in words.split()):
            sheet.pill(x1 - wide, y + (high - button) / 2, x1, done, lambda: owner.place_next(key), height=button,
                       size=11)
        else:
            wide = button  # the point's name needs the room: the button as a tick
            sheet.round_button(x1 - wide / 2, y + high / 2, wide, "check", lambda: owner.place_next(key), (done, ""))
        sheet.picture(f"atlas/tree/{node['icon']}" if "icon" in node else "", x0 + size / 2, y + high / 2, size,
                      circle=True, tags=(tag,))
        sheet.block_words(x0 + size + px(8), y + high / 2, words, 11, x1 - x0 - wide - size - px(18), tags=(tag,),
                          least=9, high=high)
        sheet.tips[tag] = (text("up_next", language) + ": " + name,
                           "\n".join(node_lines(owner.tree, ident, language, option)))
        sheet.click(tag, lambda: self.look_at(ident))
        return y + high

    def master_height(self):
        m = self.m
        return 2 * m.at(8, 6) + m.at(40, 34) + m.at(8, 6) + 4 * self.tile + 3 * m.at(8, 5)

    def draw_master(self, sheet, x0, x1, y):
        """The Atlas master: who, his twelve choices as in the game, the chosen ones by name."""
        owner, m, px, language, book = self.owner, self.m, sheet.px, self.owner.language, self.owner.book
        master = owner.master_id()
        chosen = owner.shown_choices(master)
        high, face = m.at(40, 34), m.at(34, 28)
        others = [ident for ident in book.master_ids() if ident != master]
        name, entry = self.master_name(master), owner.entry()
        note = pillar_tile(entry, "master", name, language) if entry is not None and \
            entry["pillars"]["master"]["master"] == master else None
        room, own = x1 - x0 - len(others) * (face + px(10)) - px(38), face
        mark = px(26) if note and sheet.width_of(name, 10, "bold") <= room - face - px(26) else 0
        room -= mark
        if sheet.width_of(name, 10, "bold") > room - face:
            own = -px(1)  # the name alone, his picture stands in the way above
        size = sheet.fitting(name, m.font(19, 17), room - own, least=9)
        right = x0 + own + px(28) + sheet.width_of(name, size, "bold") + mark
        sheet.tile(x0, y, right, y + high, owner.palette.pick, 99, tags=("master-note",))
        with sheet.on(owner.palette.pick):
            if own > 0:
                sheet.picture(master_art(master, True), x0 + px(4) + face / 2, y + high / 2, face, circle=True)
            end = sheet.line(x0 + own + px(13), y + high / 2, name, size, "bold", tags=("master-note",))
            if mark:
                sheet.info(end + px(18), y + high / 2, owner.palette.pick, tags=("master-note",))
        if note:  # behind the name too: a small window has no room for the i
            sheet.tips["master-note"] = name, note.plain()
        x = right + px(10) + face / 2
        for ident in others:
            tag, label = f"master:{ident}", book.master_name(ident, language)
            sheet.paint.disc(x, y + high / 2, face + px(4), sheet.lift(), over=sheet.ground, tags=(tag,))
            sheet.picture(master_art(ident, True), x, y + high / 2, face, circle=True, shade=.62, tags=(tag,))
            sheet.said.append(label)
            sheet.tips[tag] = label, ""
            sheet.click(tag, lambda ident=ident: owner.show_master(ident))
            x += face + px(10)
        y += high + m.at(8, 6)
        tile, gap = self.tile, m.at(8, 5)
        for row, options in enumerate(book.rows(master)):
            for column, option in enumerate(options):
                ident = option["id"]
                tag, on = f"opt:{ident}", ident in chosen
                left, top = x0 + column * (tile + gap), y + row * (tile + gap)
                sheet.tile(left, top, left + tile, top + tile, owner.palette.pick if on else sheet.ground, 10,
                           tags=(tag,))
                sheet.picture(option_art(ident, on), left + tile / 2, top + tile / 2, tile * .86,
                              shade=1.0 if on else .72, tags=(tag,))
                sheet.tips[tag] = choice_tip(owner, master, ident)
                sheet.click(tag, lambda ident=ident: owner.toggle_master(ident))
        bottom = y + 4 * tile + 3 * gap
        self.draw_choices(sheet, x0 + 3 * tile + 2 * gap + m.at(14, 10), x1, y, bottom, master, chosen)
        return bottom

    def draw_choices(self, sheet, x0, x1, y0, y1, master, chosen):
        """The chosen choices by name with what they do behind the i, his portrait above them where there is room."""
        owner, m, px, language = self.owner, self.m, sheet.px, self.owner.language
        if not chosen:
            fill = sheet.lift()
            sheet.tile(x0, y0, x1, y1, fill)
            with sheet.on(fill):
                sheet.block_words(x0 + px(14), (y0 + y1) / 2, strategy_text("none_chosen", language), 12,
                                  x1 - x0 - px(28), weight="normal")
            return
        names = [owner.book.option_name(ident, language) for ident in chosen]
        # The i only where the longest word keeps its room; the whole row has the tip either way.
        words = max(sheet.width_of(word, 11, "bold") for name in names for word in name.split())
        gap, info = px(6), px(30) if x1 - x0 > px(170) and x1 - x0 - px(50) >= words else 0
        room, size = x1 - x0 - px(20) - info, m.font(16, 15)
        while size > 10 and any(sheet.width_of(name, size, "bold") > room for name in names):
            size -= 1
        single = all(sheet.width_of(name, size, "bold") <= room for name in names)
        size = size if single else m.font(16, 15)
        high = m.at(34, 32) if single else m.at(44, 40)
        portrait = y1 - y0 - len(chosen) * (high + gap) - px(2)
        if portrait >= px(64) and x1 - x0 >= px(120):
            sheet.paint.image(cover_icon(sheet, master_art(master), x1 - x0, min(portrait, (x1 - x0) * .8), px(12)),
                              x0, y0, "nw")
        elif len(chosen) == MASTER_POINTS:
            high = (y1 - y0 - gap * (len(chosen) - 1)) / len(chosen)
        y = y1 - len(chosen) * high - (len(chosen) - 1) * gap
        fill = sheet.lift()
        # All names in the same letters.
        while size > 8 and any(len(lines := sheet.lines_of(name, size, room)) * sheet.step_of(size, "bold") >
                               high - px(4) or any(sheet.width_of(line, size, "bold") > room for line in lines)
                               for name in names):
            size -= 1
        for ident, name in zip(chosen, names):
            tag = f"row:{ident}"
            sheet.tile(x0, y, x1, y + high, fill, 9, tags=(tag,))
            with sheet.on(fill):
                sheet.block_words(x0 + px(10), y + high / 2, name, size, room, tags=(tag,), least=8, high=high - px(4))
                if info:
                    sheet.info(x1 - px(17), y + high / 2, fill, tags=(tag,))
            sheet.tips[tag] = choice_tip(owner, master, ident)
            y += high + gap

    # 2 Besorgen -------------------------------------------------------------------------------------------------
    def draw_get(self, sheet, width):
        m, known = self.m, self.owner.entry() is not None
        gap = m.at(8, 6)
        y = self.band(sheet, width, 2, text("get", self.owner.language)) + gap
        draw = self.draw_waystone if self.owner.waystone_entry() is not None else self.draw_any_waystone
        y = self.block(sheet, "waystone", gap, y, width - gap, 0, lambda x0, x1, top: draw(sheet, x0, x1, top)) + gap
        draw, bottom = self.draw_tablets if known else self.draw_device, sheet.room - gap - m.at(8, 6)
        y = self.block(sheet, "tablets", gap, y, width - gap, 0,
                       lambda x0, x1, top: draw(sheet, x0, x1, top, bottom))
        return self.finish_column(sheet, width, y + gap)

    def draw_waystone(self, sheet, x0, x1, y):
        """The Waystone in a few words, its values, Trade and the stash search: the strategy's, else what goes well
        with the goal (poe2_goal_tips; Fabi, 23.12.2026)."""
        owner, m, px, language = self.owner, self.m, sheet.px, self.owner.language
        entry, known = owner.waystone_entry(), owner.entry() is not None
        view = waystone_view(owner.book, entry, language)
        size, high = m.at(96, 72), m.at(34, 31)
        sheet.picture(WAYSTONE_ART, x0 + size / 2, y + size / 2 + px(2), size)
        left, right = x0 + size + m.at(16, 10), x1
        sheet.round_button(right - high / 2, y + high / 2, high, "copy", owner.copy_waystone,
                           (text("copy", language), ""))
        right -= high + px(8)
        points, part = m.font(19, 17), entry["pillars"]["waystone"]
        title = self.tier(entry) if known else step_name("waystone", language)
        # One search cannot ask for "T16, or T15 with 8 mods": what each of them shows.
        least = part.get("tier_min") or part["tier"]
        searches = text("searches" if least < part["tier"] else "searches_one" if least > 15 else "searches_from",
                        language, tier=part["tier"], least=least)
        info = px(28)
        trade = sheet.width_of(text("trade", language), 11, "bold") + px(52)
        if not owner.trade_open:
            pass
        elif left + sheet.width_of(title, points - 1, "bold") + info + trade > right:
            # Trade as its sign alone where the words need the room.
            sheet.round_button(right - high / 2, y + high / 2, high, "external", owner.trade_waystone,
                               (text("trade", language), ""))
            right -= high + px(8)
        else:
            sheet.pill(right - trade, y, right, text("trade", language), owner.trade_waystone, height=high, size=11,
                       sign="external")
            right -= trade + px(8)
        room = right - left - info
        points = sheet.fitting(title, points, room, least=11)
        used = max(sheet.width_of(line, points, "bold") for line in sheet.lines_of(title, points, room))
        sheet.block_words(left, y + high / 2, title, points, room)
        hint = view["hint"][:1].upper() + view["hint"][1:]
        note = view["note"] if part.get("title") else ""
        sheet.info(left + used + px(16), y + high / 2, sheet.ground,
                   tip=(title, "\n".join(filter(None, (hint and hint + ".", note, searches if owner.trade_open else "")))
                        if known else owner.waystone_reason()))
        if not view["mods"]:
            return y + size
        first, chip, size_low = y + high + m.at(10, 6), m.at(32, 29), size - px(4)
        at = sheet.line(left, first + chip / 2, view["label"], 11, "bold")
        notes = [text("wanted_tip", language)]
        notes += [text("wanted_first", language)] if any(each.bold for each in view["mods"]) else []
        notes += [text("wanted_not", language)] if any(each.strike for each in view["mods"]) else []
        sheet.info(at + px(16), first + chip / 2, sheet.ground, tip=(view["label"], "\n".join(notes)))
        chips = [{"text": each.label, "strike": each.strike, **({"tone": "dim"} if each.strike else {}),
                  **({"sign": "star"} if each.bold else {})} for each in view["mods"]]
        if m.share > .4 and sheet.rows_of(chips, x1 - left, 11) < 3:
            return max(sheet.flow(left, x1, first, chips, start=at + px(36), height=chip), y + size)
        # Two rows of them in a small window, in smaller letters if need be.
        size = 11 if sheet.rows_of(chips, x1 - x0, 11) < 3 else 10
        return sheet.flow(x0, x1, max(first + chip + px(6), y + size_low), chips, height=chip, size=size)

    def draw_any_waystone(self, sheet, x0, x1, y):
        """Without a strategy and a goal nothing is known about the Waystone."""
        size, name = self.m.at(64, 52), step_name("waystone", self.owner.language)
        sheet.picture(WAYSTONE_ART, x0 + size / 2, y + size / 2, size)
        at = sheet.line(x0 + size + sheet.px(14), y + size / 2, name, self.m.font(19, 17), "bold")
        sheet.info(at + sheet.px(18), y + size / 2, sheet.ground,
                   tip=(name, text("waystone_note", self.owner.language)))
        return y + size

    def level_fields(self, sheet, x0, x1, y, levels):
        """The price levels: their names and what all the Tablets cost; what each asks for is behind the title's i."""
        owner, m, px = self.owner, self.m, sheet.px
        gap, high, pad = m.at(8, 6), m.at(56, 41), m.at(13, 9)
        wide = (x1 - x0 - gap * (len(levels) - 1)) / len(levels)
        names, size = m.font(18, 16), m.font(25, 21)
        while size > 9 and any(sheet.width_of(name, names, "bold") + sheet.width_of(price or "–", size, "bold") +
                               2 * pad + px(6) > wide for _level, name, price, _chosen, _need in levels):
            size -= 1
            names = max(9, names - (size % 2))
        for index, (level, name, price, chosen, need) in enumerate(levels):
            left, ident = x0 + index * (wide + gap), f"level:{level}"
            fill = owner.palette.pick if chosen else sheet.lift()
            sheet.tile(left, y, left + wide, y + high, fill, tags=(ident,))
            with sheet.on(fill):
                sheet.line(left + pad, y + high / 2, name, names, "bold", LEVEL_INKS[level], tags=(ident,))
                sheet.line(left + wide - pad, y + high / 2, price or "–", size, "bold", align="right", tags=(ident,))
            sheet.tips[ident] = name, need
            sheet.click(ident, lambda level=level: owner.set_level(level))
        return y + high

    def draw_tablets(self, sheet, x0, x1, y, bottom):
        """The Tablets of a strategy: how long they last, the price levels, each kind with what it must have and what
        one costs, the bonus modifiers. Fills the room down to bottom."""
        owner, m, px, language = self.owner, self.m, sheet.px, self.owner.language
        view, part = owner.tablets(), owner.entry()["pillars"]["tablets"]
        prices = tablet_prices(part, view["level"], owner.book.tablets)
        gap, high = m.at(10, 7), m.at(34, 31)
        priced = any(price for _level, _name, price, _chosen, _need in view["levels"])
        title, lines = tablets_title(owner, view), []
        if priced or not prices["priced"]:
            # Without trade the field below says the name: here only how long they last.
            title = text("last_unique" if prices["uniques"] else "last", language, count=prices["count"],
                         uses=prices["uses"])
        if priced:
            lines.append(text("last_tip", language, count=prices["count"]))
        note = pillar_tile(owner.entry(), "tablets", title, language)
        lines += [note.plain()] if note else []
        lines += [f"{name}: {need}" for _level, name, _price, _chosen, need in view["levels"] if need]
        if prices["uniques"] and prices["priced"]:
            lines.append(text("unique_tip", language))
        size, day = m.font(19, 17), view["day"] if priced else ""
        wide = sheet.chip_size({"text": day}) if day else 0
        if sheet.width_of(title, size - 2, "bold") + px(38) + wide > x1 - x0:
            # No room for the day beside it: it goes behind the i.
            lines, day, wide = [*lines, day], "", 0
        size = sheet.fitting(title, size, x1 - x0 - wide - px(38))
        at = sheet.line(x0 + px(2), y + high / 2, title, size, "bold")
        if any(lines):
            sheet.info(at + px(18), y + high / 2, sheet.ground, tip=(title, "\n".join(filter(None, lines))))
        if day:
            sheet.chip(x1 - wide, y + high / 2, day, tone="dim")
        y += high + m.at(6, 4)
        if priced:
            y = self.level_fields(sheet, x0, x1, y, view["levels"]) + gap
        # The bonus first, to know its height; then it moves to its place below the Tablets. With its values only
        # where the Tablets stay large beside them.
        single = len(view["groups"]) == 1
        for open_ in (True, False) if single and m.share > .4 else (False,):
            mark = sheet.mark_here()
            bonus = self.draw_bonus(sheet, x0, x1, part, prices, view, open_)
            until = sheet.mark_here()
            room = bottom - y - (bonus + gap if bonus else 0)
            if not open_ or room >= self.kind_height(sheet, part, prices) + px(100):
                break
            sheet.delete(*range(mark + 1, until))
        end = (self.draw_kind if single else self.draw_kinds)(sheet, x0, x1, y, room, part, prices, view)
        if not bonus:
            return end
        sheet.shift(mark, end + gap, until)
        return end + gap + bonus

    def head_height(self, sheet):
        """How high a field's name is: two lines of its smallest letters fit, however large one writes."""
        return max(self.m.at(38, 32), 2 * sheet.step_of(9, "bold"))

    def tablet_head(self, sheet, x0, x1, y, name, art, value, note="per_map"):
        """A field's name with what all of its Tablets cost per map; returns the bottom."""
        m, px = self.m, sheet.px
        high, left, right = self.head_height(sheet), x0 + px(4), x1 - px(4)
        if value:
            price = m.font(25, 21)
            while price > 13 and sheet.width_of(f"≈ {value}", price, "bold") > (x1 - x0) * .42:
                price -= 1
            right = sheet.price(right, y + high / 2, value, text(note, self.owner.language), price, 11) - px(10)
        icon = m.at(28, 25)
        # Large writing in a small window: the name needs the picture's place, the Tablets below show it anyway.
        if art and len(sheet.lines_of(name, 9, right - left - icon - px(10))) * sheet.step_of(9, "bold") <= high:
            sheet.picture(art, left + icon / 2, y + high / 2, icon)
            left += icon + px(10)
        sheet.block_words(left, y + high / 2, name, m.font(20, 18), right - left, least=9, high=high)
        return y + high

    def must_line(self, sheet, x0, middle, right, wanted, size, ident, high=None):
        """A required modifier: its name, its range, "Pflicht" and the whole line behind the i. Where the room is short
        the letters shrink, then the range goes behind the i too. high: the most the chip may take."""
        px = sheet.px
        name, value, line = wanted
        label = text("required", self.owner.language)
        chip = sheet.width_of(label, 10, "bold") + px(24)

        def width(points, value):
            return (sheet.width_of(name, points, "bold") + px(10) + chip + px(28)
                    + (sheet.width_of(value, points, "bold") + px(7) if value else 0))
        sheet.tips[ident] = f"{name} {value}".strip(), plain_range(line, self.owner.language)
        while size > 9 and width(size, value) > right - x0:
            if value and size <= 11:
                value = ""
                continue
            size -= 1
        at = sheet.line(x0, middle, name, size, "bold", tags=(ident,))
        if value:
            at = sheet.line(at + px(7), middle, value, size, "bold", WANTED, tags=(ident,))
        at += px(10)
        half = min(px(28), high or px(28)) / 2
        sheet.paint.box(at, middle - half, at + chip, middle + half, half, WANTED_CHIP, over=sheet.ground, tags=(ident,))
        sheet.line(at + chip / 2, middle, label, 10, "bold", WANTED, align="center", tags=(ident,))
        sheet.info(at + chip + px(17), middle, sheet.ground, tags=(ident,))

    def actions(self, group):
        """What a kind of Tablet offers: {"trade", "copy", "craft": command} (poe2_atlas_strategy_ui.tablet_view)."""
        owner, found = self.owner, {}
        for _label, key, _primary in group["buttons"]:
            _tablet, action, index = key.split(":")
            if action == "trade" and not owner.trade_open:
                continue
            found[action] = {"craft": lambda index: owner.craft_tablet(), "trade": owner.trade_tablet,
                             "copy": owner.copy_tablet}[action], int(index)
        return {action: (lambda command=command, index=index: command(index))
                for action, (command, index) in found.items()}

    def craft_tip(self, group):
        """What a plain Tablet to craft on costs."""
        return text("craft", self.owner.language), group["chips"][-1].label if group["chips"] else ""

    def kind_height(self, sheet, part, prices):
        """What a single kind of Tablet needs besides its tiles."""
        m = self.m
        rows = max(len(tablet_mods(part)[0][2]), 1 if prices["slots"][0]["each"] is not None else 0)
        return (m.at(8, 6) + self.head_height(sheet) + m.at(8, 5) + m.at(4, 2) + m.at(40, 34) * rows + m.at(6, 4) + m.at(44, 38)
                + m.at(12, 9))

    def draw_kind(self, sheet, x0, x1, y, room, part, prices, view):
        """One kind of Tablet: each as a large tile, what it must have, what one costs, its searches."""
        owner, m, px, language = self.owner, self.m, sheet.px, self.owner.language
        group, count, first = view["groups"][0], view["groups"][0]["count"], y
        pad, gap, fill = m.at(12, 9), m.at(8, 6), sheet.lift()
        x0, x1 = x0 + pad, x1 - pad
        wide = min((x1 - x0 - gap * (count - 1)) / count, px(230))
        mods = [mod_facts(owner.book, part, mod, language) for mod in tablet_mods(part)[0][2]]
        line, foot = m.at(40, 34), m.at(44, 38)
        rows = max(len(mods), 1 if prices["slots"][0]["each"] is not None else 0)
        high = max(px(84), min(wide * 1.12, room - self.kind_height(sheet, part, prices)))
        with sheet.on(fill):
            y = self.tablet_head(sheet, x0, x1, y + m.at(8, 6), group["name"], group["mechanic_art"],
                                 per_map(owner, prices, view["level"])) + m.at(8, 5)
            left = (x0 + x1 - count * wide - (count - 1) * gap) / 2
            for index in range(count):
                x = left + index * (wide + gap)
                sheet.tile(x, y, x + wide, y + high)
                sheet.tablet(group, x + wide / 2, y + high / 2, min(wide, high) * .84)
            y += high + m.at(4, 2)
            right, each = x1 - px(4), prices["slots"][0]["each"]
            if each is not None:
                right = sheet.price(right, y + line / 2, price_label(each, owner.book.tablets, language),
                                    text("per_tablet", language) if m.share > .4 or not mods else "", m.font(20, 18),
                                    11) - px(10)
            for index, wanted in enumerate(mods):
                self.must_line(sheet, x0 + px(4), y + line * (index + .5), x1 if index else right, wanted,
                               m.font(17, 16), f"must:{index}")
            y += line * rows + m.at(6, 4)
            actions = self.actions(group)
            specs = [(text(key, language), actions[key], sign, tip) for key, sign, tip in
                     (("copy", "copy", None), ("trade", "external", None), ("craft", "tools", self.craft_tip(group)))
                     if key in actions]
            wide = (x1 - x0 - gap * (len(specs) - 1)) / max(1, len(specs))
            for index, (label, command, sign, tip) in enumerate(specs):
                x = x0 + index * (wide + gap)
                sheet.pill(x, y, x + wide, label, command, height=foot, size=m.font(17, 16), sign=sign,
                           lead=sign != "external", tip=tip)
            y += foot + pad if specs else pad
        sheet.behind(x0 - pad, first, x1 + pad, y, fill)
        return y

    def draw_kinds(self, sheet, x0, x1, y, room, part, prices, view):
        """Several kinds of Tablets, each in a row of its own."""
        owner, m, first, groups = self.owner, self.m, y, view["groups"]
        pad, gap, fill = m.at(10, 7), m.at(8, 6), sheet.lift()
        head = self.head_height(sheet) + 2 * m.at(6, 4)
        high = max(m.at(60, 51), min(m.at(118, 100), (room - head - pad - gap * (len(groups) - 1)) / len(groups)))
        with sheet.on(fill):
            y = self.tablet_head(sheet, x0 + pad, x1 - pad, y + m.at(6, 4), tablets_title(owner, view), "",
                                 per_map(owner, prices, view["level"]),
                                 "per_map_unique" if prices["uniques"] else "per_map") + m.at(6, 4)
            for index, (group, slot) in enumerate(zip(groups, prices["slots"])):
                self.draw_row(sheet, x0 + pad, x1 - pad, y, high, index, group, slot, part)
                y += high + gap
            y += pad - gap
        sheet.behind(x0, first, x1, y, fill)
        return y

    def draw_row(self, sheet, x0, x1, y, high, index, group, slot, part):
        """A kind of Tablet in a line: picture, name and price above, its modifier and its searches below."""
        owner, m, px, language, fill = self.owner, self.m, sheet.px, self.owner.language, sheet.lift()
        sheet.tile(x0, y, x1, y + high, fill)
        with sheet.on(fill):
            size, roomy = min(high - px(8), m.at(90, 72)), m.share > .4 and high >= px(64)
            sheet.tablet(group, x0 + px(6) + size / 2, y + high / 2, size * .94)
            left, right = x0 + size + m.at(20, 13), x1 - m.at(12, 8)
            # A low row: the lower line stands further down and its button and chip are smaller, or they would reach
            # into the price above.
            low = high < px(64)
            upper, lower, end = y + high * (.27 if low else .29), y + high * (.745 if low else .7), x1 - m.at(12, 8)
            if slot["each"] is not None:
                end = sheet.price(right, upper, price_label(slot["each"], owner.book.tablets, language),
                                  text("per_tablet", language) if roomy else "", m.font(20, 17), 11)
            elif tablet_mods(part)[index][0].startswith(UNIQUE_PREFIX):
                words = text("one_per_map", language, count=group["count"])
                start = right - sheet.chip_size({"text": words})
                if sheet.width_of(group["name"], 10, "bold") <= start - left - px(8):
                    # Where the name needs the room, the field's title says it alone.
                    end = start
                    sheet.chip(end, upper, words, height=28 if roomy else 24)
            name, at, icon = group["name"], left, m.at(24, 21)
            if group["mechanic_art"] and end - at - icon - px(16) >= sheet.width_of(name, 11, "bold"):
                # Where the name needs the room, the picture of the Tablet says it alone.
                sheet.picture(group["mechanic_art"], at + icon / 2, upper, icon)
                at += icon + px(8)
            sheet.block_words(at, upper, name, m.font(18, 16), end - at - px(8), least=8, high=high * .42)
            actions, button = self.actions(group), min(m.at(34, 30), high * (.45 if low else .54))
            for key, sign in (("trade", "external"), ("copy", "copy"), ("craft", "tools")):
                if key not in actions:
                    continue
                wide = sheet.width_of(text(key, language), 11, "bold") + px(52)
                if key == "trade" and roomy:
                    sheet.pill(right - wide, lower - button / 2, right, text(key, language), actions[key],
                               height=button, size=11, sign=sign)
                else:
                    wide = button
                    sheet.round_button(right - wide / 2, lower, wide, sign, actions[key],
                                       self.craft_tip(group) if key == "craft" else (text(key, language), ""))
                right -= wide + px(6)
            ident, mods = f"must:{index}", tablet_mods(part)[index][2]
            if mods:
                self.must_line(sheet, left, lower, right - px(4), mod_facts(owner.book, part, mods[0], language),
                               m.font(17, 16), ident, button)
            elif lines := [line for line, kind in group["mods"] if kind == "must"]:
                first, room = plain_range(lines[0], language), right - left - px(28)
                size = sheet.fitting(first, m.font(17, 16), room, least=9)
                sheet.block_words(left, lower, first, size, room, tags=(ident,), least=9)
                used = max(sheet.width_of(line, size, "bold") for line in sheet.lines_of(first, size, room))
                sheet.info(left + min(room, used) + px(16), lower, fill, tags=(ident,))
                sheet.tips[ident] = name, "\n".join(plain_range(line, language) for line in lines)

    def draw_bonus(self, sheet, x0, x1, part, prices, view, open_):
        """The bonus modifiers at the top of the sheet, open_: with their ranges as chips, else behind the i; returns
        the height, 0 without any."""
        owner, m, px, language = self.owner, self.m, sheet.px, self.owner.language
        extra = list(dict.fromkeys(mod for _base, _count, _mods, more in tablet_mods(part) for mod in more))
        if not extra:
            return 0
        count = bonus_count(part, prices, view["level"], owner.book.tablets)
        title = bonus_title(count, language, owner.book.tablets)
        facts = [mod_facts(owner.book, part, mod, language) for mod in extra]
        fill, edge, pad, high = sheet.lift(), m.at(8, 6), m.at(14, 10), m.at(32, 30)
        with sheet.on(fill):
            size = sheet.fitting(title, m.font(17, 16), x1 - x0 - 2 * pad - px(28))
            at = sheet.line(x0 + pad, edge + high / 2, title, size, "bold")
            bottom = edge + high
            if open_:
                x, y, chip = x0 + pad - px(2), bottom + px(3), m.at(30, 28)
                for name, value, line in facts:
                    if x > x0 + pad and x + sheet.value_width(name, value) > x1 - pad + px(4):
                        x, y = x0 + pad - px(2), y + chip + px(8)
                    x = sheet.value_chip(x, y + chip / 2, name, value, height=chip,
                                         tip=(name, plain_range(line, language))) + px(8)
                bottom = y + chip + px(4)
            else:
                sheet.info(at + px(18), edge + high / 2, fill, tags=("bonus",))
                sheet.tips["bonus"] = title, "\n".join(f"{name}: {value}" if value else name
                                                       for name, value, _line in facts)
        bottom = round(bottom + edge)
        sheet.behind(x0, 0, x1, bottom, fill)
        return bottom

    def draw_device(self, sheet, x0, x1, y, _bottom):
        """Without a strategy: the Map Device's suggestion for the goal, one of its Tablets in detail."""
        owner, m, px, language = self.owner, self.m, sheet.px, self.owner.language
        plan, high, gap, size = owner.device_plan(), m.at(38, 33), m.at(8, 6), m.font(19, 17)
        if plan is None:
            name = step_name("tablets", language)
            at = sheet.line(x0 + px(2), y + high / 2, name, size, "bold")
            sheet.info(at + px(18), y + high / 2, sheet.ground, tip=(name, text("no_plan", language)))
            return sheet.pill(x0, y + high + gap, x1, text("pick_farm", language), self.show_goals,
                              height=m.at(46, 40), size=m.font(17, 16))
        title, *more = plan.summary.split("  ·  ")
        words = max(high, sheet.step_of(size, "bold") * min(2, len(sheet.lines_of(title, size, x1 - x0 - px(4)))))
        sheet.block_words(x0 + px(2), y + words / 2, title, size, x1 - x0 - px(4))
        y += words + px(6)
        if more:
            y = sheet.flow(x0, x1, y, [{"text": each, "tone": "dim"} for each in more[0].split(" · ")],
                           height=m.at(31, 29)) + gap
        wide, chosen = (x1 - x0 - gap * (len(plan.slots) - 1)) / len(plan.slots), owner.device_slot(plan)
        tall = min(wide, m.at(128, 92))
        for index, (number, art, _selected, _own, active) in enumerate(plan.slots):
            x, ident = x0 + index * (wide + gap), f"slot:{number}"
            sheet.tile(x, y, x + wide, y + tall, owner.palette.pick if active and number == chosen else sheet.lift(),
                       tags=(ident,))
            if active and art:
                sheet.picture(art, x + wide / 2, y + tall / 2, tall * .84, tags=(ident,))
                sheet.click(ident, lambda number=number: owner.show_slot(number))
            else:
                sheet.sign("plus", x + wide / 2, y + tall / 2, tall * .3, owner.palette.muted, (ident,))
                sheet.tips[ident] = text("city_on", language), plan.note
                sheet.click(ident, owner.device_actions.city)
        y += tall + gap
        content = slot_content(owner.state, chosen, language)
        if content is not None:
            y = self.slot_rows(sheet, x0, x1, y, content) + gap
        actions = owner.device_actions
        chips = [{"text": label.replace("⧉ ", "").rstrip(" ↗"),
                  "sign": {"copy": "copy", "trade": "external", "device": "external"}.get(key, ""),
                  "command": lambda key=key: actions.chip(key)} for key, label, _color in plan.chips]
        chips.append({"text": text("city_on", language), "tone": "blue" if owner.state.device_city else "plain",
                      "command": actions.city, "tip": (text("city_on", language), plan.note)})
        return sheet.flow(x0, x1, y, chips, height=m.at(34, 31))

    def slot_rows(self, sheet, x0, x1, y, content):
        """What a Tablet of the suggestion should have (poe2_device_strip.slot_content)."""
        owner, m, px = self.owner, self.m, sheet.px
        name, high = " · ".join(filter(None, (content["name"], content["subtitle"]))), m.at(34, 31)
        # What it costs and whether a rare one goes in yet stand as chips, the reasons behind the i.
        notes, chips = [], []
        for note, kind in content["notes"]:
            if kind == "danger":
                chips.append({"text": text("rare_blocked", owner.language), "tone": "bad",
                              "tip": (text("rare_blocked", owner.language), note)})
            elif "≈" in note and sheet.chip_size({"text": note}) < (x1 - x0) / 2:
                chips.append({"text": note, "tone": "dim"})
            else:
                notes.append(note)
        wide = sum(sheet.chip_size(chip) + px(8) for chip in chips)
        beside = sheet.width_of(name, 12, "bold") + px(40) + wide <= x1 - x0
        size = sheet.fitting(name, 12, x1 - x0 - px(34) - (wide if beside else 0))
        at = sheet.line(x0 + px(2), y + high / 2, name, size, "bold")
        if notes:
            sheet.info(at + px(18), y + high / 2, sheet.ground, tip=(content["name"], "\n".join(notes)))
        if beside and chips:
            sheet.flow(x1 - wide + px(8), x1 + px(9), y + (high - m.at(30, 28)) / 2, chips, height=m.at(30, 28))
        y += high + px(4)
        if chips and not beside:
            y = sheet.flow(x0, x1, y, chips, height=m.at(30, 28)) + px(7)
        for _starred, side, line in content["rows"]:
            fill, line = sheet.lift(), plain_range(line, owner.language)
            right = x1 - px(10) - sheet.chip_size({"text": side}, 10)
            room = right - x0 - px(24)
            high = max(m.at(42, 38), sheet.step_of(11, "bold") * len(sheet.lines_of(line, 11, room)) + px(16))
            sheet.tile(x0, y, x1, y + high, fill, 11)
            with sheet.on(fill):
                sheet.block_words(x0 + px(12), y + high / 2, line, 11, room, fill=WANTED, most=9)
                sheet.chip(right, y + high / 2, side, tone="dim", size=10, height=26)
            y += high + px(6)
        return y - px(6)

    # 3 Loslegen -------------------------------------------------------------------------------------------------
    def draw_go(self, sheet, width):
        m, gap = self.m, self.m.at(8, 6)
        y = self.band(sheet, width, 3, text("go", self.owner.language)) + gap
        entry = self.owner.entry()
        draw = self.draw_any_map if entry is None else self.draw_play if entry.get("play") else self.draw_maps
        bottom = sheet.room - gap - m.at(8, 6)
        y = self.block(sheet, "map", gap, y, width - gap, 0, lambda x0, x1, top: draw(sheet, x0, x1, top, bottom))
        return self.finish_column(sheet, width, y + gap)

    def go_title(self, sheet, x0, x1, y, title, tip):
        m, px = self.m, sheet.px
        room = x1 - x0 - px(32)
        size = sheet.fitting(title, m.font(19, 17), room, least=11)
        lines = sheet.lines_of(title, size, room)
        high = max(m.at(38, 32), sheet.step_of(size, "bold") * len(lines))
        sheet.block_words(x0 + px(2), y + high / 2, title, size, room)
        sheet.info(x0 + max(sheet.width_of(line, size, "bold") for line in lines) + px(20), y + high / 2, sheet.ground,
                   tip=(title, tip))
        return y + high + px(4)

    def draw_maps(self, sheet, x0, x1, y, bottom):
        """The best maps of a strategy with their pits; a click opens one in the lexicon."""
        owner, m, px, language = self.owner, self.m, sheet.px, self.owner.language
        entry, tree = owner.entry(), owner.tree
        view = location_view(owner.book, entry, language, clickable=owner.resolve is not None)
        city, league = entry["pillars"]["location"].get("kind") == "city", entry.get("league", "")
        title = text("best_maps", language)
        if league in tree.trees and any(row["value"] for row in view["rows"]):
            title = text("city_pits" if city else "most_pits", language, mechanic=tree.tree_name(league, language))
        y = self.go_title(sheet, x0, x1, y, title, view["note"])
        labels, art, facts = [view["chips"][0].label], view["chips"][0].art, owner.tablets()["facts"]
        if facts and not facts.get("head") and facts["chips"]:
            labels = [chip.label for chip in facts["chips"]]
        y = sheet.flow(x0, x1, y, [{"text": label, "art": art} for label in labels], height=m.at(34, 31)) + m.at(8, 6)
        rows, gap = view["rows"], m.at(7, 5)
        foot = m.at(42, 38) if view["buttons"] and rows else 0
        room = bottom - y - (foot + gap if foot else 0)
        high = max(m.at(56, 49), min(m.at(84, 74), (room - gap * (len(rows) - 1)) / max(1, len(rows))))
        most = max((row["value"] or 0 for row in rows), default=0)
        # The names in letters as alike as the longest one allows.
        left, size = m.at(34, 28) + m.at(12, 9) + px(6), m.font(18, 17)
        while size > 11 and any(sheet.width_of(row["name"], size, "bold") > x1 - x0 - left -
                                (sheet.chip_size({"text": row["tag"].label}) if row["tag"] else 0) for row in rows):
            size -= 1
        for index, row in enumerate(rows):
            self.draw_map_row(sheet, x0, x1, y, high, index, row, most, size, view["clickable"])
            y += high + gap
        if not foot:
            return y - gap
        if bottom - foot - y < px(60):
            y = max(y, bottom - foot)
        return sheet.pill(x0, y, x1, text("map_tips", language), lambda: owner.map_tips(rows[0]["key"]), height=foot,
                          size=m.font(17, 16), sign="external")

    def turn_grid(self, stage):
        self.play_stage = stage
        self.draw()

    def draw_play(self, sheet, x0, x1, y, bottom):
        """A farm played in a place of its own (its "play": the temple): what to know first, the grid to lay and the
        steps with their words behind them; its maps open from the button."""
        owner, m, px, language = self.owner, self.m, sheet.px, self.owner.language
        entry = owner.entry()
        play, view = play_view(entry, language), location_view(owner.book, entry, language, clickable=True)
        gap, grids = m.at(7, 5), play["grids"]
        stage = self.play_stage % len(grids) if grids else 0
        grid = grids[stage][1] if grids else play["grid"]
        y = self.go_title(sheet, x0, x1, y, play["title"], "\n".join((grid["note"], play["source"])))
        chips = [{"text": label, "tip": (label, words), **({"color": MOODS["warn"]} if number == 0 else {})}
                 for number, (label, words) in enumerate(play["notes"])]
        if chips:
            y = sheet.flow(x0, x1, y, chips, height=m.at(32, 29)) + m.at(10, 7)
        if grids:
            y = sheet.flow(x0, x1, y, [
                {"text": label, "tone": "blue" if number == stage else "plain",
                 "command": lambda number=number: self.turn_grid(number)}
                for number, (label, _grid) in enumerate(grids)], height=m.at(32, 29)) + m.at(10, 7)
        rows = [(str(number), title, words) for number, (title, words, _rooms) in enumerate(play["steps"], 1)]
        if play["avoid"]:
            rows.append(("!", play["avoid"][0], "\n".join(play["avoid"][1])))
        foot = m.at(42, 38) if view["rows"] and owner.resolve is not None else 0
        # Every title on one line where its letters allow it, else on a higher row.
        least, tight, wide = m.at(34, 30), m.at(6, 4), x1 - x0 - m.at(24, 21) - px(24)
        sizes = [sheet.fitting(title, m.font(15, 14), wide, least=11) for _sign, title, _words in rows]
        highs = [max(least, len(sheet.lines_of(title, size, wide)) * sheet.step_of(size, "bold") + px(8))
                 for size, (_sign, title, _words) in zip(sizes, rows)]
        room = bottom - y - (foot + gap if foot else 0) - sum(highs) - len(rows) * tight - m.at(10, 7)
        side = min(x1 - x0, max(min(x1 - x0, m.at(250, 210)), room / grid_rows(grid)))
        left = (x0 + x1 - side) / 2

        def tile(box, key, cell):
            sheet.cover(key, *box)
            sheet.tips[key] = cell["title"], "\n".join(cell["lines"])

        y = draw_grid(sheet, left, y, side, grid, sheet.ground, sign=sheet.sign, tile=tile) + m.at(10, 7)
        free = bottom - y - (foot + gap if foot else 0) - tight * (len(rows) - 1) - sum(highs)
        more = max(0, min(m.at(12, 10), free / len(rows)))
        for number, ((sign, title, words), size, high) in enumerate(zip(rows, sizes, highs)):
            high += more
            ident, fill, never = f"play:{number}", sheet.lift(), sign == "!"
            sheet.tile(x0, y, x1, y + high, fill, tags=(ident,))
            with sheet.on(fill):
                disc = m.at(24, 21)
                sheet.paint.disc(x0 + px(7) + disc / 2, y + high / 2, disc,
                                 mix_color(fill, MOODS["bad"], .35) if never else sheet.lift(.12), over=fill,
                                 tags=(ident,))
                sheet.line(x0 + px(7) + disc / 2, y + high / 2, sign, 11, "bold", align="center", tags=(ident,))
                sheet.block_words(x0 + px(16) + disc, y + high / 2, title, size, wide, least=9,
                                  high=high - px(2), tags=(ident,))
            sheet.tips[ident] = title, words
            y += high + tight
        y += gap - tight
        if not foot:
            return y - gap
        return sheet.pill(x0, max(y, bottom - foot) if bottom - foot - y < px(60) else y, x1,
                          text("map_tips", language), lambda: owner.map_tips(view["rows"][0]["key"]), height=foot,
                          size=m.font(17, 16), sign="external",
                          tip=(text("map_tips", language), pillar_tile(entry, "location", "", language).plain()))

    def draw_map_row(self, sheet, x0, x1, y, high, index, row, most, size, clickable):
        owner, m, px = self.owner, self.m, sheet.px
        ident, fill, counted = f"map:{row['key']}", sheet.lift(), bool(row["value"])
        sheet.tile(x0, y, x1, y + high, fill, tags=(ident,))
        with sheet.on(fill):
            left, right = x0 + m.at(34, 28), x1 - m.at(12, 9)
            upper, lower, end = y + high * (.33 if counted else .5), y + high * .73, x1 - m.at(12, 9)
            sheet.line(x0 + m.at(18, 15), upper, str(index + 1), 11, fill=owner.palette.muted, align="center",
                       tags=(ident,))
            if tag := row["tag"]:
                chip = {"color": MOODS[row["mood"]]} if row["mood"] else {}
                end -= sheet.chip_size({"text": tag.label})
                sheet.chip(end, upper, tag.label, height=100 * m.at(28, 25) / px(100), **chip)
            tall = sheet.block_words(left, upper, row["name"], size, end - left - px(6), least=9, tags=(ident,),
                                     most=1 if counted else 2)
            if counted:
                label = row["value_label"]
                sheet.line(right, lower, label, 11, "bold", align="right", tags=(ident,))
                stop, bar = right - max(sheet.width_of(label, 11, "bold"), px(52)) - m.at(26, 14), m.at(10, 9)
                if stop - left > px(24):  # below the name, also where a small window gives it two lines
                    sheet.bar(left, stop, max(lower - bar / 2, min(upper + tall / 2 + px(1), y + high - bar - px(5))),
                              bar, row["value"] / most, owner.palette.shell)
        if clickable:
            sheet.click(ident, lambda: owner.map_tips(row["key"]))

    def links(self):
        """Where the goal goes on in the Runbook: lexicon, maps, Atlas nodes, other goals (label, art, colour,
        command)."""
        owner = self.owner
        return link_chips(owner.link_state(), owner.language, owner.resolve, on_goal=owner.choose_goal,
                          on_synergy=owner.show_synergy)

    def draw_any_map(self, sheet, x0, x1, y, _bottom):
        """Without a strategy any map will do; below it where the goal goes on in the Runbook."""
        owner, m, px, language = self.owner, self.m, sheet.px, self.owner.language
        y = self.go_title(sheet, x0, x1, y, text("any_map", language), text("map_note", language))
        links = self.links()
        if not links:
            return y
        y = sheet.words(x0 + px(2), y + px(8), text("fits_too", language), m.font(17, 16), "bold") + px(6)
        high, art, fill = m.at(54, 46), m.at(34, 30), sheet.lift()
        for index, (label, ref, _color, command) in enumerate(links):
            ident = f"link:{index}"
            # Only what leads somewhere lies on a tile, as the buttons do; the others are plain lines.
            if command:
                sheet.tile(x0, y, x1, y + high, fill, tags=(ident,))
            with sheet.on(fill if command else sheet.ground):
                sheet.picture(ref, x0 + px(10) + art / 2, y + high / 2, art, circle=True, tags=(ident,))
                room = x1 - x0 - art - px(28) - (px(22) if command else 0)
                sheet.block_words(x0 + px(20) + art, y + high / 2, label, m.font(16, 15), room, tags=(ident,), least=9)
                if command:
                    sheet.sign("right", x1 - px(16), y + high / 2, px(15), owner.palette.muted, (ident,))
            if command:
                sheet.click(ident, command)
            y += high + px(7)
        return y - px(7)

    # The cards that open --------------------------------------------------------------------------------------
    def overview(self, slot):
        self.whole(slot)
        self.refresh()

    def look_at(self, ident):
        """A node ringed in the middle of its tree, zoomed in a little."""
        slot = "atlas" if self.owner.tree.tree_of(ident) == MAIN_TREE else "league"
        view, node = self.view(slot), self.owner.tree.nodes[ident]
        view.zoom, view.center, view.focus = max(1.7, view.zoom), (node["x"], node["y"]), ident
        self.refresh()

    def _beside(self, sheet, event):
        """A click beside an open card closes it."""
        if self.popover is not None and sheet.tag_at(event.x, event.y) is None:
            self.close_card()

    def close_card(self):
        """Closes the open card; True when there was one."""
        popover, self.popover = self.popover, None
        if popover is None:
            return False
        popover.destroy()
        if isinstance(popover, ChoiceCard) and (view := self.views.get(popover.slot)) is not None:
            view.focus = None
            self.draw_trees()
        return True

    def open_card(self, popover):
        self.close_card()
        self.popover = popover
        popover.redraw()

    def open_tools(self, slot):
        """What a tree offers besides its nodes; the same button closes it."""
        if isinstance(self.popover, TreeTools) and self.popover.slot == slot:
            self.close_card()
            return
        self.close_card()
        self.owner.use_tree(self.tree_key(slot))
        self.open_card(TreeTools(self, slot))

    def open_choice(self, slot, ident):
        """The options of a choice node in a card at the node."""
        if not self.owner.may_change():
            return
        self.close_card()
        self.owner.use_tree(self.tree_key(slot))
        self.view(slot).focus = ident
        self.draw_trees()
        self.open_card(ChoiceCard(self, slot, ident))
