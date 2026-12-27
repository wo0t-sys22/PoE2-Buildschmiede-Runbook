"""The card of the HUD's Farm tab (Fabi's choice of 22.12.2026, layout A "Wegleiste" of Doku/Entwurf-HUD-Farm-Atlas):
the chosen farming strategy as a way of six steps.

On top the farm (what it finds as pictures, its whole name, a small chip, the i and "Strategie ändern"), below it the
bar Atlas, League, Master › Waystone, Tablets › Map with a tick on every step that is done, and below the bar only
the step one is at (poe2_farm_steps): the first open one when the page opens, any other on a click. In a map the card
is one line. "Strategie ändern" shows every farm by name in place of the steps. poe2_farm_page puts the card into the
reader.

Grey is the ground, the website's blue only what is chosen, sand only the one main button; no frames or rings, chips
and tiles instead of free text, game art wherever there is some. farm_view() reads a strategy without Tk.

The card reads the same data as the Atlas planner and through the same functions: the nodes and picks of its trees
(AtlasTreeState), the price of a tablet and of all tablets at the planner's price level (tablet_prices,
AtlasTreeState.price_levels; the day's data, poe2_tablet_market.tablets_today; in Chaos Orbs from one on,
poe2_tablets.price_label), Trade and stash search of a tablet (tablet_trade, tablet_search) and the Waystone's
(waystone_trade, waystone_search).
"""

from __future__ import annotations

from poe2_atlas_looks import (DISC, MECHANIC_COLORS, TEXT_LIGHT, TREE_ART, draw_money, linespace, measure,
                              measure_money)
from poe2_atlas_strategy_ui import (TABLET_GENERIC, UNIQUE_TABLETS, StrategyBook, day_label, level_rows, master_art,
                                    mechanic_art, price_chip_labels, target_art as strategy_target_art,
                                    text as planner_text)
from poe2_atlas_tree import MAIN_TREE
from poe2_farm_steps import (AMPLE, BODY, CHOICE_MARK, DONE, DONE_TEXT, GROUPS, LACK, LACK_TEXT, LEAD, LEVEL_INK, MAP_BAR,
                             NAME, SMALL, STEPS, STOP, TALL, TITLE, WISH, WISH_FILL, WISH_TEXT, Label,
                             StepCanvas, Tile, farm_chips,
                             farm_tile, map_part, master_part, sentence, tablets_part, text as step_text, tree_bounds,
                             tree_part, waystone_part)
from poe2_farming_strategies import (ANY_TABLET, BUDGET_LEVELS, UNIQUE_PREFIX, budget_trade, chosen_level,
                                     craft_offer, game_language, level_value, slot_level, slot_name, tablet_mods,
                                     tablet_prices, tablet_search, tablet_trade, text as data_text, waystone_search)
from poe2_language import display_label
from poe2_overlay_theme_art import mix_color
from poe2_tablet_market import checked_day, tablets_today
from poe2_tablets import fragment, mod_lines, price_label, tablet_art
from poe2_temple_play import PATHS, draw_grid, grid_rows, text as play_text

ROOM = 506  # what the HUD's 432 × 750 leaves the card at 100 %, where nobody says it (FarmCard.room)
# In a HUD that may get taller (AMPLE) the card uses the room for bigger trees, tablets, pictures and letters (LETTERS)
# and wider rows, up to TALL. ROOMY is that stage.
LETTERS, ROOMY = 1.08, -1
LARGE = 1.1  # from this zoom on the player has a taller HUD
TIGHT = 3  # how far a step may draw itself together before the reader has to scroll (FarmCard.render)
ATLAS_ART = TREE_ART[MAIN_TREE]
WAYSTONE_ART = "topics/waystones.webp"

