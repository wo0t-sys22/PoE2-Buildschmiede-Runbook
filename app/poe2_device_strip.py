"""What the Map Device holds for the shown Atlas goal, for the Atlas planner and the HUD's Farm tab: the slots with
their tablets (the fourth one only for City maps), what they cost, the stash search, the trade link and the way on.

A tablet's card names its modifiers in the game's blue, the ones that count for the goal marked when not all of them
do, one line why, what it costs and, only when something does not work, what is missing (slot_content).

With a farming strategy chosen in the Atlas planner its Tablets pillar decides what the slots carry, which modifiers
count (★) and what the tablets cost, as on the planner's Tablets board (device_setup); else the goal's tablet plan.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from types import SimpleNamespace

from poe2_atlas_looks import ICON_LIGHT, STATUS_COLORS
from poe2_atlas_tree import GOAL_BY_KEY
from poe2_language import display_label
from poe2_tablet_market import tablets_today
from poe2_tablets import (CITY_PENALTY, RARE_NODES, REGULAR_SLOTS, base_name, base_value, market_value, mod_lines,
                          mods_of, needs_rare, own_stars, price_label, sought_after, stash_search, summary, tablet_art,
                          text as tablet_text, tree_nodes)

TEXT = {
    "copy": ("⧉ Suche kopieren", "⧉ Suche kopieren", "⧉ Copy search"),
    "copied": ("✓ Kopiert", "✓ Kopiert", "✓ Copied"),
    "trade": ("Trade ↗", "Trade ↗", "Trade ↗"),
    "device": ("Farm ↗", "Farm ↗", "Farm ↗"),  # the HUD's Farm tab with the tablets (it replaced the Device tab)
    "planner": ("Planer ↗", "Planer ↗", "Planner ↗"),
    "own": ("eigene", "eigene", "own"),
    "prefix": ("Präfix", "Prefix", "Prefix"),
    "suffix": ("Suffix", "Suffix", "Suffix"),
    "sought": ("begehrt", "begehrt", "sought"),
    # All the tablets together; they last ten maps (Fabi, 22.12.2026: "über 1 Div oder sind damit alle 3 Tablets
    # gemeint?").
    "cost": ("≈ {value} für alle Plätze · reichen {uses} Maps", "≈ {value} für alle Slots · reichen {uses} Maps",
             "≈ {value} for all slots · last {uses} maps"),
    # The strategy's unique has no price here and lasts a single map, so no "last ten maps".
    "cost_unique": ("≈ {value} + Unique", "≈ {value} + Unique", "≈ {value} + unique"),
    "slot_cost": ("ab ≈ {value}", "ab ≈ {value}", "from ≈ {value}"),
    # A slot of the chosen strategy: the price of its tablet at the price level, as in the planner and on the Farm card.
    "tablet_cost": ("≈ {value} je Tafel", "≈ {value} je Tablet", "≈ {value} per tablet"),
    "why_all": ("Alle Mods zählen für dein Ziel {goal}.", "Alle Mods zählen für dein Ziel {goal}.",
                "Every modifier counts for your goal {goal}."),
    "why_some": ("★ {count} von {total} Mods zählen für dein Ziel {goal}.",
                 "★ {count} von {total} Mods zählen für dein Ziel {goal}.",
                 "★ {count} of {total} modifiers count for your goal {goal}."),
    "spare": ("Kein Platz mehr auf den Tafeln: {mod}", "Kein Platz mehr auf den Tablets: {mod}",
              "No room left on the tablets: {mod}"),
    "rare_blocked": ("Muss selten sein, dein Atlasbaum erlaubt aber noch keine seltenen Tafeln (dafür {node}).",
                     "Muss Rare sein, dein Atlas Tree erlaubt aber noch keine Rare Tablets (dafür {node}).",
                     "Must be rare, but your Atlas tree allows no rare tablets yet (needs {node})."),
}



def text(key, language, **values):
    if key in TEXT:
        return display_label(TEXT[key], language).format(**values)
    return tablet_text(key, language, **values)


@dataclass(frozen=True)
class DeviceView:
    title: str
    slots: tuple  # (number, art, selected, own, active): active is False for the City slot while it is off
    summary: str
    note: str
    chips: tuple  # (key, label, colour)
    heading: str = ""  # the open slot
    rows: tuple = ()  # (starred, side, line, sought)
    warning: str = ""


def slot_cost(slot, data=None):
    """What the slot's tablet costs at least: the cheapest tablets with one of its own stars, else the plain base."""
    data = data or tablets_today()
    values = [value for mod in own_stars(slot, data) if (value := market_value(mod, data)) is not None]
    return min(values) if values else base_value(slot.base, data)


