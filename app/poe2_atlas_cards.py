"""The cards the Atlas planner's page opens over a tree: what the tree offers besides its nodes, and the options of a
choice node. A cross, a click beside them or Escape closes them."""

from __future__ import annotations

from types import SimpleNamespace

from poe2_atlas_looks import STATUS_COLORS, TREE_ART, PointsRow, SlimScroll
from poe2_atlas_pieces import PageSheet, text, tree_title
from poe2_atlas_tree import MAIN_TREE, TREE_ORDER, line_changes
from poe2_atlas_tree_ui import goal_items, text as page_text
from poe2_atlas_tree_view import points_label
from poe2_build_import_interface_controls import RoundCard
from poe2_language import display_label
from poe2_overlay_theme_art import mix_color

STAR = "#d9c27a"  # an option the goal wants


class Popover:
    """A card over the page: draw(sheet, width) returns the height of its content."""

    width = 400

    def __init__(self, page, slot):
        self.page, self.owner, self.slot, self.key = page, page.owner, slot, page.tree_key(slot)
        colors, px = self.owner.palette, page.px
        fill = mix_color(colors.card, colors.text, .09)
        self.card = RoundCard(page.frame, self.owner.looks, fill=fill, edge=fill, ground=self.ground(), padx=14,
                              pady=12, radius=px(14))
        # A card higher than a small window scrolls; its bar stands in the card's right edge.
        self.card.body.pack_configure(padx=(px(14), px(14) - px(10)))
        self.scroll = SlimScroll(self.card.body, fill, px, thumb=mix_color(fill, colors.text, .25))
        self.scroll.frame.pack(fill="both", expand=True)
        self.sheet = PageSheet(self.scroll.body, self.owner, self.render, ground=fill, back=fill)
        self.sheet.pack(fill="x")
        self.scroll.bind_wheel(self.scroll.canvas)

    def ground(self):
        """What the card lies on, for its round corners."""
        return self.page.spots[self.slot][4] if self.slot in self.page.spots else self.owner.palette.card

    def keeps(self):
        """False once what the card is about no longer shows."""
        return not self.page.goals_open and self.page.tree_key(self.slot) == self.key

    def on_frame(self, widget, x, y):
        """A point of a widget in the page's window."""
        frame = self.page.frame
        return widget.winfo_rootx() - frame.winfo_rootx() + x, widget.winfo_rooty() - frame.winfo_rooty() + y

    def place(self, width):
        """Where the card's left upper corner goes: beside its tree, which it never covers, at the height of the
        tree's title."""
        px = self.page.px
        x, y, wide, _height, _ground = self.page.spots.get(self.slot, (0, 0, 0, 0, ""))
        left, top = self.on_frame(self.page.sheets["learn"], x, y - self.page.m.at(44, 38))
        right = left + wide + px(14)
        return right if right + width <= self.page.frame.winfo_width() or left < width else left - width - px(14), top

    def render(self, sheet, width):
        size = sheet.px(26)
        sheet.round_button(width - size / 2, size / 2, size, "close", self.page.close_card, None)
        return self.draw(sheet, width)

    def title(self, sheet, width, name, art, note=""):
        """Picture, name and a quiet line; returns the bottom."""
        px, size = sheet.px, sheet.px(38)
        if art:
            sheet.picture(art, size / 2, size / 2, size, circle=art.startswith("atlas/tree/"))
        left = size + px(12) if art else 0
        room = width - left - px(34)
        high = sheet.step_of(14, "bold") * len(sheet.lines_of(name, 14, room)) + (sheet.step_of(11) if note else 0)
        y = sheet.words(left, max(0, (size - high) / 2), name, 14, "bold", width=room)
        if note:
            y = sheet.words(left, y, note, 11, fill=self.owner.palette.muted, width=room)
        return max(size, y) + px(10)

    def redraw(self):
        px, frame = self.page.px, self.page.frame
        inner = min(px(self.width), frame.winfo_width() - px(60))
        self.sheet.show(inner)
        self.scroll.bind_wheel(self.sheet)
        width = inner + 2 * px(14)
        height = min(int(self.sheet["height"]) + 2 * px(12), frame.winfo_height() - 2 * px(8))
        x, y = self.place(width)
        x = max(px(8), min(x, frame.winfo_width() - width - px(12)))
        y = max(px(8), min(y, frame.winfo_height() - height - px(8)))
        self.card.place(x=round(x), y=round(y), width=width, height=height)
        self.card.tk.call("raise", self.card._w)

    def destroy(self):
        self.owner.hint.hide()
        self.card.destroy()
        self.sheet.paint.keep.clear()  # its pictures go with it, not when Python next collects


MOST_CHANGES = 6  # lines a change of the points shows