TEXT = {
    "running": ("Läuft · in der Map", "Läuft · in der Map", "Running · in the map"),
    "change": ("Strategie ändern", "Strategie ändern", "Change strategy"),
    "choose_farm": ("Strategie wählen", "Strategie wählen", "Choose a strategy"),
    "planner": ("Atlas-Planer", "Atlas-Planer", "Atlas planner"),
    "close": ("Schließen", "Schließen", "Close"),
    # The price of the tablets with the market's day and what is not in it (the planner's words).
    "lasts": ("{count} Tafeln reichen {uses} Maps: ≈ {value} je Map",
              "{count} Tablets reichen {uses} Maps: ≈ {value} je Map",
              "{count} tablets last {uses} maps: ≈ {value} per map"),
    "map_aside": ("Preise ohne Wegstein", "Preise ohne Waystone", "prices without the Waystone"),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def client_language(language):
    return "de" if language == "de" else "en"


def group_level(group, level):
    """The budget a group's tablet takes: the chosen one where it has it, else the nearest below."""
    return slot_level(group["budgets"], level)


def group_value(group, level):
    """The value of one tablet of the group in the budget, counted as in the planner
    (poe2_farming_strategies.level_value)."""
    return level_value(group["budgets"], level, group["market"])


def price_chips(group, language, level="low", data=None):
    """The price of a group's tablet as the planner's Tablets board writes it (price_chip_labels): one tablet in the
    chosen budget (poe2_farming_strategies.level_value), all of the group and what that makes per map; on Low, where
    crafting may come cheaper, what a plain tablet costs. Each chip is (label, mechanic, art, muted)."""
    chips = [(label, None, None, muted) for label, muted in
             price_chip_labels(group_value(group, level), group["count"], group["uses"], language, data)]
    if group.get("craft") is not None and group["budgets"] and group_level(group, level) == "low":
        craft = price_label(group["craft"], data, language)
        chips.append((planner_text("craft_base", language, value=craft), None, None, True))
    return tuple(chips)


def _stash_word(client):
    return '"tafel"' if client == "de" else '"tablet"'


def tablet_groups(part, language, data=None):
    """The farm's Tablets per slot of the strategy: name, art, how many, the modifiers wanted (required and bonus,
    each (mod, line, label)), the market value of one tablet in each budget, the stash search and GGG's
    trade query. Trade and the stash search are the planner's (tablet_trade, tablet_search); a unique tablet has its
    own picture (not its base's), its lines and is searched by its name, any tablet by its modifiers alone."""
    data = data or tablets_today()
    client = client_language(language)
    labels = {mod: data_text(value, language) for mod, value in part.get("labels", {}).items()}
    groups = []
    found = tablet_prices(part, "low", data)
    prices, uses = found["slots"], found["uses"]
    for index, (slot, (base, count, mods, extra), price) in enumerate(
            zip(part.get("slots", ()), tablet_mods(part), prices)):
        value = price["market"]
        art_base = slot.get("tablet") or base
        known = art_base in data["bases"]
        unique = base.startswith(UNIQUE_PREFIX)
        required = [mod for mod in mods if mod in data["mods"]]
        bonus = [mod for mod in extra if mod in data["mods"] and mod not in required]

        def rows(found):
            return [(mod, " · ".join(mod_lines(mod, language, data)), labels.get(mod, "")) for mod in found]

        search = tablet_search(part, index, language, data)
        payload = tablet_trade(part, index, data)
        if unique:
            search = f'"{slot_name(slot, client, data).lower()}"'
        elif search is None:
            parts = [part_ for mod in required if (part_ := fragment(mod, client, data))]
            search = f'{_stash_word(client)} "{"|".join(parts)}"' if parts else _stash_word(client)
            # As poe2_tablets.trade_payload, the alternative stat ids included.
            payload = budget_trade(part, index, 0, data)
        own = price["budgets"]
        # Each tier's own search (poe2_farming_strategies.tablet_tiers: its bonus modifiers).
        trades = {level: budget_trade(part, index, bonus, data) for level, (bonus, _value) in price["tiers"].items()}
        groups.append({
            "index": index, "base": base, "count": max(1, int(count)), "unique": unique, "any": base == ANY_TABLET,
            "name": planner_text("any_tablet", language) if base == ANY_TABLET else slot_name(slot, language, data),
            "art": UNIQUE_TABLETS if unique else tablet_art(art_base, data) if known else TABLET_GENERIC,
            "color": art_base if art_base in MECHANIC_COLORS else None,
            "lines": [line for line in (slot.get("lines") or {}).get(game_language(language), ())],
            "required": rows(required), "bonus": rows(bonus),
            "market": value, "uses": uses, "craft": craft_offer(part, index, data) if own else None,
            "search": search, "payload": payload, "budgets": own,
            "trades": {level: query for level, query in trades.items() if query is not None},
        })
    for group in groups:
        group["price"] = price_chips(group, language, data=data)
    return groups


def set_search(groups, language, data=None):
    """One stash search for all the farm's normal tablets: the kind's own where there is one, else every tablet with a
    modifier they all need."""
    normal = [group for group in groups if not group["unique"]]
    if len(normal) < 2:
        return normal[0]["search"] if normal else ""
    client = client_language(language)
    shared = [mod for mod, _line, _label in normal[0]["required"]
              if all(mod in {own for own, _, _ in group["required"]} for group in normal)]
    parts = [part for mod in shared if (part := fragment(mod, client, data or tablets_today()))]
    return f'{_stash_word(client)} "{"|".join(parts)}"' if parts else _stash_word(client)


def budget_options(part, language, level, data=None):
    """The budgets the farm's tablets have, as the planner's level fields (level_rows): [(level, name, what all the
    tablets cost, chosen, what it asks of a tablet)]."""
    prices = tablet_prices(part, level, data)
    return level_rows(part, [own for own in BUDGET_LEVELS if own in prices["total"]], level, language, prices, data)


def farm_book(tree):
    """The strategies' and masters' data (StrategyBook), read once per tree."""
    if "_farm_book" not in tree.__dict__:
        tree._farm_book = StrategyBook(tree)
    return tree._farm_book


def farm_state(entry, tree):
    """A planner's state with only this farm in it, for a view without the HUD's own one."""
    from poe2_atlas_tree_ui import AtlasTreeState
    state = AtlasTreeState(tree)
    state.choose_strategy(entry)
    return state


def farm_steps(entry, book, groups, checks, language):
    """The steps of the bar in order with their picture and tick; a farm without a league tree has no League, one that
    is played in a place of its own (its "play": the temple) names that in place of the map."""
    pillars = entry["pillars"]
    league = pillars["league_tree"].get("tree")
    normal = [group for group in groups if not group["unique"]] or groups
    # The tablet of the farm's own mechanic, else its first.
    tablet = next((group["art"] for group in groups if group["base"] == entry.get("league")), None) or next(
        (group["art"] for group in groups if group["unique"]), None) or (normal[0]["art"] if normal else TABLET_GENERIC)
    art = {"atlas": ATLAS_ART, "league": TREE_ART.get(league, ""),
           "master": master_art(pillars["master"]["master"], face=True), "waystone": WAYSTONE_ART,
           "tablets": tablet, "map": ""}
    names = {key: step_text(key, language) for key in STEPS}
    if play := entry.get("play"):
        art["map"], names["map"] = play["art"], data_text(play["label"], language)
    return [{"key": key, "label": names[key], "art": art[key], "done": key in checks} for key in STEPS
            if not (key == "league" and league not in book.tree.trees) and not (key == "tablets" and not groups)]


def first_open(steps):
    """Where one is on the way: the first step without a tick, at the end the map."""
    return next((step["key"] for step in steps if not step["done"]), steps[-1]["key"])


def farm_view(entry, tree, language, *, checks=(), in_map=False, folded=None, step=None, listing=False, data=None,
              state=None, copied="", budget_level=None, notice=""):
    """What the card shows for a strategy (poe2_farming_strategies) in the language: no Tk needed.

    checks are the ticked steps of this strategy (poe2_farm_steps.STEPS); in a map the card folds, unless folded says
    otherwise. step is the one picked on the bar, else the first open one; only its content is read. listing shows the
    farms to choose from in its place. budget_level is the tablets' budget picked (BUDGET_LEVELS; else the strategy's
    own), state the planner's (AtlasTreeState) with the trees as the player has them, notice what the check of an own
    tablet has to say."""
    data = data or tablets_today()
    book, game = farm_book(tree), game_language(language)
    pillars, checks = entry["pillars"], set(checks)
    tablets = pillars["tablets"]
    # The planner's price level (AtlasTreeState.price_levels), else the strategy's own: the same in both views.
    level = chosen_level(entry, budget_level, data)
    groups = tablet_groups(tablets, language, data)
    for group in groups:
        group["level"] = group_level(group, level)
        group["each"] = group_value(group, level)
        group["price"] = price_chips(group, language, level, data)
    steps = farm_steps(entry, book, groups, checks, language)
    known = {row["key"] for row in steps}
    shown = step if step in known else first_open(steps)

    prices = tablet_prices(tablets, level, data)
    options = budget_options(tablets, language, level, data)
    day = checked_day(data, tablets)
    besides = planner_text("unique_besides", language, count=prices["uniques"]) if prices["uniques"] else ""
    total = prices["total"].get(level)
    lasts = text("lasts", language, count=prices["count"], uses=prices["uses"],
                 value=price_label(total / prices["uses"], data, language)) if total else ""

    league = pillars["league_tree"].get("tree")
    kinds = tablets_part(book, entry, groups, level, options, language, data) if groups else None
    if shown in ("atlas", "league"):
        subtree = MAIN_TREE if shown == "atlas" else league
        content = tree_part(book, entry, state or farm_state(entry, tree), f"{shown}_tree", subtree, language,
                            shown in checks)
    elif shown == "master":
        content = master_part(book, entry, language, state)
    elif shown == "waystone":
        content = waystone_part(book, entry, language)
        # Below it the second thing to buy, until the tablets are ticked.
        content["next"] = kinds if kinds and "tablets" not in checks else None
    elif shown == "tablets":
        content = kinds
    else:
        content = map_part(book, entry, language)

    master = pillars["master"]["master"]
    return {
        "id": entry["id"], "title": data_text(entry["title"], language), "language": language,
        "chips": farm_chips(entry, language), "tile": farm_tile(book, entry, language),
        "targets": [(data_text(target, game), art) for target, art in
                    zip(entry.get("goal", {}).get("targets", ()), strategy_target_art(entry))],
        "steps": steps, "step": shown, "content": content, "done": {row["key"] for row in steps if row["done"]},
        "listing": bool(listing), "farms": farm_list(book, entry, language) if listing else (),
        "budget_level": level, "budget_options": options,
        "budget_need": " · ".join(filter(None, (lasts, besides, text("map_aside", language),
                                                 planner_text("market_day", language, date=day_label(day, language))
                                                 if day else ""))) if options else "",
        "master": master, "master_title": book.master_name(master, language),
        "master_face": master_art(master, face=True), "groups": groups,
        "league": league if league in tree.trees else None,
        "regex": waystone_search(pillars["waystone"], language, book.rules),
        "stash": set_search(groups, language, data),
        "trade": not data.get("unpriced"),
        "status": text("running", language), "in_map": in_map, "folded": in_map if folded is None else bool(folded),
        "copied": copied, "tree": tree, "notice": notice,
    }


def farm_list(book, entry, language):
    """Every farm to choose from: its whole name, its targets' pictures, its budget (not in SSF mode) and the head's
    chips."""
    from poe2_item_actions import trade_closed
    farms = []
    for other in book.strategies:
        budget = other.get("budget")
        chips = [Label(sentence(planner_text(budget, language)), level=budget)] \
            if budget in BUDGET_LEVELS and not trade_closed() else []
        farms.append({"id": other["id"], "name": book.title(other, language),
                      "arts": [art for art in strategy_target_art(other) if art][:3] or [ATLAS_ART],
                      "chips": chips + farm_chips(other, language),
                      "chosen": entry is not None and other["id"] == entry["id"]})
    return farms


def empty_view(tree, language):
    """No farm chosen yet: the farms to choose from, nothing else."""
    return {"id": "", "language": language, "farms": farm_list(farm_book(tree), None, language), "listing": True,
            "folded": False, "in_map": False, "step": "", "steps": [], "done": set(), "targets": []}


# Drawing ----------------------------------------------------------------------------------------------------------
class FarmCard(StepCanvas):
    """The head, the bar and the step one is at, each on a card of its own; in a map one line.

    A step is there to be seen whole: where it is taller than the HUD may grow (room, from the page), it draws itself
    together a bit at a time (tight): the check of an own tablet becomes a round button, then the gaps get closer,
    then the pictures smaller. The letters stay. Where there is more room (ample), every step fills it: bigger
    pictures and letters, wider rows (ROOMY, stretch)."""

    def __init__(self, parent, *, room=None, **values):
        super().__init__(parent, **values)
        self.view, self.ask_room, self.drawn_room, self.tight = None, room, None, 0
        self.ample, self.stretch, self.wider = False, 0, 0
        self.play_page = "steps"  # what the temple's step shows: its steps, its grid or the maps
        self.play_stage = -1  # which of the grids (play_view), the finished one first

    def show(self, view):
        self.view = view
        self.draw()

    def room(self):
        """The height the card may have before the reader scrolls; None: as much as it likes."""
        room = self.ask_room() if self.ask_room else None
        return self.px(ROOM) if room is None and self.zoom < LARGE else room

    def keep_room(self):
        """Another height, zoom or place of the HUD: the step is drawn for the room it has now; whether it had to."""
        if self.drawn_width is None or self.view is None or self.room() == self.drawn_room:
            return False
        self.draw()
        return True

    def render(self, width):
        view = self.view
        if view is None:
            self.tips, self.surfaces = [], []
            return 1
        self.read_zoom()
        room = self.drawn_room = self.room()
        whole = view["folded"] or view["listing"]
        # The head, the bar and the gaps follow the HUD, not the step: they stay in place from step to step.
        self.ample = room is not None and room >= self.px(AMPLE) and not view["folded"]
        self.goal = min(room, self.px(TALL)) if self.ample else 0
        self.between = self.px(8 if self.ample else 6 if room is None or room > self.rem(560) else 4)
        steps = (0,) if whole else (0, 1, 2, 3) if view["step"] == "tablets" else (0, 2, 3)
        for self.tight in (ROOMY, *steps) if self.ample else steps:
            bottom = self._drawn(width)
            if self.tight == ROOMY and not whole and (free := self.goal - bottom - self.spare) > 1:
                bottom = self._drawn(width, free)  # what is still free makes the step's pieces bigger
            if self.tight == ROOMY and not whole and bottom + self.spare > self.goal + self.px(12):
                continue  # too much for the taller look
            if room is None or bottom + self.spare <= room or whole or self.tight == TIGHT:
                break
        # The fields below the words they hold, the cards below everything.
        self.tag_lower("field")
        self.tag_lower("ground")
        return bottom

    def _drawn(self, width, stretch=0):
        self.paint.reset()
        self.commands.clear()
        self.tips, self.surfaces, self.spare, self.stretch, self.wider = [], [], 0, stretch, 0
        return self._render(width)

    def _render(self, width):
        view = self.view
        self.pad, self.gap, self.line = {ROOMY: (12, 9, 30), 0: (9, 6, 26), 1: (9, 6, 26), 2: (7, 4, 24),
                                         3: (6, 4, 23)}[self.tight]
        self.letters = LETTERS if self.ample else 1.0
        if view["folded"]:
            return self._line(width)
        y = self._head(width) + self.between if view["id"] else 0
        if view["listing"]:
            return self._farms(width, y)
        y = self._way(width, y) + self.between
        self.letters = LETTERS if self.tight == ROOMY else 1.0
        draw = {"atlas": self._tall_tree, "league": self._round_tree, "master": self._master,
                "waystone": self._waystone, "tablets": self._tablets, "map": self._maps}[view["step"]]
        return draw(width, y, view["content"])

    def _more(self, limit, times=1):
        """A share of the height that is still free (ROOMY): the same for each of so many pieces, at most limit."""
        part = max(0, min(limit, self.stretch / max(1, times)))
        self.stretch -= part * times
        return part

    def _ground(self, width, y0, y1, tags=()):
        self.surface(0, y0, width, y1, tags=("ground", *tags))
        return y1

    def _words(self, key, **values):
        return step_text(key, self.view["language"], **values)

    # Head -----------------------------------------------------------------------------------------------------------
    def _targets(self, x, middle, size, tags=()):
        """What the farm finds, as pictures; several overlap a little. Returns the right edge."""
        px, targets = self.px, [(name, art) for name, art in self.view["targets"] if art]
        size = px(size if len(targets) < 2 else size * .82)
        for number, (name, art) in enumerate(targets):
            left = x + number * (size - px(9))
            self.picture(art, left + size / 2, middle, size, tags=tags)
            self.tile((left, middle - size / 2, left + size, middle + size / 2), f"farm-target:{number}",
                      Tile(name, art=art))
        return x + (size + (len(targets) - 1) * (size - px(9)) if targets else 0)

    def _head(self, width):
        view, px = self.view, self.px
        x, right, top = px(10), width - px(9), px(9 if self.ample else 7)
        count, whole = sum(1 for _name, art in view["targets"] if art), 54 if self.ample else 44
        size = px(whole if count < 2 else whole * .82)
        left = x + (size + (count - 1) * (size - px(9)) + px(10) if count else 0)
        font, lines = self.fitted(view["title"], right - left, (NAME, 19, 18, 17))
        y = self.write(left, top, lines, font, TEXT_LIGHT, tags=("title",)) + px(2)
        change = {"label": text("change", view["language"]), "tag": "change", "act": ("change",), "height": 29,
                  "size": SMALL}
        wide, tall = self.button_width(change, 12), self.rem(29)
        fold = self.rem(28) + px(6) if view["in_map"] else 0
        middle, place = y + tall / 2, left
        for label in view["chips"]:
            if place > left and place + self.label_width(label) > right:
                place, middle = left, middle + self.rem(22) + px(5)
            place = self.label(place, middle, label, self.card) + px(5)
        self.info(place, middle, self.card, view["tile"], "farm-info")
        place += self.rem(20) + px(5)
        if place + wide + fold > right:
            middle += tall + px(3)
        if fold:
            # Open in a map: back to the one line.
            self.round_button(right, middle, "farm_up", "fold", ("fold",), self.card, size=28, fill=self.field)
        self.button(right - fold - wide, right - fold, middle - tall / 2, change, self.card)
        bottom = max(middle + tall / 2, top + size) + top
        self._targets(x, bottom / 2, whole)
        return self._ground(width, 0, bottom)

    def _line(self, width):
        """In a map: the master's face, the farm's whole name, that it runs and the button that opens the card. A
        name that needs the room gets it: first the face goes, then the chip."""
        view, px = self.view, self.px
        pad, face = px(12), px(30)
        small = Label(view["status"])
        fold, chip = self.rem(24), self.label_width(small, height=26) + px(8)
        lines, left, right = [], pad, width - pad - fold - px(10)
        for with_face, with_chip in ((True, True), (False, True), (True, False), (False, False)):
            left = pad + (face + px(10) if with_face else 0)
            right = width - pad - fold - px(10) - (chip if with_chip else 0)
            font, lines = self.fitted(view["title"], right - left, (NAME, 18, 17))
            if len(lines) <= 2 and right - left > px(60):
                break
        tall = max(px(30), len(lines) * linespace(self, font))
        middle, bottom = pad + tall / 2, tall + 2 * pad
        if with_face:
            self.paint.disc(pad + face / 2, middle, face, DISC, over=self.card, tags=("fold",))
            self.picture(view["master_face"], pad + face / 2, middle, face - px(2), circle=True, tags=("fold",))
        self.write(left, middle - len(lines) * linespace(self, font) / 2, lines, font, TEXT_LIGHT,
                   tags=("title", "fold"))
        if with_chip:
            self.label(width - pad - fold - chip, middle, small, self.card, height=26, tags=("fold",))
        self.round_button(width - pad, middle, "farm_down", "fold", ("fold",), self.card, size=24)
        return self._ground(width, 0, bottom, tags=("fold",))

    # The farms ------------------------------------------------------------------------------------------------------
    def _farms(self, width, y):
        """Every farm with its whole name, what it finds and its chips, the chosen one blue: a tile over the whole
        width each, two in a row once there are many. Without a farm (empty_view) they are the whole page."""
        view, px, language = self.view, self.px, self.view["language"]
        x0, x1, top, pad = px(10), width - px(10), y, px(12 if self.ample else 9)
        middle = y + pad + self.rem(32) / 2
        left = x1 + px(7)
        if view["id"]:
            left = self.round_button(x1, middle, "farm_close", "close", ("change",), self.card, fill=self.field,
                                     tile=Tile(text("close", language)))
        planner = {"label": text("planner", language), "tag": "planner", "act": ("planner",), "height": 29,
                   "size": SMALL, "trail": "farm_out"}
        wide, heading = self.button_width(planner, 12), text("choose_farm", language)
        sizes = (LEAD if self.ample else TITLE, 15, 14, 13)
        font, lines = self.fitted(heading, left - px(13) - wide - x0, sizes)
        if len(lines) == 1:
            self.button(left - px(7) - wide, left - px(7), middle - self.rem(29) / 2, planner, self.card)
            self.create_text(x0, middle, text=heading, anchor="w", fill=TEXT_LIGHT, font=font)
            y = middle + self.rem(32) / 2 + pad
        else:
            # Large writing leaves the heading no room beside the button, which lay on it: the button goes below.
            font, lines = self.fitted(heading, left - px(7) - x0, sizes)
            y = max(middle + self.rem(32) / 2, self.write(x0, middle - linespace(self, font) / 2, lines, font, TEXT_LIGHT))
            y = self.button(x0, x0 + wide, y + px(4), planner, self.card) + pad
        font, gap, side = self.face(TITLE, "bold"), px(8 if self.ample else 6), px(10)
        columns = 2 if len(view["farms"]) > 4 and (x1 - x0 - gap) / 2 >= self.rem(200) else 1
        cell, icon = (x1 - x0 - gap * (columns - 1)) / columns, px(52 if self.ample else 40)
        step = icon * .66  # several finds overlap, as in the head
        tiles = []
        for farm in view["farms"]:
            words = side + icon + step * (len(farm["arts"]) - 1) + px(10)
            tiles.append((farm, words, self.wrap(font, farm["name"], cell - words - side)))
        for start in range(0, len(tiles), columns):
            row, talls = tiles[start:start + columns], []
            for farm, words, lines in row:
                chips = self._chip_rows(farm["chips"], cell - words - side)
                talls.append(len(lines) * linespace(self, font) + chips * self.rem(22) + max(0, chips - 1) * px(5)
                             + (px(5) if chips else 0))
            tall = max(icon, *talls) + 2 * px(11 if self.ample else 8)
            for column, ((farm, words, lines), block) in enumerate(zip(row, talls)):
                left, tag = x0 + column * (cell + gap), f"farm:{farm['id']}"
                fill = self.chosen if farm["chosen"] else self.field
                self.paint.box(left, y, left + cell, y + tall, px(13), fill, over=self.card, tags=(tag, "field"))
                for number, art in enumerate(farm["arts"]):
                    self.picture(art, left + side + icon / 2 + number * step, y + tall / 2, icon, tags=(tag,))
                at = self.write(left + words, y + (tall - block) / 2, lines, font, TEXT_LIGHT, tags=(tag,))
                if farm["chips"]:
                    self.labels(left + words, left + cell - side, at + px(5), farm["chips"], fill, tags=(tag,))
                self.act(tag, "farm", farm["id"])
            y += tall + gap
        return self._ground(width, top, y - gap + pad)

    def _chip_rows(self, chips, room):
        """In how many rows the chips stand (StepCanvas.labels)."""
        rows, x = 1 if chips else 0, 0
        for chip in chips:
            wide = self.label_width(chip)
            if x and x + wide > room:
                rows, x = rows + 1, 0
            x += wide + self.px(5)
        return rows

    # The bar --------------------------------------------------------------------------------------------------------
    def _way(self, width, y):
        """The six steps in three groups; the shown one blue with its name, a tick on what is done."""
        cells = {step["key"]: {**step, "circle": step["key"] == "master" or step["key"] == "map" and bool(step["art"]),
                               "sign": "farm_map" if step["key"] == "map" and not step["art"] else "",
                               "scale": 1.31 if step["key"] == "league" else 1} for step in self.view["steps"]}
        groups = [found for keys in GROUPS if (found := [cells[key] for key in keys if key in cells])]
        return self.bar(width, y, groups, self.view["step"], "step", icon=38 if self.ample else 32)

    # Pieces of the steps --------------------------------------------------------------------------------------------
    def _tick(self, main=False):
        """The step's own button: what to do, once done "Abgehakt" in green; only a step without Trade has it in
        sand."""
        key = self.view["step"]
        if key in self.view["done"]:
            return {"label": self._words("ticked"), "tag": f"tick:{key}", "act": ("tick", key), "kind": "done",
                    "lead": "farm_check"}
        words = {"atlas": "tick_tree", "league": "tick_tree", "master": "tick_choices"}.get(key, "tick")
        return {"label": self._words(words), "tag": f"tick:{key}", "act": ("tick", key),
                "kind": "main" if main else "plain"}

    def _large(self):
        key = self.view["step"]
        return {"label": self._words("large"), "tag": f"large:{key}", "act": ("large", key), "lead": "farm_large"}

    def _tree_buttons(self, part):
        """The two buttons of a tree: its tick and the planner. Where the own tree stands in place of the farm's plan,
        the plan again: beside the tick of a tree with points, alone for an empty one, which nobody can have set."""
        if not part["lacks_plan"]:
            return self._tick(main=True), self._large()
        key = self.view["step"]
        plan = {"label": self._words("load_plan"), "tag": f"plan:{key}", "act": ("plan", key),
                "kind": "plain" if part["planned"] else "main"}
        return (self._tick(main=True), plan) if part["planned"] else (plan, self._large())

    def _copied(self, key, label, tile):
        """A copy button, for a moment with a tick after its click."""
        done = self.view["copied"] == key
        return {"label": self._words("copied") if done and label else label, "room": label, "tag": key,
                "act": ("copy", key),
                "lead": "farm_check" if done else "farm_copy", "tile": tile}

    def _sign_size(self, sign, room, size=TITLE):
        """(width, height, lines, font) of a numbered sign in the room."""
        px, font = self.px, self.face(size, "bold")
        aside = 2 * px(5) + self.rem(18) + 2 * px(6) + self.rem(20)
        lines = self.wrap(font, sign.text, room - aside, balance=True)
        return (aside + max(measure(self, font, line) for line in lines),
                max(self.rem(28), len(lines) * linespace(self, font) + 2 * px(3)), lines, font)

    def _sign(self, x, y, size, sign):
        """A node's sign: its number as at the tree, what it gives, the i. A choice is blue: the farm picks it."""
        px, (wide, tall, lines, font) = self.px, size
        middle, tag = y + tall / 2, f"sign:{sign.number}"
        fill = self.chosen if sign.choice else self.field
        self.paint.box(x, y, x + wide, y + tall, px(14), fill, over=self.card, tags=(tag,))
        number = self.rem(18)
        self.paint.disc(x + px(5) + number / 2, middle, number, "#eceae5", over=fill, tags=(tag,))
        self.create_text(round(x + px(5) + number / 2), round(middle), text=str(sign.number), fill="#14171a",
                         font=self.face(13, "bold"), tags=(tag,))
        self.write(x + px(5) + number + px(6), middle - len(lines) * linespace(self, font) / 2, lines, font, TEXT_LIGHT,
                   tags=(tag,))
        self.info(x + wide - px(5) - self.rem(20), middle, fill, fill=CHOICE_MARK if sign.choice else self.field3,
                  tags=(tag,))
        self.tile((x, y, x + wide, y + tall), f"farm-node:{sign.node}", sign.tile)
        return y + tall

    def _picture_signs(self, x0, x1, y, room, signs):
        """In a taller HUD the signs of the tall tree as tiles with the node's picture, as the master's choices; False
        where the room or a picture is missing."""
        px, font, gap = self.px, self.face(TITLE, "bold"), self.px(10)
        named = [self.wrap(font, sign.text, x1 - x0 - 2 * px(10), balance=True) for sign in signs]
        if not signs or not all(sign.tile.art for sign in signs) or \
                any(line.endswith("-") for lines in named for line in lines):
            return False
        words, inset = [len(lines) * linespace(self, font) for lines in named], px(10)
        icon = min(px(76), (room - sum(words) - len(signs) * (2 * inset + px(6)) - gap * (len(signs) - 1)) / len(signs))
        if icon < px(44):
            return False
        for sign, lines, high in zip(signs, named, words):
            tag, fill = f"sign:{sign.number}", self.chosen if sign.choice else self.field
            tall, number = 2 * inset + icon + px(6) + high, self.rem(20)
            self.paint.box(x0, y, x1, y + tall, px(14), fill, over=self.card, tags=(tag,))
            self.picture(sign.tile.art, (x0 + x1) / 2, y + inset + icon / 2, icon, circle=True, tags=(tag,))
            left, middle = x0 + px(9) + number / 2, y + px(9) + number / 2
            self.paint.disc(left, middle, number, "#eceae5", over=fill, tags=(tag,))
            self.create_text(round(left), round(middle), text=str(sign.number), fill="#14171a",
                             font=self.face(BODY, "bold"), tags=(tag,))
            self.info(x1 - px(9) - self.rem(20), middle, fill, fill=CHOICE_MARK if sign.choice else self.field3,
                      tags=(tag,))
            self.write((x0 + x1) / 2, y + inset + icon + px(6), lines, font, TEXT_LIGHT, anchor="n", tags=(tag,))
            self.tile((x0, y, x1, y + tall), f"farm-node:{sign.node}", sign.tile)
            y += tall + gap
        return True

    def _tree_labels(self, part):
        """[(label, key, tile)] of a tree: how much is set, its goal, the choices left open."""
        found = [(Label(part["count"]), "", None)]
        if part["own"]:
            found.append((Label(part["own"]), "", None))
        if part["hint"]:
            found.append((part["hint"][0], "farm-any-tree", part["hint"][1]))
        if part["goal"]:
            found.append((part["goal"], "farm-goal", part["goal_tile"]))
        if part["enough"]:
            found.append((part["enough"], "farm-enough", part["note"]))
        if part["open"]:
            found.append((Label(part["open_label"], open=True), "farm-open", part["open_tile"]))
        return found

    def _note(self, x, middle, tile, key):
        """The i behind words that end at x, where the farm has something to say about them."""
        if tile is not None:
            self.info(x + self.px(7), middle, self.card, tile, key)

    # Atlas and League -----------------------------------------------------------------------------------------------
    def _tree_height(self, y):
        """How tall the card of a tree from y may be: the draft's height, no more than the reader shows, in a taller
        HUD down to the end of its room."""
        if self.tight == ROOMY:
            return self.goal - y
        return self.rem(372) if self.drawn_room is None else max(self.rem(200), min(self.rem(372), self.drawn_room - y))

    def _tall_tree(self, width, y, part):
        """The tall Atlas tree at the left, beside it its few numbered nodes and the two buttons."""
        px, pad = self.px, self.px(self.pad)
        x0, x1, top = px(10), width - px(10), y + pad
        tall = self._tree_height(y) - 2 * pad
        left, up, right, down = tree_bounds(self.view["tree"], part["subtree"])
        rim, gap, roomy = px(5), px(15), self.tight == ROOMY
        tick, large = self._tree_buttons(part)
        least = max(self.button_width(tick, 10), self.button_width(large, 10), self.rem(140))
        wide = min((tall - 2 * rim) * (right - left) / (down - up) + 2 * rim,
                   (x1 - x0) * (.6 if roomy else .5 if self.zoom < LARGE else .47), x1 - x0 - gap - least)
        x = x0 + wide + gap
        font = self.face(TITLE, "bold")
        at = self.write(x, top, self.wrap(font, part["title"], x1 - x), font, TEXT_LIGHT) + px(7)
        at = self.tiled(x, x1, at, self._tree_labels(part)) + px(self.gap + 4)
        both = 2 * self.rem(35) + px(7)
        signs = [(sign, self._sign_size(sign, x1 - x)) for sign in part["signs"]]
        if roomy and self._picture_signs(x, x1, at, top + tall - both - px(12) - at, part["signs"]):
            signs = []
        if any(line.endswith("-") for _sign, (_wide, _tall, lines, _font) in signs for line in lines):
            # Rather a size smaller than a word in two.
            signs = [(sign, self._sign_size(sign, x1 - x, BODY)) for sign in part["signs"]]
        # The signs a bit further apart where the tree leaves them the room.
        spare = top + tall - both - px(6) - at - sum(size[1] for _sign, size in signs)
        gap = min(px(26 if roomy else 12), max(px(self.gap), round(spare / max(1, len(signs)))))
        for sign, size in signs:
            at = self._sign(x, at, size, sign) + gap
        bottom = max(top + tall, at - gap + px(8) + both)
        at = self.button(x, x1, bottom - both, tick, self.card) + px(7)
        self.button(x, x1, at, large, self.card)
        self.tree(self.view["tree"], part, (x0, top, x0 + wide, bottom), rim,
                  15 if roomy or self.zoom >= LARGE else 13)
        return self._ground(width, y, bottom + pad)

    def _round_tree(self, width, y, part):
        """The round league tree over the width, its numbered nodes below it."""
        px, pad = self.px, self.px(self.pad)
        x0, x1, top = px(10), width - px(10), y + pad
        font, labels = self.face(TITLE, "bold"), self._tree_labels(part)
        aside = sum(self.label_width(label) for label, _key, _tile in labels) + px(5) * (len(labels) - 1)
        mark = px(7) + self.rem(20) if part["note"] else 0
        if x0 + measure(self, font, part["title"]) + mark + px(8) + aside <= x1:
            middle = top + self.rem(24) / 2
            self.create_text(x0, middle, text=part["title"], anchor="w", fill=TEXT_LIGHT, font=font)
            self._note(x0 + measure(self, font, part["title"]), middle, part["note"], "farm-tree-note")
            at = self.tiled(x0, x1, middle - self.rem(22) / 2, labels, right=True) + px(6)
        else:
            lines = self.wrap(font, part["title"], x1 - x0 - mark)
            at = self.write(x0, top, lines, font, TEXT_LIGHT)
            self._note(x0 + measure(self, font, lines[-1]), at - linespace(self, font) / 2, part["note"],
                       "farm-tree-note")
            at = self.tiled(x0, x1, at + px(4), labels) + px(6)
        rows = self._sign_rows(part["signs"], x1 - x0)
        if len(rows) > 2:
            # Four signs in three rows leave the tree little: a size smaller they may stand two and two.
            rows = min(rows, self._sign_rows(part["signs"], x1 - x0, SMALL), key=len)
        below = sum(max(size[1] for _sign, size, _x in row) + px(5) for row in rows) + px(7) + self.rem(35) + pad
        tall = max(self.rem(180), y + self._tree_height(y) - at - below - px(2))
        self.tree(self.view["tree"], part, (x0, at, x1, at + tall), px(3),
                  15 if self.tight == ROOMY or self.zoom >= LARGE else 13)
        at += tall + px(2)
        for row in rows:
            for sign, size, left in row:
                self._sign(x0 + left, at, size, sign)
            at += max(size[1] for _sign, size, _x in row) + px(5)
        at = self.buttons(x0, x1, at + px(2), self._tree_buttons(part), self.card)
        return self._ground(width, y, at + pad)

    def _sign_rows(self, signs, room, size=TITLE):
        """The signs in rows of (sign, size, x): one row where all fit, else two that read downwards, else in order."""
        gap = self.px(6)
        sizes = [self._sign_size(sign, room, size) for sign in signs]

        def rows(split):
            out = []
            for row in split:
                x, placed = 0, []
                for index in row:
                    placed.append((signs[index], sizes[index], x))
                    x += sizes[index][0] + gap
                out.append(placed)
            return out

        def used(row):
            return sum(sizes[index][0] for index in row) + gap * (len(row) - 1)

        order = list(range(len(signs)))
        if not order:
            return []
        if used(order) <= room:
            return rows([order])
        first, second = order[::2], order[1::2]
        columns = [max(sizes[index][0] for index in order[start:start + 2]) for start in range(0, len(order), 2)]
        if sum(columns) + gap * (len(columns) - 1) <= room:
            starts = [sum(columns[:number]) + gap * number for number in range(len(columns))]
            return [[(signs[index], sizes[index], starts[number]) for number, index in enumerate(row)]
                    for row in (first, second) if row]
        split = [[]]
        for index in order:
            if split[-1] and used([*split[-1], index]) > room:
                split.append([])
            split[-1].append(index)
        return rows(split)

    # Master ---------------------------------------------------------------------------------------------------------
    def _master(self, width, y, part):
        """All the master's choices as in the game, the farm's lit on blue; beside them his face and the names."""
        px = self.px
        if self.tight == ROOMY:
            return self._big_master(width, y, part)
        x0, x1, top = px(10), width - px(10), y + px(self.pad)
        columns, gap, pad = max(len(row) for row in part["rows"]), px(self.gap), px(4)
        icon = next((size for size in ((48, 42) if self.tight < 3 else (42,))
                     if x1 - x0 - px(12) - columns * (px(size) + 2 * pad)
                     - gap * (columns - 1) >= self.rem(180)), 36)
        cell = px(icon) + 2 * pad
        x = x0 + columns * cell + (columns - 1) * gap + px(12)
        face, font, bold = px(56), self.face(BODY, "bold"), self.face(TITLE, "bold")
        lines = self.wrap(bold, part["name"], x1 - x - face - px(8) - (px(7) + self.rem(20) if part["note"] else 0))
        self.picture(part["face"], x + face / 2, top + px(1) + face / 2, face, circle=True)
        self.write(x + face + px(8), top + px(1) + face / 2 - len(lines) * linespace(self, bold) / 2, lines, bold,
                   TEXT_LIGHT)
        self._note(x + face + px(8) + max(measure(self, bold, line) for line in lines), top + px(1) + face / 2,
                   part["note"], "farm-master-note")
        at = top + face + px(2)
        mark = self.rem(20)
        names = [(ident, self.wrap(font, name, x1 - x - 2 * px(9) - px(8) - mark), tile)
                 for ident, name, tile in part["choices"]]
        talls = [max(self.rem(38), len(lines) * linespace(self, font) + 2 * px(5)) for _ident, lines, _tile in names]
        grid = len(part["rows"]) * cell + (len(part["rows"]) - 1) * gap
        beside = at - top + sum(talls) + gap * len(talls)
        spare = max(0, grid - beside) / max(1, len(talls))  # both sides end together
        for (ident, lines, tile), tall in zip(names, talls):
            at += gap
            tall += spare
            self.paint.box(x, at, x1, at + tall, px(11), self.field, over=self.card)
            self.write(x + px(9), at + (tall - len(lines) * linespace(self, font)) / 2, lines, font, TEXT_LIGHT)
            self.info(x1 - px(9) - mark, at + tall / 2, self.field, fill=self.field3)
            self.tile((x, at, x1, at + tall), f"farm-choice:{ident}", tile)
            at += tall
        bottom = max(at, top + grid)
        step = (bottom - top - cell) / max(1, len(part["rows"]) - 1)
        for row, options in enumerate(part["rows"]):
            for column, (ident, on, tile) in enumerate(options):
                left, up = x0 + column * (cell + gap), top + row * step
                if on:
                    self.paint.box(left, up, left + cell, up + cell, px(10), self.chosen, over=self.card)
                self.picture(tile.art if on else tile.art.replace("-active", ""), left + cell / 2, up + cell / 2,
                             px(icon), shade=1.0 if on else .42)
                self.tile((left, up, left + cell, up + cell), f"farm-option:{ident}", tile)
        at = self.buttons(x0, x1, bottom + px(self.gap + 2), [self._tick(main=True), self._large()], self.card)
        return self._ground(width, y, at + px(self.pad))

    def _big_master(self, width, y, part):
        """In a taller HUD his choices over the whole width, the farm's with their names below their pictures."""
        px = self.px
        x0, x1, at, gap = px(10), width - px(10), y + px(self.pad), px(6)
        columns, rows = max(len(row) for row in part["rows"]), len(part["rows"])
        face, bold, font = px(58) + self._more(px(18)), self.face(LEAD, "bold"), self.face(SMALL, "bold")
        lines = self.wrap(bold, part["name"], x1 - x0 - face - px(12) - (px(7) + self.rem(20) if part["note"] else 0))
        self.picture(part["face"], x0 + face / 2, at + face / 2, face, circle=True)
        self.write(x0 + face + px(12), at + (face - len(lines) * linespace(self, bold)) / 2, lines, bold, TEXT_LIGHT)
        self._note(x0 + face + px(12) + max(measure(self, bold, line) for line in lines), at + face / 2, part["note"],
                   "farm-master-note")
        at += face + px(self.gap)
        cell, names = (x1 - x0 - gap * (columns - 1)) / columns, {ident: name for ident, name, _tile in part["choices"]}
        named = {ident: self.wrap(font, name, cell - 2 * px(6), balance=True) for ident, name in names.items()}
        # Every row as tall as the longest name asks, or by its own names where long ones would pass the goal.
        below = [max((len(named[ident]) for ident, _on, _tile in options if ident in named), default=0)
                 * linespace(self, font) for options in part["rows"]]
        around = (px(16) + gap) * rows + px(self.gap + 2) + self.rem(35) + px(self.pad)
        if at + around + rows * (px(44) + max(below, default=0)) <= self.goal - self.spare:
            below = [max(below, default=0)] * rows
        icon = min(px(44) + self._more(px(34), rows), cell - px(20))
        spread, top = self._more(px(24), rows), at - gap
        tall = 0
        for row, options in enumerate(part["rows"]):
            top += tall + gap
            tall = px(6) + icon + px(4) + below[row] + px(6) + spread
            for column, (ident, on, tile) in enumerate(options):
                left = x0 + column * (cell + gap)
                block = icon + (px(4) + len(named[ident]) * linespace(self, font) if ident in named else 0)
                up = top + (tall - block) / 2
                self.paint.box(left, top, left + cell, top + tall, px(12), self.chosen if on else self.field,
                               over=self.card)
                self.picture(tile.art if on else tile.art.replace("-active", ""), left + cell / 2, up + icon / 2, icon,
                             shade=1.0 if on else .5)
                if ident in named:
                    self.write(left + cell / 2, up + icon + px(4), named[ident], font, TEXT_LIGHT, anchor="n")
                    self.info(left + cell - px(5) - self.rem(18), top + px(5) + self.rem(18) / 2, self.chosen, size=18,
                              fill=CHOICE_MARK)
                self.tile((left, top, left + cell, top + tall), f"farm-option:{ident}", tile)
        at = self.buttons(x0, x1, top + tall + px(self.gap), [self._tick(main=True), self._large()], self.card)
        return self._ground(width, y, at + px(self.pad))

    # Waystone -------------------------------------------------------------------------------------------------------
    def _waystone(self, width, y, part):
        px, gap, roomy = self.px, self.px(self.gap), self.tight == ROOMY
        x0, x1, top = px(10), width - px(10), y + px(self.pad)
        size = px(84) + self._more(px(60)) if roomy else px(60 if self.tight < 2 else 46)
        rows = -(-len(part["values"]) // 2)
        high = self.rem(38) + self._more(self.rem(22), rows) if roomy else self.rem(34 if self.tight < 2 else 28)
        font = self.face(BODY, "bold")
        beside = 0 if part["values"] else self.rem(20) + px(7)  # without values the title carries the i
        lead, lines = self.fitted(part["title"], x1 - x0 - size - px(12) - beside, (LEAD, 19, 18, 17))
        tall = max(size, len(lines) * linespace(self, lead))
        self.picture(part["art"], x0 + size / 2, top + tall / 2, size)
        end = self.write(x0 + size + px(12), top + (tall - len(lines) * linespace(self, lead)) / 2, lines, lead,
                         TEXT_LIGHT)
        if beside:
            self.info(x0 + size + px(19) + measure(self, lead, lines[-1]), end - linespace(self, lead) / 2, self.card,
                      part["tile"], "farm-wanted")
        at = top + tall + gap
        if part["values"]:
            middle = at + self.rem(self.line) / 2
            title = self.face(TITLE, "bold")
            self.create_text(x0, middle, text=part["wanted"], anchor="w", fill=TEXT_LIGHT, font=title)
            self.info(x0 + measure(self, title, part["wanted"]) + px(7), middle, self.card, part["tile"], "farm-wanted")
            at += self.rem(self.line) + gap
            cell = (x1 - x0 - gap) / 2
            star = self.rem(15) + px(7)
            cells = [(label, self.wrap(font, label.text, cell - 2 * px(11) - (star if label.star else 0)))
                     for label in part["values"]]
            for start in range(0, len(cells), 2):
                row = cells[start:start + 2]
                tall = max(high,
                           max(len(lines) for _label, lines in row) * linespace(self, font) + 2 * px(3))
                for column, (label, lines) in enumerate(row):
                    self._value(x0 + column * (cell + gap), at, cell, tall, label, lines, font)
                at += tall + gap
            at += px(1)
        trade = {"label": planner_text("trade", self.view["language"]).rstrip(" ↗"), "tag": "trade:waystone",
                 "act": ("trade_waystone",), "kind": "main", "trail": "farm_out", "tile": part["trade_tile"]}
        at = self.buttons(x0, x1, at, [self._tick(), self._copied("copy:waystone", self._words("regex"),
                                                                  part["regex_tile"]),
                                       *((trade,) if self.view["trade"] else ())], self.card)
        bottom = self._ground(width, y, at + px(self.pad))
        return self._next(width, bottom + gap, part["next"]) if part["next"] else bottom

    def _value(self, x, y, wide, tall, label, lines, font):
        px, left = self.px, x + self.px(11)
        ink = self.muted if label.strike else TEXT_LIGHT
        self.paint.box(x, y, x + wide, y + tall, px(11), self.field, over=self.card)
        if label.star:
            self.sign("farm_star", left + self.rem(15) / 2, y + tall / 2, self.rem(15), ink)
            left += self.rem(15) + px(7)
        at = y + (tall - len(lines) * linespace(self, font)) / 2
        for line in lines:
            self.create_text(left, at, text=line, anchor="nw", fill=ink, font=font)
            if label.strike:
                middle = round(at + linespace(self, font) / 2)
                self.create_line(left, middle, left + measure(self, font, line), middle, fill=ink, width=max(1, px(2)))
            at += linespace(self, font)

    def _next(self, width, y, part):
        """Below the Waystone the second thing to buy: the tablets in one line, a unique one in its own."""
        px = self.px
        x0, x1, top = px(10), width - px(10), y
        font, small = self.face(TITLE, "bold"), self.face(SMALL)
        y += px(5)
        y += self._more(px(6)) if self.tight == ROOMY else 0
        if part["kinds"]:
            icon, tag = px(42 if self.tight == ROOMY else 32), "tablets"
            count = planner_text("tablet_count", self.view["language"], count=part["count"])
            under = self._words("last_short", uses=part["uses"])
            tall = max(self.rem(42), linespace(self, font) + linespace(self, small) + px(4 if self.tight < 2 else 0),
                       icon + px(4)) + self._more(px(8))
            middle, over = y + tall / 2, y
            right = self.round_button(x1, middle, "farm_right", tag, ("step", "tablets"), self.card, fill=self.field2,
                                      tile=Tile(self._words("see_tablets"))) - px(9)
            pictures = [kind.art for kind in part["kinds"] for _ in range(kind.count)]
            x = x0
            for art in pictures:
                self.picture(art, x + icon / 2, middle, icon, tags=(tag,))
                x += icon + px(3)
            x += px(6)
            at = middle - (linespace(self, font) + linespace(self, small)) / 2
            self.create_text(x, at, text=count, anchor="nw", fill=TEXT_LIGHT, font=font, tags=(tag,))
            self.create_text(x, at + linespace(self, font), text=under, anchor="nw", fill=self.side, font=small,
                             tags=(tag,))
            end = x + max(measure(self, font, count), measure(self, small, under))
            if part["total"] and end + px(8) + measure_money(self, font, part["total"]) <= right:
                draw_money(self, right, middle, part["total"], font, TEXT_LIGHT, anchor="e", tags=(tag,))
            elif part["total"]:
                y += self.rem(22)
                draw_money(self, right, middle + tall / 2 + self.rem(22) / 2, part["total"], font, TEXT_LIGHT,
                           anchor="e", tags=(tag,))
            y += tall
            # The whole line takes the click, also between its words.
            self.paint.box(x0 - px(4), over, x1 + px(4), y, px(11), self.card, over=self.card, tags=(tag, "field"))
        for kind in part["uniques"]:
            y = self._kind(x0, x1, y + px(2), kind, self.card)
        return self._ground(width, top, y + px(5))

    # Tablets --------------------------------------------------------------------------------------------------------
    def _levels(self, x0, x1, y, levels):
        """Low, Mid and High as three equal fields with their price alone, the chosen one blue."""
        px, gap = self.px, self.px(self.gap)
        name_font = self.face(BODY, "bold")
        cell = (x1 - x0 - gap * (len(levels) - 1)) / max(1, len(levels))
        # Prices of three figures stand closer before name and price go below each other.
        for size, side in ((18, 10), (TITLE, 8), (SMALL, 6)):
            font = self.face(size, "bold")
            beside = all(measure(self, name_font, name) + px(4) + measure_money(self, font, price) + 2 * px(side)
                         <= cell for _own, name, price, _chosen in levels)
            if beside:
                break
        else:
            font = self.face(18, "bold")
        tall = linespace(self, self.face(18, "bold")) + 2 * px(9 if self.tight == ROOMY else 6 if self.tight < 2 else 4) \
            + (0 if beside else linespace(self, name_font)) + self._more(px(8))
        for number, (own, name, price, chosen) in enumerate(levels):
            x, tag = x0 + number * (cell + gap), f"level:{own}"
            self.paint.box(x, y, x + cell, y + tall, px(11), self.chosen if chosen else self.field, over=self.card,
                           tags=(tag,))
            if beside:
                self.create_text(x + px(side), y + tall / 2, text=name, anchor="w", fill=LEVEL_INK[own], font=name_font,
                                 tags=(tag,))
                draw_money(self, x + cell - px(side), y + tall / 2, price, font, TEXT_LIGHT, anchor="e", tags=(tag,))
            else:
                self.create_text(round(x + cell / 2), y + px(6), text=name, anchor="n", fill=LEVEL_INK[own],
                                 font=name_font, tags=(tag,))
                draw_money(self, x + cell / 2, y + px(6) + linespace(self, name_font), price, font, TEXT_LIGHT,
                           anchor="n", tags=(tag,))
            self.act(tag, "level", own)
        return y + tall

    def _terms(self, x0, x1, y, part, last_first):
        """How long the tablets last with what that makes per map, and the modifier they must have with how many bonus
        ones the level asks for: price and number at the right of these lines or, where one of them has no room there,
        together in a line below. Measured for every price level: another one changes words, not the page."""
        px, small, tall, mark = self.px, self.face(SMALL), self.rem(self.line), self.rem(20)
        must, unit = self.label_width(Label(self._words("required"))), self._words("per_map")
        bonus = max((self.label_width(Label(words)) for words in part["bonuses"]), default=0) + px(5) + mark
        info = px(7) + mark if part["last_tile"] else 0

        def price():
            return max(measure_money(self, font, value) for value in part["per_maps"]) + px(5) \
                + measure(self, small, unit)

        for size, gap in ((TITLE, px(6)), (TITLE, px(4)), (SMALL, px(6)), (SMALL, px(4))):
            font = self.face(size, "bold")
            wanted = [measure(self, font, part["last"]) + info + (px(8) + price() if part["per_maps"] else 0)]
            for name, value, _tile in part["required"][:1]:
                roll = gap + measure(self, font, value) if value else 0
                wanted.append(measure(self, font, name) + roll + gap + must + gap + mark
                              + (px(8) + bonus if part["bonuses"] else 0))
            if beside := max(wanted) <= x1 - x0:
                break
        else:
            font, gap = self.face(TITLE, "bold"), px(6)

        def money(middle):
            if part["per_map"]:
                self.create_text(x1, middle, text=unit, anchor="e", fill=self.side, font=small)
                draw_money(self, x1 - measure(self, small, unit) - px(5), middle, part["per_map"], font, TEXT_LIGHT,
                           anchor="e")

        def extra(left, middle):
            if part["bonus"]:
                left = self.label(left, middle, Label(part["bonus"]), self.field) + px(5)
                if part["bonus_tile"]:
                    self.info(left, middle, self.field, part["bonus_tile"], "farm-bonus", fill=self.field3)

        def last(y):
            lines = self.wrap(font, part["last"], x1 - x0 - info)
            for line in lines:
                self.create_text(x0, y + tall / 2, text=line, anchor="w", fill=TEXT_LIGHT, font=font)
                y += tall
            if info:
                self.info(x0 + measure(self, font, lines[-1]) + px(7), y - tall / 2, self.field, part["last_tile"],
                          "farm-levels", fill=self.field3)
            if beside:
                money(y - tall / 2)
            return y

        def required(y):
            for number, (name, value, tile) in enumerate(part["required"]):
                x, middle = x0, y + tall / 2
                wide = measure(self, font, name) + (gap + measure(self, font, value) if value else 0)
                if x0 + wide + 2 * gap + must + mark > x1:
                    # Name and roll on lines of their own, then the chip with the i.
                    y = self.write(x0, y, self.wrap(font, f"{name} {value}".strip(), x1 - x0), font, TEXT_LIGHT)
                    middle = y + tall / 2
                else:
                    self.create_text(x, middle, text=name, anchor="w", fill=TEXT_LIGHT, font=font)
                    x += measure(self, font, name) + gap
                    if value:
                        self.create_text(x, middle, text=value, anchor="w", fill=WISH, font=font)
                        x += measure(self, font, value) + gap
                x = self.label(x, middle, Label(self._words("required")), self.field, fill=WISH_FILL, ink=WISH_TEXT)
                self.info(x + gap, middle, self.field, tile, f"farm-mod:{number}", fill=self.field3)
                if beside and number == 0 and part["bonus"]:
                    extra(x1 - self.label_width(Label(part["bonus"])) - px(5) - mark, middle)
                y = middle + tall / 2
            return y

        rows = [last, required] if last_first else [required, last]
        for row in rows if part["required"] else [last]:
            y = row(y) + px(3)
        if beside or not (part["bonuses"] or part["per_maps"]):
            return y
        extra(x0, y + tall / 2)
        if part["bonuses"] and part["per_maps"] and bonus + px(8) + price() > x1 - x0:
            y += tall  # not even these two in one line
        money(y + tall / 2)
        return y + tall + px(3)

    def _kind_columns(self, x0, x1, kind):
        """A kind's row: (gap, picture, mechanic, i, right end of the price or chip, its width, room for the name)."""
        px = self.px
        narrow = x1 - x0 < self.rem(330)
        gap = px(5 if narrow else 8)
        icon = px(34 if narrow or self.tight > 2 else 38) if self.tight != ROOMY else px(42 if narrow else 48)
        right = x1 - (self.rem(32) + gap if kind.trade else 0)
        if kind.unique:
            side = self.label_width(Label(self._words("one_per_map", count=kind.count)))
        else:
            side = max((measure_money(self, self.face(TITLE, "bold"), price) for price in (*kind.prices, kind.price)
                        if price), default=0)
            side = max(side, measure(self, self.face(SMALL), self._words("per_tablet"))) if side else 0
        mark = 0 if kind.unique else self.rem(21) + px(6)
        info = px(6) + self.rem(20) if kind.unique and kind.lines else 0
        return gap, icon, mark, info, right, side, right - side - gap - (x0 + icon + gap) - mark - info

    def _kind(self, x0, x1, y, kind, over, size=TITLE):
        """One kind of tablet in a row: picture, mechanic, whole name, what one costs, its own Trade; a unique with
        its i and how many go into a map."""
        px, language = self.px, self.view["language"]
        gap, icon, mark, info, right, side, room = self._kind_columns(x0, x1, kind)
        font, big, small = self.face(size, "bold"), self.face(TITLE, "bold"), self.face(SMALL)
        unit, x = self._words("per_tablet"), x0 + icon + gap
        chip = Label(self._words("one_per_map", count=kind.count)) if kind.unique else None
        lines = self.wrap(font, kind.title, room)
        tight = px(2)  # price and unit belong together, closer than two lines of text
        tall = max(self.rem(41.5) if self.tight < 2 else icon, len(lines) * linespace(self, font),
                   linespace(self, big) + linespace(self, small) - tight if kind.price else 0,
                   icon + px(4) if self.tight == ROOMY else 0) + self.wider
        middle = y + tall / 2
        self.picture(kind.art, x0 + icon / 2, middle, icon)
        if mark:
            if kind.any or not kind.mechanic:
                self.sign("farm_any", x + self.rem(21) / 2, middle, self.rem(20), TEXT_LIGHT)
            else:
                self.picture(mechanic_art(kind.mechanic), x + self.rem(21) / 2, middle, self.rem(21), circle=True)
            x += mark
        self.write(x, middle - len(lines) * linespace(self, font) / 2, lines, font, TEXT_LIGHT)
        if info:
            tile = Tile(kind.name, art=kind.art, rows=tuple(("line", line) for line in kind.lines))
            self.info(x + max(measure(self, font, line) for line in lines) + px(6), middle, over, tile,
                      f"farm-unique:{kind.index}", fill=self.field3)
        if chip:
            self.label(right - side, middle, chip, over)
        elif kind.price:
            top = middle - (linespace(self, big) + linespace(self, small) - tight) / 2
            draw_money(self, right, top, kind.price, big, TEXT_LIGHT, anchor="ne")
            self.create_text(right, top + linespace(self, big) - tight, text=unit, anchor="ne", fill=self.side,
                             font=small)
        if kind.trade:
            self.round_button(x1, middle, "farm_out", f"trade:{kind.index}", ("trade", kind.index), over,
                              tile=Tile(kind.name, step_text("on_trade", language)))
        return y + tall

    def _field(self, x0, y0, x1, y1):
        self.paint.box(x0, y0, x1, y1, self.px(11), self.field, over=self.card, tags=("field",))
        return y1

    def _tablets(self, width, y, part):
        """The price level, how long the tablets last, the required modifier, then each kind with its price and Trade;
        a unique one apart. Below, the check of an own tablet."""
        px, language = self.px, self.view["language"]
        x0, x1, at = px(10), width - px(10), y + px(self.pad)
        inner, end, gap, edge = x0 + px(9), x1 - px(9), px(self.gap), px(5 if self.tight < 3 else 3)
        self.wider = self._more(px(14), len(part["kinds"]) + len(part["uniques"])) if len(part["kinds"]) > 1 else 0
        if part["levels"]:
            at = self._levels(x0, x1, at, part["levels"]) + gap
        kinds, single = part["kinds"], len(part["kinds"]) == 1
        if kinds:
            top = at
            at += edge
            if single:
                at = self._single(inner, end, at, kinds[0]) + px(3)
                at = self._terms(inner, end, at, part, False) - px(3)
            else:
                at = self._terms(inner, end, at, part, True)
                # A size smaller where that keeps every name on its line.
                size = BODY if all(measure(self, self.face(BODY, "bold"), kind.title)
                                   <= self._kind_columns(inner, end, kind)[-1] for kind in kinds) and any(
                    measure(self, self.face(TITLE, "bold"), kind.title) > self._kind_columns(inner, end, kind)[-1]
                    for kind in kinds) else TITLE
                for number, kind in enumerate(kinds):
                    at = self._kind(inner, end, at + (px(2) if number else 0), kind, self.field, size)
            at = self._field(x0, top, x1, at + edge) + gap
        for kind in part["uniques"]:
            at = self._field(x0, at, x1, self._kind(inner, end, at + edge, kind, self.field) + edge) + gap
        craft = next((kind for kind in kinds if kind.craft), None)
        specs = [self._tick()]
        if self.view["stash"]:
            specs.append(self._copied("copy:tablets", "", part["search_tile"]))
        trade = [kind for kind in (*kinds, *part["uniques"]) if kind.trade]
        if len(trade) > 1:
            specs.append({"label": planner_text("all_trade", language).rstrip(" ↗"), "tag": "trade:all",
                          "act": ("trade_all",), "kind": "main", "trail": "farm_out"})
        elif trade:
            specs.append({"label": planner_text("trade", language).rstrip(" ↗"), "tag": f"trade:{trade[0].index}",
                          "act": ("trade", trade[0].index), "kind": "main", "trail": "farm_out"})
        if craft is not None:
            # Low as cheap as it gets (Fabi, 22.12.2026): the required modifier on a plain tablet.
            at = self.buttons(x0, x1, at, [{"label": self._words("craft"), "tag": "craft", "act": ("craft",),
                                            "lead": "farm_craft", "height": 30, "size": SMALL,
                                            "tile": Tile(self._words("craft"), craft.craft)}], self.card) + gap
        elif part["crafts"]:
            self.spare = self.rem(30) + gap  # what Low has more: the page is as close at every price level
        if self.tight > 0:
            # No room for its own card without scrolling: the check of an own tablet is a round button here.
            specs.insert(-1 if trade else len(specs), {"label": "", "lead": "farm_paste", "tag": "paste",
                                                       "act": ("paste",), "tile": part["own_tile"]})
            at = self._notice(x0, x1, at) if self.view["notice"] else self.buttons(x0, x1, at, specs, self.card)
            return self._ground(width, y, at + px(self.pad))
        bottom = self._ground(width, y, self.buttons(x0, x1, at, specs, self.card) + px(self.pad))
        return self._own(width, bottom + gap, part)

    def _single(self, x0, x1, y, kind):
        """The farm's one kind: its mechanic, how many, what one costs, and every tablet big as in the Map Device."""
        px, tall = self.px, self.rem(self.line)
        font, small, unit = self.face(TITLE, "bold"), self.face(SMALL), self._words("per_tablet")
        middle, x = y + tall / 2, x0
        if kind.mechanic:
            self.picture(mechanic_art(kind.mechanic), x + px(13), middle, px(26))
            x += px(26) + px(7)
        aside = max(measure_money(self, font, price) for price in (*kind.prices, kind.price)) + px(5) \
            + measure(self, small, unit) if kind.price else 0
        mark = px(7) + self.rem(20) if kind.tile is not None else 0
        lines = self.wrap(font, kind.title, x1 - x - mark)
        self.write(x, middle - linespace(self, font) / 2, lines, font, TEXT_LIGHT)
        if mark:
            self.info(x + measure(self, font, lines[-1]) + px(7), middle + (len(lines) - 1) * linespace(self, font),
                      self.field, kind.tile, "farm-tablets-note")
        y += tall + (len(lines) - 1) * linespace(self, font)
        if aside:
            if len(lines) > 1 or x + measure(self, font, kind.title) + mark + px(8) + aside > x1:
                middle = y + tall / 2
                y += tall
            self.create_text(x1, middle, text=unit, anchor="e", fill=self.side, font=small)
            draw_money(self, x1 - measure(self, small, unit) - px(5), middle, kind.price, font, TEXT_LIGHT, anchor="e")
        gap, y = px(7), y + px(4)
        cell = (x1 - x0 - gap * (kind.count - 1)) / kind.count
        size = min(px({ROOMY: 112, 0: 78, 1: 78, 2: 66, 3: 54}[self.tight]), cell - px(8))
        edge = px(5) + self._more(px(14), 2)
        for number in range(kind.count):
            left = x0 + number * (cell + gap)
            self.paint.box(left, y, left + cell, y + size + 2 * edge, px(11), self.field2, over=self.field)
            self.picture(kind.art, left + cell / 2, y + edge + size / 2, size)
        return y + size + 2 * edge + px(1) + self._more(px(8))

    def _own(self, width, y, part):
        """"Eigenes Tablet prüfen": what to do behind the i, the button takes what the game copied."""
        px, title = self.px, self.face(TITLE, "bold")
        paste = {"label": self._words("paste"), "tag": "paste", "act": ("paste",), "height": 29, "size": SMALL}
        x0, x1, wide = px(10), width - px(10), self.button_width(paste, 12)
        lines = self.wrap(title, self._words("own"), x1 - x0 - wide - self.rem(20) - 2 * px(7) - px(4))
        tall = max(self.rem(42), len(lines) * linespace(self, title) + 2 * px(4)) + 2 * px(5) + self._more(px(10))
        middle = y + tall / 2
        if self.view["notice"]:
            self._notice(x0, x1, middle - self.rem(35) / 2)
            return self._ground(width, y, y + tall)
        self.write(x0, middle - len(lines) * linespace(self, title) / 2, lines, title, TEXT_LIGHT)
        self.info(x0 + max(measure(self, title, line) for line in lines) + px(7), middle, self.card, part["own_tile"],
                  "farm-own")
        self.button(x1 - wide, x1, middle - self.rem(29) / 2, paste, self.card)
        return self._ground(width, y, y + tall)

    def _notice(self, x0, x1, y):
        """What the check has to say, for a moment in the place of its button: nothing the game copied. A click on it
        tries again."""
        font = self.face(SMALL, "bold")
        lines = self.wrap(font, self.view["notice"], x1 - x0 - 2 * self.px(11))
        tall = max(self.rem(35), len(lines) * linespace(self, font) + 2 * self.px(4))
        self.paint.box(x0, y, x1, y + tall, tall // 2, LACK, over=self.card, tags=("paste",))
        self.write((x0 + x1) / 2, y + (tall - len(lines) * linespace(self, font)) / 2, lines, font, LACK_TEXT,
                   anchor="n", tags=("paste",))
        self.act("paste", "paste")
        return y + tall

    # Map ------------------------------------------------------------------------------------------------------------
    def _maps(self, width, y, part):
        """Where to play it: certain maps or any, the best first; a click on a map opens its tips."""
        px, roomy = self.px, self.tight == ROOMY
        x0, x1, at = px(10), width - px(10), y + px(self.pad)
        if part["play"]:
            at = self._play_tabs(x0, x1, at) + px(self.gap)
            if self.play_page != "maps":
                draw = self._play_grid if self.play_page == "grid" else self._play_steps
                at = draw(x0, x1, at, part["play"]) + px(self.gap)
                return self._ground(width, y, self.buttons(x0, x1, at, [self._tick(main=True)], self.card)
                                    + px(self.pad))
        title, font = self.face(TITLE, "bold"), self.face(SMALL, "bold")
        lines = self.wrap(title, part["title"], x1 - x0 - px(7) - self.rem(20))
        at = self.write(x0, at + px(2), lines, title, TEXT_LIGHT)
        self.info(x0 + measure(self, title, lines[-1]) + px(7), at - linespace(self, title) / 2, self.card,
                  part["tile"], "farm-maps")
        at = self.labels(x0, x1, at + px(6), part["chips"], self.card) + px(8)
        rows, gap, tall = part["rows"], px(10), max(self.rem(22), linespace(self, font))
        apart, thick = px(6) if roomy else px((7, 7, 5, 3)[self.tight]), px(12 if roomy else 9)
        if roomy:
            # Each map on a field of its own.
            tall += px(8) + self._more(px(22), len(rows))
            x0, x1 = x0 + px(9), x1 - px(8)
        chip = max((self.label_width(Label(row["tag"])) for row in rows if row["tag"]), default=0)
        value = max((measure(self, font, row["value"]) for row in rows), default=0)
        name = max((measure(self, font, row["name"]) for row in rows), default=0)
        fixed = (value + gap if value else 0) + (chip + gap if chip else 0)
        bar = x1 - x0 - fixed - name - gap
        if bar < px(24) or not any(row["share"] for row in rows):
            bar, name = 0, min(name, x1 - x0 - fixed)
        for row in rows:
            tag = f"map:{row['key']}"
            lines = self.wrap(font, row["name"], name)
            high = max(tall, len(lines) * linespace(self, font))
            middle, ground = at + high / 2, self.field if roomy else self.card
            if roomy:
                self.paint.box(x0 - px(9), at, x1 + px(8), at + high, px(11), ground, over=self.card,
                               tags=(tag, "field"))
            else:
                self.paint.box(x0 - px(4), at - px(1), x1 + px(4), at + high + px(1), px(8), ground, over=self.card,
                               tags=(tag, "field"))
            self.write(x0, middle - len(lines) * linespace(self, font) / 2, lines, font, TEXT_LIGHT, tags=(tag,))
            if bar:
                left, groove = x0 + name + gap, self.field3 if roomy else self.field2
                self.paint.box(left, middle - thick / 2, left + bar, middle + thick / 2, thick // 2, groove,
                               over=ground, tags=(tag,))
                if row["share"]:
                    self.paint.box(left, middle - thick / 2, left + max(thick, bar * row["share"]), middle + thick / 2,
                                   thick // 2, MAP_BAR, over=groove, tags=(tag,))
            right = x1 - (chip + gap if chip else 0)
            if row["value"]:
                self.create_text(right - value, middle, text=row["value"], anchor="w", fill=TEXT_LIGHT, font=font,
                                 tags=(tag,))
            if row["tag"]:
                self.label(x1 - chip, middle, Label(row["tag"]), ground,
                           fill=mix_color(self.raw, row["color"], .19),
                           ink=mix_color(TEXT_LIGHT, row["color"], .55), tags=(tag,))
            self.act(tag, "map", row["key"])
            at += high + apart
        x0, x1 = px(10), width - px(10)
        specs = [self._tick(main=True)]
        if rows:
            specs.append({"label": part["tips"], "tag": "tips", "act": ("map", rows[0]["key"]), "trail": "farm_out",
                          "tile": Tile(rows[0]["name"], part["title"])})
        at = self.buttons(x0, x1, at + px(4 if roomy else 1), specs, self.card)
        return self._ground(width, y, at + px(self.pad))


    # The temple ---------------------------------------------------------------------------------------------------
    def _turn_play(self, page):
        self.play_page = page
        self.draw()

    def _turn_grid(self, stage):
        self.play_stage = stage
        self.draw()

    def _play_tabs(self, x0, x1, y):
        """What the step shows: how it is played, the temple as a grid, or the maps for it; the shown one blue."""
        return self._switch(x0, x1, y, self.rem(32 if self.tight < 2 else 28), self.face(BODY, "bold"), [
            (f"play:{name}", play_text(name, self.view["language"]), self.play_page == name,
             lambda name=name: self._turn_play(name)) for name in ("steps", "grid", "maps")])

    def _switch(self, x0, x1, y, tall, font, entries):
        """Fields side by side, [(tag, label, whether it shows, command)], the shown one blue."""
        px, gap = self.px, self.px(self.gap)
        cell = (x1 - x0 - gap * (len(entries) - 1)) / len(entries)
        for number, (tag, label, on, command) in enumerate(entries):
            x = x0 + number * (cell + gap)
            self.paint.box(x, y, x + cell, y + tall, px(11), self.chosen if on else self.field, over=self.card,
                           tags=(tag,))
            self.create_text(round(x + cell / 2), round(y + tall / 2), text=label, font=font,
                             fill=TEXT_LIGHT if on else self.side, tags=(tag,))
            self.click(tag, command)
        return y + tall

    def _play_steps(self, x0, x1, y, play):
        """The steps in order, each with its words and rooms behind it; last what never to do."""
        px, font = self.px, self.face(TITLE if self.tight == ROOMY else BODY, "bold")
        if play["notes"]:
            x, middle = x0, y + self.rem(24) / 2
            for number, (label, words) in enumerate(play["notes"]):
                chip = Label(label)
                wide = self.label_width(chip, height=24)
                if x > x0 and x + wide > x1:
                    x, middle = x0, middle + self.rem(24) + px(4)
                colors = {"fill": LACK, "ink": LACK_TEXT} if number == 0 else {}
                self.label(x, middle, chip, self.card, height=24, **colors)
                self.tile((x, middle - self.rem(12), x + wide, middle + self.rem(12)), f"play-note:{number}",
                          Tile(label, rows=(("text", words),)))
                x += wide + px(6)
            y = middle + self.rem(12) + px(self.gap)
        rows = []
        for number, (title, words, rooms) in enumerate(play["steps"], 1):
            chips = (("chips", tuple(Label(name, art=art, round=False) for name, art in rooms)),) if rooms else ()
            rows.append((str(number), title, Tile(title, rows=(
                *(("text", part) for part in words.split("\n")), *chips))))
        if play["avoid"]:
            title, lines = play["avoid"]
            rows.append(("!", title, Tile(title, rows=tuple(("text", line) for line in lines))))
        apart, disc = px({ROOMY: 4, 0: 3, 1: 3, 2: 2, 3: 1}[self.tight]), self.rem(21 if self.tight < 3 else 19)
        high = self.rem({ROOMY: 31, 0: 29, 1: 29, 2: 26, 3: 22}[self.tight])
        if self.tight == 3 and len(rows) > 10:
            font, high = self.face(STOP, "bold"), self.rem(20)  # the snake's many steps in a low HUD
        if self.tight == ROOMY:
            high += self._more(px(16), len(rows))
        for number, (sign, title, tile) in enumerate(rows):
            tag, lines = f"play-step:{number}", self.wrap(font, title, x1 - x0 - disc - self.rem(20) - px(30))
            tall = max(high, len(lines) * linespace(self, font) + px(2 if self.tight < 3 else 0))
            middle, never = y + tall / 2, sign == "!"
            self.paint.box(x0, y, x1, y + tall, px(11), self.field, over=self.card, tags=(tag,))
            at = x0 + px(6)
            self.paint.disc(at + disc / 2, middle, disc, LACK if never else self.field3, over=self.field, tags=(tag,))
            self.create_text(round(at + disc / 2), round(middle), text=sign, fill=LACK_TEXT if never else TEXT_LIGHT,
                             font=self.face(SMALL, "bold"), tags=(tag,))
            self.write(at + disc + px(9), middle - len(lines) * linespace(self, font) / 2, lines, font, TEXT_LIGHT,
                       tags=(tag,))
            self.info(x1 - px(6) - self.rem(20), middle, self.field, size=20 if self.tight < 3 else 18, tags=(tag,))
            self.tile((x0, y, x1, y + tall), f"play-step:{number}", tile)
            y += tall + apart
        return y - apart

    def _play_grid(self, x0, x1, y, play):
        """The temple as on its console; what a tile is stands behind it."""
        px, grid, more = self.px, play["grid"], 0
        if play["grids"]:
            tall, stage = self.rem({ROOMY: 28, 0: 26, 1: 26, 2: 24, 3: 22}[self.tight]), self.play_stage
            grid = play["grids"][stage][1]
            y = self._switch(x0, x1 - self.rem(30), y, tall, self.face(SMALL, "bold"), [
                (f"grid:{number}", label, number == stage % len(play["grids"]),
                 lambda number=number: self._turn_grid(number)) for number, (label, _grid) in enumerate(play["grids"])])
            more = tall + px(self.gap)
            y += px(self.gap)
        rows = grid_rows(grid)
        # The names below take their room from a grid that is plain anyway.
        side = px({ROOMY: 300, 0: 290, 1: 270, 2: 250, 3: 190 if grid["legend"] else 226}[self.tight]) / rows
        side = min(x1 - x0 - 2 * self.rem(26), side)
        if self.tight == ROOMY:
            side = min(x1 - x0 - 2 * self.rem(26), side + self._more(px(110)) / rows)
        if more and self.tight != ROOMY:
            side -= more  # the grid gives the switch its room
        left = (x0 + x1 - side) / 2
        self.info(x1 - self.rem(20), y - more + self.rem(12 if more else 10), self.card,
                  Tile(play_text("grid", self.view["language"]), rows=(("text", grid["note"]), ("text", play["source"]))),
                  "play-grid")
        y = draw_grid(self, left, y, side, grid, self.raw, sign=lambda name, x, at, size: self.sign(
            name, x, at, size, TEXT_LIGHT), tile=lambda box, key, cell: self.tile(box, key, Tile(
                cell["title"], art=cell["art"], rows=tuple(("text", line) for line in cell["lines"]))))
        if grid["legend"]:
            # The guard rooms have no picture of their own: the grid shows them as a dot.
            y = self.labels(x0, x1, y + px(self.gap), [
                Label(name if art else f"•  {name}", art=art, round=False) for name, art, kind in grid["legend"]
                if kind not in PATHS], self.card)
        return y


class OwnTablets(StepCanvas):
    """The own tablets below the Tablets step (poe2_farm_page.own_view), each on a card: what it is, whether it fits
    the farm, what it is worth and its modifiers whole, with chips for what the farm wants and the market seeks."""

    def __init__(self, parent, **values):
        super().__init__(parent, **values)
        self.tablets = ()

    def show(self, tablets):
        self.tablets = tablets
        self.draw()

    def render(self, width):
        self.tips, self.surfaces = [], []
        self.read_zoom()
        y, gap = 0, self.px(6)
        for tablet in self.tablets:
            bottom = self._tablet(width, y, tablet)
            self.surface(0, y, width, bottom, tags=("ground",))
            y = bottom + gap
        self.tag_lower("field")
        self.tag_lower("ground")
        return max(1, y - gap)

    def _tablet(self, width, y, tablet):
        px = self.px
        x0, x1, top, icon = px(10), width - px(10), y + px(9), px(42)
        title, font = self.face(TITLE, "bold"), self.face(SMALL)
        left = x0 + icon + px(9)
        at = self.write(left, top, self.wrap(title, tablet["title"], x1 - left), title, TEXT_LIGHT)
        at = self.labels(left, x1, at + px(3), [Label(words) for words in tablet["kind"]], self.card)
        self.picture(tablet["art"], x0 + icon / 2, top + icon / 2, icon)
        at = max(at, top + icon) + px(8)
        # The verdict: fits, what it is worth, what GGG says.
        fits = tablet["fits"]
        fill, ink = {"ok": (DONE, DONE_TEXT), "missing": (LACK, LACK_TEXT)}.get(fits, (None, None))
        at = self.labels(x0, x1, at, [Label(tablet["verdict"])], self.card, fill=fill, ink=ink) + px(5)
        at = self.labels(x0, x1, at, tablet["worth"], self.card) + px(8) if tablet["worth"] else at + px(3)
        for line, chips, lacking in tablet["mods"]:
            wide = sum(self.label_width(chip) for chip in chips) + px(5) * max(0, len(chips) - 1)
            room = x1 - x0 - 2 * px(10)
            lines = self.wrap(font, line, room)
            # The chips beside a short line, else below it at the right.
            beside = len(lines) == 1 and measure_money(self, font, lines[0]) + px(8) + wide <= room
            words = len(lines) * linespace(self, font)
            tall = max(words, self.rem(22)) + 2 * px(6) if beside or not chips else \
                words + px(4) + self.rem(22) + 2 * px(6)
            self.paint.box(x0, at, x1, at + tall, px(11), self.field, over=self.card, tags=("field",))
            if beside or not chips:
                self.write(x0 + px(10), at + (tall - words) / 2, lines, font, TEXT_LIGHT)
                middle = at + tall / 2
            else:
                self.write(x0 + px(10), at + px(6), lines, font, TEXT_LIGHT)
                middle = at + tall - px(6) - self.rem(22) / 2
            x = x1 - px(10) - wide
            for chip in chips:
                look = {"fill": LACK, "ink": LACK_TEXT} if lacking else \
                    {"fill": WISH_FILL, "ink": WISH_TEXT} if chip.text == tablet["must"] else {}
                x = self.label(x, middle, chip, self.field, **look) + px(5)
            at += tall + px(5)
        at = self.buttons(x0, x1, at + px(3), [
            {"label": words, "tag": f"{act}:{tablet['index']}", "act": (act, tablet["index"]), "tile": tile,
             "height": 32, "size": SMALL} for act, words, tile in tablet["actions"]], self.card)
        return at + px(9)