def strategy_slots(state, data=None):
    """The Tablets pillar of the strategy chosen in the planner (AtlasTreeState.strategy), numbered as
    AtlasTreeState.choose_strategy puts it into the device: (entry, {number: (index, base, stars, counting, value)}).
    index is the pillar's slot, base its tablet's base, stars its mods (poe2_farming_strategies.tablet_mods; none for
    a unique), counting its mods and extras, value what one such tablet costs at the player's price level, as on the
    planner's Tablets board and the Farm card (tablet_prices). (None, {}) without a strategy."""
    ident = getattr(state, "strategy", "")
    if not ident:
        return None, {}
    from poe2_farming_strategies import (UNIQUE_PREFIX, chosen_level, load_strategies, strategy, tablet_mods,
                                         tablet_prices)
    entry = strategy(load_strategies(), ident)
    if entry is None:
        return None, {}
    data = data or tablets_today()
    part = entry["pillars"]["tablets"]
    level = chosen_level(entry, getattr(state, "price_levels", {}).get(ident), data)
    found, number = {}, 0
    for index, (slot, (base, count, mods, extra), price) in enumerate(
            zip(part.get("slots", ()), tablet_mods(part), tablet_prices(part, level, data)["slots"])):
        value = price["each"]
        stars = () if base.startswith(UNIQUE_PREFIX) else tuple(mod for mod in mods if mod in data["mods"])
        counting = frozenset(mod for mod in (*stars, *extra) if mod in data["mods"])
        for _ in range(count):
            number += 1
            if number <= REGULAR_SLOTS + 1:
                found[number] = (index, slot.get("tablet") or base, stars, counting, value)
    return entry, found


def device_setup(state, data=None):
    """What the device holds: filled [(Slot, own tablet or None)], stars {number: the modifiers that count (★)}, costs
    {number: what a planned slot's tablet costs, None while unknown}, picks {number: the strategy's slot index} and
    entry, the chosen strategy or None. A slot that still holds the strategy's base (any base for its "any tablet")
    takes the strategy's mods that roll on it, its extras count too and it costs what the planner says
    (strategy_slots); the other slots keep the goal's tablet plan (state.device_plan, slot_cost)."""
    data = data or tablets_today()
    filled = state.device_slots()
    plan = state.device_plan()
    planned = frozenset(plan.stars) if plan is not None else frozenset()
    stars = {slot.number: planned for slot, _own in filled}
    costs = {slot.number: slot_cost(slot, data) for slot, own in filled if own is None}
    entry, chosen = strategy_slots(state, data)
    picks = {}
    if chosen:
        from poe2_farming_strategies import ANY_TABLET
        result = []
        for slot, own in filled:
            mine = chosen.get(slot.number)
            if mine is not None and (own is not None or mine[1] in (slot.base, ANY_TABLET)):
                index, _base, mods, counting, value = mine
                rolls = set(mods_of(slot.base, data))
                slot = replace(slot, stars=tuple(mod for mod in mods if mod in rolls), spare=())
                stars[slot.number] = frozenset(mod for mod in counting if mod in rolls)
                picks[slot.number] = index
                if own is None:
                    costs[slot.number] = value
            result.append((slot, own))
        filled = result
    return SimpleNamespace(filled=filled, stars=stars, costs=costs, picks=picks, entry=entry)


def strategy_unique(setup, number):
    """The strategy's unique tablet in the slot (its slot of the Tablets pillar), else None."""
    from poe2_farming_strategies import UNIQUE_PREFIX
    if setup.entry is None or number not in setup.picks:
        return None
    slot = setup.entry["pillars"]["tablets"]["slots"][setup.picks[number]]
    return slot if slot["base"].startswith(UNIQUE_PREFIX) else None


def _uses_text(setup, slot, own, language, data):
    """How many maps the slot's tablet lasts, "10 Nutzungen": an own one what it says, else ten; the strategy's unique
    (Unforeseen Consequences) a single one."""
    uses = data.get("uses", 10)
    if own is not None and own.uses is not None:
        uses = own.uses
    elif own is None and strategy_unique(setup, slot.number) is not None:
        uses = 1
    return text("one_use" if uses == 1 else "uses", language, uses=uses)