class TreeTools(Popover):
    """What one can do with a tree besides clicking its nodes: its points, what is set, the suggestion, its goals,
    zoom, another league."""

    width = 430

    def __init__(self, page, slot):
        super().__init__(page, slot)
        owner, sheet, control = self.owner, self.sheet, self.sheet.lift(.1)
        self.points = PointsRow(sheet, ground=sheet.ground, control=control, line=control, text=owner.palette.text,
                                muted=owner.palette.muted, px=page.px, font=owner.font, label="",
                                all_label=page_text("every", owner.language),
                                on_step=lambda step: owner.set_budget(self.key, owner.state.budgets[self.key] + step),
                                on_all=lambda: owner.set_budget(self.key, owner.tree.size(self.key)),
                                on_none=lambda: owner.set_budget(self.key, 0))
        self.base = None  # (goal, points, its plan) the card opened with: what a change of the points is told from

    def changes(self, sheet, width, y, goal):
        """What the points changed since the card opened, in numbers (Fabi, 23.12.2026: one sees what one just
        changed): the nodes that go and come, then the bonuses with their old and new values."""
        owner, px, key, language = self.owner, sheet.px, self.key, self.owner.language
        points, plan = owner.state.budgets[key], owner.state.allocation_of(key)
        if self.base is None or self.base[0] != goal:
            self.base = goal, points, plan.copy()
        _, before, base = self.base
        if points == before:
            return y
        out, added = (len([ident for ident in one.nodes - other.nodes if owner.tree.tree_of(ident) == key])
                      for one, other in ((base, plan), (plan, base)))
        y = sheet.words(0, y, text("changes", language), 11, "bold", owner.palette.muted)
        y = sheet.words(0, y + px(2), f"{before} → {points_label(points, language)}  ·  "
                        + text("change_nodes", language, taken=out, added=added), 11, width=width) + px(4)
        found = line_changes(base, plan, language, key)
        for kind, line in found[:MOST_CHANGES]:
            loss = kind in ("gone", "less")
            sheet.words(0, y, {"gone": "−", "less": "↓", "new": "+", "more": "↑"}[kind], 11, "bold",
                        STATUS_COLORS["open" if loss else "ok"])
            y = sheet.words(px(18), y, line, 11, width=width - px(18)) + px(3)
        if len(found) > MOST_CHANGES:
            y = sheet.words(px(18), y, text("change_more", language, count=len(found) - MOST_CHANGES), 11,
                            fill=owner.palette.muted)
        return y + px(12)

    def draw(self, sheet, width):
        owner, px, language, state, key = self.owner, sheet.px, self.owner.language, self.owner.state, self.key
        view, high = self.page.view(self.slot), px(32)

        def part(words, y, chips, tip=None):
            """A heading and its chips; nothing without chips."""
            chips = list(filter(None, chips))
            if not chips:
                return y
            bottom = sheet.words(0, y, words, 11, "bold", owner.palette.muted)
            if tip:
                sheet.info(sheet.width_of(words, 11, "bold") + px(18), (y + bottom) / 2, sheet.ground, tip=(words, tip))
            return sheet.flow(0, width, bottom + px(6), chips, height=high) + px(13)
        y = self.title(sheet, width, tree_title(owner, key), TREE_ART[key])
        pending, goal = owner.pending(), state.goals.get(key, "")
        self.points.place_forget()
        if goal and not pending:
            bottom = sheet.words(0, y, text("points", language), 11, "bold", owner.palette.muted)
            sheet.info(sheet.width_of(text("points", language), 11, "bold") + px(18), (y + bottom) / 2, sheet.ground,
                       tip=(text("points", language), text("points_tip", language)))
            self.points.show(state.budgets[key], owner.tree.size(key))
            needed = self.points.needed()
            self.points.configure(width=needed)
            self.points.place(x=0, y=round(bottom + px(4)), width=needed)
            y = bottom + px(4) + int(self.points["height"]) + px(12)
            y = self.changes(sheet, width, y, goal)
        if pending:
            y = sheet.flow(0, width, y, [{"text": text("apply", language), "tone": "main",
                                          "command": owner.apply_shown,
                                          "tip": (text("apply", language), text("need_apply", language))}],
                           height=high) + px(13)
        y = part(text("zoom", language), y, [
            {"text": "−", "command": lambda: view.scale_by(1 / 1.5)},
            {"text": "+", "command": lambda: view.scale_by(1.5)},
            {"text": text("overview", language), "command": lambda: self.page.overview(self.slot)}],
            text("zoom_hint", language))
        links = [] if key == MAIN_TREE else [
            {"text": label, "art": art, "command": command, **({} if command else {"tone": "dim"})}
            for label, art, _color, command in self.page.links()]
        if pending:
            return part(text("fits_too", language), y, links) - px(10)
        placed, following = state.placed_nodes(key), state.next_nodes(key) if state.is_planned(key) else ()
        if following:
            # The next point by name; a click shows it in the tree.
            y = part(text("up_next", language), y, [
                {"text": owner.tree.name(following[0], language), "art": self.icon(following[0]),
                 "command": lambda: self.page.look_at(following[0])}])
        y = part(text("plan", language), y, [
            following and {"text": text("set_on", language), "command": lambda: owner.place_next(key)},
            following and {"text": text("tree_done", language), "command": lambda: owner.place_all(key)},
            placed and {"text": text("one_back", language), "command": lambda: owner.take_back(key)},
            placed and {"text": text("none_back", language), "command": lambda: owner.start_over(key)}],
            text("plan_tip", language))
        chips = []
        if goal:
            chips = [{"text": text("applied", language), "tone": "good", "sign": "check"} if state.is_own(key) else
                     {"text": page_text("adopt", language), "command": lambda: owner.adopt(key)},
                     {"text": page_text("reset", language), "command": lambda: owner.reset_suggestion(key)}]
        elif state.allocation_of(key).spent(key):
            chips = [{"text": page_text("clear", language), "command": lambda: owner.clear(key)}]
        if (found := owner.suggestion(key)) is not None:
            chips.append({"text": text("generic", language, goal=display_label(found.labels, language)),
                          "art": found.icon, "command": lambda: owner.plan_goal(key, found.key),
                          "tip": (display_label(found.labels, language), text("generic_tip", language))})
        if (picks := owner.picks_link(key)) is not None:
            label, color, node = picks
            chips.append({"text": label, "command": lambda: self.page.open_choice(self.slot, node),
                          **({"color": color} if color else {"tone": "good"})})
        chips += [{"text": label, "color": color} if color else {"text": label, "tone": "dim"}
                  for label, color in owner.verdict(key)]
        y = part(text("suggested", language) if goal else tree_title(owner, key), y, chips)
        y = part(text("goal_of", language), y, [
            {"text": label if each else text("free_plan", language), "art": art,
             "tone": "blue" if each == goal and (each or owner.entry() is None) else "plain",
             "command": lambda each=each: owner.plan_goal(key, each)}
            for each, label, art, _color in goal_items(SimpleNamespace(subtree=key, goal=goal), language)])
        if key != MAIN_TREE:
            y = part(text("other_league", language), y, [
                {"text": owner.tree.tree_name(each, language), "art": TREE_ART[each],
                 "tone": "blue" if each == key else "plain", "command": lambda each=each: owner.show_league(each)}
                for each in TREE_ORDER[1:]])
        return part(text("fits_too", language), y, links) - px(10)

    def icon(self, ident):
        node = self.owner.tree.nodes[ident]
        return f"atlas/tree/{node['icon']}" if "icon" in node else ""


