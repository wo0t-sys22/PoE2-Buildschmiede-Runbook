"""What stands around the tree on the HUD's Atlas planner tab, drawn with the Farm's pieces (poe2_farm_steps), so both
tabs look alike (Fabi, 23.12.2026: the tab shows the trees, the strategy is chosen on the Farm).

Above the tree the farm's name, which leads to the Farm, with "Eigene Planung" as a switch beside it, and the bar of the
sub-trees (TreeHead); on the tree's card its name with what is set (TreeTitle) and the ways on (TreeFoot). No Tk state
of its own: poe2_atlas_tree_ui.AtlasTreePage hands in what they show.
"""

from __future__ import annotations

from poe2_atlas_looks import TEXT_LIGHT, linespace, measure
from poe2_farm_steps import BODY, SMALL, TITLE, StepCanvas


class TreeHead(StepCanvas):
    """The chosen farm and the switch to the own tree on one card, the sub-trees on a bar below.

    content: name (the farm's, or the words that ask for one), farm (whether it is one), arts, own (the own tree shows),
    switch (its words, "" without anything to switch to), trees (the cells of StepCanvas.bar), shown."""

    def __init__(self, parent, **values):
        super().__init__(parent, height=100, **values)
        self.content, self.ample = None, False

    def show(self, content):
        self.content = content
        self.draw()

    def render(self, width):
        self.tips, self.surfaces = [], []
        if self.content is None:
            return 1
        self.read_zoom()
        px = self.px
        y = self._farm(width) + px(8 if self.ample else 6)
        y = self.bar(width, y, [self.content["trees"]], self.content["shown"], "subtree", icon=38 if self.ample else 32)
        self.tag_lower("field")
        self.tag_lower("ground")
        return y

    def _farm(self, width):
        px, content = self.px, self.content
        x0, x1, icon, font = px(10), width - px(9), px(34), self.face(BODY, "bold")
        right = x1
        if content["switch"]:
            tall, wide = self.rem(29), measure(self, font, content["switch"]) + 2 * px(13)
            right -= wide + px(10)
        arts = content["arts"][:2]
        words = x0 + (icon + (len(arts) - 1) * icon * .62 + px(9) if arts else px(2))
        arrow = self.rem(15) + px(5)
        lines = self.wrap(font, content["name"], right - words - arrow)
        height = max(icon, len(lines) * linespace(self, font), self.rem(29)) + 2 * px(7)
        middle = height / 2
        # The whole left side leads to the Farm, also between its words.
        self.paint.box(px(3), px(3), right, height - px(3), px(11), self.card, over=self.card, tags=("farm", "field"))
        for number, art in enumerate(arts):
            self.picture(art, x0 + icon / 2 + number * icon * .62, middle, icon, tags=("farm",))
        self.write(words, middle - len(lines) * linespace(self, font) / 2, lines, font,
                   self.side if content["own"] else TEXT_LIGHT, tags=("farm",))
        end = words + max(measure(self, font, line) for line in lines)
        self.sign("farm_right", end + px(5) + self.rem(15) / 2, middle, self.rem(15), self.side, ("farm",))
        self.act("farm", "farm")
        if content["switch"]:
            own = content["own"]
            self.paint.box(x1 - wide, middle - tall / 2, x1, middle + tall / 2, tall // 2,
                           self.chosen if own else self.lift(self.card, .07), over=self.card, tags=("own",))
            self.create_text(round(x1 - wide / 2), round(middle), text=content["switch"], fill=TEXT_LIGHT, font=font,
                             tags=("own",))
            self.act("own", "own")
        self.surface(0, 0, width, height, tags=("ground",))
        return height