def _strategy_setup(state, setup=None):
    """The device's setup where a strategy may put its unique into a slot: the given one, else device_setup; None
    without a chosen strategy (strategy_slots), where every slot keeps the goal's tablet and nothing needs the
    device's slots."""
    if setup is not None:
        return setup
    return device_setup(state) if getattr(state, "strategy", "") else None


def device_view(state, language, *, extra=(), copied=False, suggestion=True):
    """What the strip shows for the state's goal; None while there is no plan (the bare Atlas tree). The HUD shows
    the plan as what is set, not as a suggestion (suggestion=False, Fabi 18.12.2026)."""
    data = tablets_today()
    setup = device_setup(state, data)
    filled, costs = setup.filled, setup.costs
    goal = state.device_goal()
    if not filled or goal is None:
        return None
    title = " · ".join((tablet_text("device", language), display_label(goal.labels, language))
                       + ((tablet_text("suggestion", language),) if suggestion else ()))
    slots = [(slot.number, tablet_art(slot.base, data), slot.number == state.device_slot, own is not None, True)
             for slot, own in filled]
    if not state.device_city:
        slots.append((len(slots) + 1, None, False, False, False))
    planned = [slot.number for slot, own in filled if own is None]
    known = [costs[number] for number in planned if costs.get(number) is not None]
    unknown = [number for number in planned if costs.get(number) is None]
    line = summary([slot for slot, _ in filled], language, data)
    if planned and not unknown:
        line += "  ·  " + text("cost", language, value=price_label(sum(known), data, language),
                               uses=data.get("uses", 10))
    elif known and all(strategy_unique(setup, slot) is not None for slot in unknown):
        # The planner's sum: what the market knows, the strategy's unique beside it (market_unique).
        line += "  ·  " + text("cost_unique", language, value=price_label(sum(known), data, language))
    taken, wanted = tree_nodes(state.mine, state.device_city)
    complete = len(taken) == len(wanted)
    chips = [("nodes", text("nodes", language, count=f"{len(taken)}/{len(wanted)}") + (" ✓" if complete else ""),
              STATUS_COLORS["ok" if complete else "change"]),
             ("copy", text("copied" if copied else "copy", language), ICON_LIGHT),
             *(() if data.get("unpriced") else (("trade", text("trade", language), "#96cfc1"),)), *extra]
    view = DeviceView(title, tuple(slots), line, text("fourth", language, penalty=CITY_PENALTY), tuple(chips))
    chosen = next(((slot, own) for slot, own in filled if slot.number == state.device_slot), None)
    if chosen is None:
        return view
    slot, own = chosen
    stars = setup.stars.get(slot.number, frozenset())
    mods = own.mods if own is not None else slot.stars
    rows = tuple((mod in stars, text(data["mods"][mod]["side"], language), " · ".join(mod_lines(mod, language, data)),
                  sought_after(mod, data)) for mod in mods)
    uses = _uses_text(setup, slot, own, language, data)
    cost = costs.get(slot.number) if own is None else None
    name = _slot_name(setup, slot, own, own is not None and own.rarity == "rare", language, data)
    parts = (text("slot", language, number=slot.number), name, uses,
             text("own", language) if own is not None else
             text("tablet_cost" if slot.number in setup.picks else "slot_cost", language,
                  value=price_label(cost, data, language)) if cost is not None else "")
    heading = " · ".join(part for part in parts if part)
    warning = rare_warning(state, slot, own, language, data)
    return DeviceView(view.title, view.slots, view.summary, view.note, view.chips, heading, rows, warning)


def _slot_name(setup, slot, own, rare, language, data):
    """An own rare tablet by its name, the strategy's unique by its own, else the base."""
    if own is not None and own.name and rare:
        return own.name
    unique = strategy_unique(setup, slot.number) if own is None else None
    if unique is not None:
        from poe2_farming_strategies import slot_name
        return slot_name(unique, language, data)
    return base_name(slot.base, language, data)


def slot_search(state, slot, language, setup=None):
    """The stash search for a slot's tablet: the strategy's unique by its name, else its base and stars."""
    from poe2_farming_strategies import game_language, slot_name
    setup = _strategy_setup(state, setup)
    unique = strategy_unique(setup, slot.number) if setup is not None else None
    if unique is not None:
        return f'"{slot_name(unique, game_language(language)).lower()}"'
    return stash_search(slot, language)