class ChoiceCard(Popover):
    """The options of a choice node: the picked one blue, a star at what the goal wants."""

    width = 380

    def __init__(self, page, slot, ident):
        super().__init__(page, slot)
        self.ident = ident

    def keeps(self):
        return super().keeps() and self.ident in self.owner.state.allocation_of(self.key).nodes

    def place(self, width):
        """Beside its node: to the left where there is room, else to the right."""
        view, node, px = self.page.view(self.slot), self.owner.tree.nodes[self.ident], self.page.px
        x, y = self.on_frame(view.canvas, node["x"] * view.scale + view.offset[0],
                             node["y"] * view.scale + view.offset[1])
        return (x - px(34) - width if x - px(34) - width > px(8) else x + px(34)), y - px(60)

    def draw(self, sheet, width):
        owner, px, language, tree = self.owner, sheet.px, self.owner.language, self.owner.tree
        node, goal = tree.nodes[self.ident], owner.advice_goal(self.key)
        picked = owner.state.allocation_of(self.key).choices.get(self.ident)
        wanted = next((key.accept for key in goal.keys if key.node == self.ident), ()) if goal is not None else ()
        y = self.title(sheet, width, tree.name(self.ident, language),
                       f"atlas/tree/{node['icon']}" if "icon" in node else "", tree_title(owner, self.key))
        for entry in node.get("choices", ()):
            option = entry["id"]
            ident, star = f"option:{option}", option in wanted
            fill = owner.palette.pick if option == picked else sheet.lift()
            words, room = tree.option_text(self.ident, option, language), width - px(24) - (px(24) if star else 0)
            high = max(px(38), sheet.step_of(11, "bold") * len(sheet.lines_of(words, 11, room)) + px(16))
            sheet.tile(0, y, width, y + high, fill, 10, tags=(ident,))
            with sheet.on(fill):
                sheet.block_words(px(12), y + high / 2, words, 11, room, most=9, tags=(ident,))
                if star:
                    sheet.sign("star", width - px(18), y + high / 2, px(16), STAR, (ident,))
                    sheet.tips[ident] = display_label(goal.labels, language), text("wanted_option", language)
            sheet.click(ident, lambda option=option: owner.choose_option(self.key, self.ident, option))
            y += high + px(6)
        return sheet.flow(0, width, y + px(4), [{"text": text("drop_node", language),
                                                 "command": lambda: owner.drop_node(self.key, self.ident)}],
                          height=px(32))