class TreeTitle(StepCanvas):
    """The upper end of the tree's card: which tree it is, how much is set, its goal, an open choice, the source.

    keep: the width its first line keeps free beside the i for a button of the page ("Ganzer Baum"), which stands with
    its right end at spot(). It stays free while no button shows: else the line would break anew, and the tree move,
    under the hand that drags it."""

    def __init__(self, parent, **values):
        super().__init__(parent, height=40, **values)
        self.content = None

    def show(self, content):
        self.content = content
        self.draw()

    def spot(self):
        """Where the button stands: its right end from the right edge, its middle from the top."""
        self.read_zoom()
        return -(self.px(10) + self.rem(20) + self.px(6)), self.px(9) + round(self.rem(24) / 2)

    def render(self, width):
        self.tips, self.surfaces = [], []
        if self.content is None:
            return 1
        self.read_zoom()
        px, content, font = self.px, self.content, self.face(TITLE, "bold")
        x0, x1, top, mark = px(12), width - px(10), px(9), self.rem(20)
        room = x1 - mark - px(6)
        labels = content["labels"]
        aside = sum(self.label_width(label) for label, _key, _tile in labels) + px(5) * max(0, len(labels) - 1)
        middle = top + self.rem(24) / 2
        if content.get("keep"):
            room -= content["keep"] + px(6)
        self.info(x1 - mark, middle, self.card, content["source"], "tree-source", tags=("source",))
        self.act("source", "source")
        if x0 + measure(self, font, content["title"]) + px(8) + aside <= room:
            self.create_text(x0, middle, text=content["title"], anchor="w", fill=TEXT_LIGHT, font=font)
            bottom = self.tiled(x0, room, middle - self.rem(22) / 2, labels, right=True)
        else:
            lines = self.wrap(font, content["title"], room - x0)
            bottom = self.write(x0, middle - linespace(self, font) / 2, lines, font, TEXT_LIGHT) + px(5)
            bottom = self.tiled(x0, x1, bottom, labels)
        bottom += px(6)
        # The card goes on below: only its upper corners are round.
        self.paint.box(0, 0, width, bottom + px(40), px(14), self.card, tags=("ground",))
        self.tag_lower("ground")
        return bottom


class TreeGoals(StepCanvas):
    """What the shown tree is planned for (Fabi, 23.12.2026: the goals stood only in the large planner): a round field
    for each goal with its picture, the chosen one blue with its name; the pencil is the own tree.

    content: goals [(key, label, art, tile)], chosen."""

    def __init__(self, parent, **values):
        super().__init__(parent, height=44, **values)
        self.content = None

    def show(self, content):
        self.content = content
        self.draw()

    def render(self, width):
        self.tips, self.surfaces = [], []
        if self.content is None:
            return 1
        self.read_zoom()
        px, goals, chosen, font = self.px, self.content["goals"], self.content["chosen"], self.face(SMALL, "bold")
        x0, x1, tall, art = px(10), width - px(10), max(px(34), self.rem(30)), px(26)
        named = {key: tall + measure(self, font, label) + px(7) for key, label, _art, _tile in goals}
        # Every name where the row has room for all of them, else only the chosen one's.
        everywhere = sum(named.values()) + px(5) * (len(goals) - 1) <= x1 - x0
        x, y = x0, 0
        for key, label, ref, tile in goals:
            on, tag = key == chosen, f"goal:{key or 'own'}"
            wide = named[key] if on or everywhere else tall
            if x > x0 and x + wide > x1:
                x, y = x0, y + tall + px(5)
            fill = self.chosen if on else self.lift(self.card, .06)
            self.paint.box(x, y, x + wide, y + tall, tall // 2, fill, over=self.card, tags=(tag,))
            if ref:
                self.picture(ref, x + tall / 2, y + tall / 2, art, tags=(tag,))
            else:
                self.sign("pencil", x + tall / 2, y + tall / 2, art * .6, TEXT_LIGHT if on else self.side, (tag,))
            if on or everywhere:
                self.create_text(round(x + tall), round(y + tall / 2), text=label, anchor="w", font=font, tags=(tag,),
                                 fill=TEXT_LIGHT if on else self.side)
            self.tile((x, y, x + wide, y + tall), tag, tile)
            self.act(tag, "goal", key)
            x += wide + px(5)
        bottom = y + tall + px(4)
        self.create_rectangle(0, 0, width, bottom, fill=self.card, width=0, tags=("ground",))
        self.tag_lower("ground")
        return bottom


class TreeFoot(StepCanvas):
    """The lower end of the tree's card with its buttons (StepCanvas.button)."""

    def __init__(self, parent, **values):
        super().__init__(parent, height=50, **values)
        self.specs = ()

    def show(self, specs):
        self.specs = tuple(specs)
        self.draw()

    def render(self, width):
        self.tips, self.surfaces = [], []
        self.read_zoom()
        px = self.px
        bottom = self.buttons(px(10), width - px(10), px(6), self.specs, self.card) + px(10) if self.specs else px(10)
        self.paint.box(0, -px(40), width, bottom, px(14), self.card, tags=("ground",))
        self.tag_lower("ground")
        return bottom