def slot_trade(state, slot, setup=None):
    """GGG's trade query for a slot's tablet: the strategy's unique by its name (as the planner's Trade), else the
    base with one of its stars."""
    from poe2_tablets import trade_payload
    setup = _strategy_setup(state, setup)
    if setup is not None and strategy_unique(setup, slot.number) is not None:
        from poe2_farming_strategies import tablet_trade
        return tablet_trade(setup.entry["pillars"]["tablets"], setup.picks[slot.number])
    return trade_payload(slot)


def rare_warning(state, slot, own, language, data=None):
    """Why the slot needs a rare tablet and whether the own tree allows one; "" when a magic one does."""
    data = data or tablets_today()
    if own is not None or not needs_rare(slot, data):
        return ""
    allowed = next((node for node in RARE_NODES if node in state.mine.nodes), None)
    names = [state.tree.name(node, language) for node in ((allowed,) if allowed else RARE_NODES)]
    key = "rare_ok" if allowed else "rare_missing"
    return tablet_text("rare", language) + " " + tablet_text(key, language, node=" / ".join(names))


def rare_blocked(state, slot, own, language, data=None):
    """What is missing when the slot needs a rare tablet the own tree does not allow yet; "" when it works."""
    data = data or tablets_today()
    if own is not None or not needs_rare(slot, data) or any(node in state.mine.nodes for node in RARE_NODES):
        return ""
    return text("rare_blocked", language, node=" / ".join(state.tree.name(node, language) for node in RARE_NODES))


def _slot_facts(state, slot_number, language, data):
    """What the game card and our description of a slot's tablet share; None for an empty slot."""
    setup = device_setup(state, data)
    found = next(((slot, own) for slot, own in setup.filled if slot.number == slot_number), None)
    if found is None:
        return None
    slot, own = found
    stars = setup.stars.get(slot.number, frozenset())
    mods = own.mods if own is not None else slot.stars
    counting = [mod in stars for mod in mods]
    every = all(counting)
    uses = _uses_text(setup, slot, own, language, data)
    unique = strategy_unique(setup, slot.number) if own is None else None
    rare = own.rarity == "rare" if own is not None else unique is None and needs_rare(slot, data)
    # The strategy's slots count for the strategy, the others for the goal.
    goal = state.device_goal()
    if slot.number in setup.picks:
        from poe2_farming_strategies import text as data_text
        aim = data_text(setup.entry["title"], language)
    else:
        aim = display_label(goal.labels, language) if goal is not None else ""
    why = text("why_all" if every else "why_some", language, goal=aim, count=sum(counting),
               total=len(mods)) if aim and any(counting) else ""
    return SimpleNamespace(
        slot=slot, own=own, mods=mods, rare=rare, unique=unique is not None, why=why,
        # A ★ only on those that count for the goal when not all of them do (Fabi, 18.12.2026: "nicht alles gelb").
        starred=[marked and not every for marked in counting],
        name=_slot_name(setup, slot, own, rare, language, data),
        subtitle=" · ".join(part for part in (text("slot", language, number=slot.number), uses,
                                              text("own", language) if own is not None else "") if part),
        cost=setup.costs.get(slot.number) if own is None else None,
        cost_key="tablet_cost" if slot.number in setup.picks else "slot_cost")


def slot_card(state, slot_number, language):
    """The game card of a slot's tablet for the hover (Fabi, 18.12.2026: "nicht alles gelb", less text): its
    modifiers in the game's blue, a ★ only on those that count for the goal when not all of them do, one line why,
    what it costs and, in red, only what does not work. None for an empty slot."""
    from poe2_atlas_tree_view import AtlasCard
    data = tablets_today()
    facts = _slot_facts(state, slot_number, language, data)
    if facts is None:
        return None
    lines = [(("★ " if starred else "") + " · ".join(mod_lines(mod, language, data)), "mod")
             for mod, starred in zip(facts.mods, facts.starred)]
    notes = [(facts.why, "plain")] if facts.why else []
    if facts.cost is not None:
        notes.append((text(facts.cost_key, language, value=price_label(facts.cost, data, language)), "status"))
    if blocked := rare_blocked(state, facts.slot, facts.own, language, data):
        notes.append((blocked, "danger"))
    return AtlasCard("unique" if facts.unique else "rare" if facts.rare else "magic", facts.name, facts.subtitle, tablet_art(facts.slot.base, data),
                     "", tuple(lines), tuple(notes))


def slot_content(state, slot_number, language):
    """Our description of a slot's tablet for the card under the Map Device page's strip (Fabi, 18.12.2026: the
    hover shows the game card, a click our description, as the node card of the Atlas tree): name, slot and uses, every
    modifier with the side it rolls on, ★ as on the game card, why, what it costs and whether the own tree allows the
    rare tablet it needs. None for an empty slot."""
    data = tablets_today()
    facts = _slot_facts(state, slot_number, language, data)
    if facts is None:
        return None
    rows = tuple((starred, text(data["mods"][mod]["side"], language), " · ".join(mod_lines(mod, language, data)))
                 for mod, starred in zip(facts.mods, facts.starred))
    notes = [(facts.why, "plain")] if facts.why else []
    if facts.cost is not None:
        notes.append((text(facts.cost_key, language, value=price_label(facts.cost, data, language)), "status"))
    if warning := rare_warning(state, facts.slot, facts.own, language, data):
        blocked = rare_blocked(state, facts.slot, facts.own, language, data)
        notes.append((warning, "danger" if blocked else "status"))
    # Stars no tablet has room for (Slot.spare) as alternatives, for the planned tablet only.
    for mod in facts.slot.spare if facts.own is None else ():
        notes.append((text("spare", language, mod=" · ".join(mod_lines(mod, language, data))), "status"))
    return {"slot": facts.slot.number, "name": facts.name, "subtitle": facts.subtitle,
            "icon": tablet_art(facts.slot.base, data), "rows": rows, "notes": tuple(notes)}


def trade_league(app):
    """The league of the item check's trade searches, else the first trade league the Runbook knows."""
    from poe2_item_actions import OFFLINE_TRADE_LEAGUES, trade_league_name
    prefs = getattr(app, "prefs", None) or {}
    return trade_league_name(prefs.get("item_trade_league")) or OFFLINE_TRADE_LEAGUES[0]


class DeviceActions:
    """What a click in the strip does; the same in the planner and on the HUD pages.

    changed(kind) stores the state, tells the other views and shows it again; redraw() draws only the strip."""

    def __init__(self, state, widget, *, app, changed, redraw, links=(), language=None):
        self.state, self.widget, self.app = state, widget, app
        # The client's language decides the stash search: the view's language, else the app's.
        self.language = language or (lambda: getattr(app, "language", "de"))
        self.changed, self.redraw = changed, redraw
        self.links = dict(links)  # chip key -> command, such as "device" or "planner"
        self.copied = False
        self.copy_job = None

    def slot(self, number):
        self.state.device_slot = None if self.state.device_slot == number else number
        self.changed("device")

    def city(self):
        self.state.device_city = not self.state.device_city
        if not self.state.device_city and (self.state.device_slot or 0) > 3:
            self.state.device_slot = None
        self.changed("device")

    def chosen(self):
        filled = device_setup(self.state).filled
        return next((slot for slot, _ in filled if slot.number == self.state.device_slot),
                    filled[0][0] if filled else None)

    def chip(self, key):
        state = self.state
        if key == "nodes":
            from poe2_tablets import CITY_NODE, TABLET_NODES
            wanted = (*TABLET_NODES, *((CITY_NODE,) if state.device_city else ()))
            command = self.links.get("highlight")
            if command:
                command(wanted)
            return
        slot = self.chosen()
        if key == "copy" and slot is not None:
            language = self.language()
            try:
                self.widget.clipboard_clear()
                self.widget.clipboard_append(slot_search(self.state, slot, language))
            except Exception:  # noqa: BLE001 - a busy clipboard is no error worth more than no feedback
                return
            self.copied = True
            if self.copy_job is not None:
                self.widget.after_cancel(self.copy_job)
            self.copy_job = self.widget.after(1600, self._copy_done)
            self.redraw()
        elif key == "trade" and slot is not None:
            import webbrowser
            from poe2_item_actions import market_trade_url
            from poe2_trade_site import trade_site_url
            payload = slot_trade(self.state, slot)
            webbrowser.open(trade_site_url(market_trade_url(trade_league(self.app), payload), self.app))
        elif key in self.links:
            self.links[key]()

    def _copy_done(self):
        self.copy_job = None
        self.copied = False
        if self.widget.winfo_exists():
            self.redraw()
