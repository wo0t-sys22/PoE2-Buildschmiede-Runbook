"""The way back into the campaign for ticks one forgot (Fabi, 23.12.2026: standing at the Halani Gates while the HUD
still sent him to Mawdun Quarry): what has to be ticked for the focus step to be one of the area one stands in.

STORY names the main steps of each act in order. Permanent bonuses and optional steps are not in it: whether one took
them cannot be told from the place, so they stay open.
"""

from __future__ import annotations

from dataclasses import dataclass

import poe2_focus_act2 as act2
import poe2_focus_act3 as act3
import poe2_focus_act4 as act4
import poe2_focus_route as act1
from poe2_focus_route import FocusView, focus_view, focus_zone_key

STORY = (
    (act1.act_one_focus_area, (
        act1.FIRST_GEM, act1.FIRST_RUNE, act1.FIRST_TWO_RUNES, act1.THIRD_RUNE, act1.RENLY_SPIKES, act1.SPIKES_USED,
        act1.UNA_QUEST, "boss:asinia", "boss:draven", act1.LACHLANN, act1.LACHLANN_RING, act1.HUNTING_EXIT,
        act1.EXECUTIONER, act1.GEONOR)),
    (lambda zone: zone in act2.ACT_TWO_ZONES, (
        act2.RATHBREAKER, act2.ZARKA_WELCOME, act2.CARAVAN_INTRO, act2.BLOCKED_GATE, act2.RUDJA, act2.RISU_RESCUE,
        act2.RISU_HAND_IN, act2.ASALA_LEVERS, act2.JAMANRA_RISEN, act2.HORN_QUEST, act2.TUSKS, act2.WATER, act2.RUBY,
        act2.INGREDIENTS, act2.HORN, act2.TOR_GUL, act2.DREADNOUGHT_UNLOCK, act2.JAMANRA, act2.ARENA_ASALA,
        act2.ACT_THREE_UNLOCK)),
    (lambda zone: zone in act3.ACT_THREE_ZONES or zone == "ziggurat encampment", (
        "route:a3-town", "route:a3-machinarium", "run:a3-sanctum-generators", "boss:zicoatl", act3.CORE_TAKEN,
        act3.CORE_PLACED, act3.MATLAN_LEVER, "run:a3-town-drowned", "boss:queen-filth", act3.IDOL_TAKEN,
        act3.IDOL_TURNED_IN, "boss:ketzuli", act3.ALVA_AT_KOPEC, act3.GATEWAY, "boss:viper", "boss:doryani",
        act3.DORYANI_DIALOGUE, act3.TOWN_FINALE.check)),
    (lambda zone: zone in act4.ACT_FOUR_ZONES, (
        act4.BOAT_CHARTER, act4.HARTLIN, act4.VERISIUM_SPIKES, act4.OMNIPHOBIA, act4.TORVIAN, act4.FORGE,
        act4.TAVAKAI, act4.SAIL_TO_ORIATH)),
)


@dataclass(frozen=True)
class CatchUp:
    checks: tuple  # what gets ticked, in the story's order
    view: FocusView  # the step one goes on with


def catch_up(zone, checked, language, visited=()):
    """The next main step that belongs to this very area and what lies before it, None where nothing is to skip: no
    such step, or one the button "Erledigt" leads to anyway."""
    key = focus_zone_key(zone)
    story = next((checks for belongs, checks in STORY if belongs(key)), ())
    now = focus_view(zone, checked, language, visited) if story else None
    if now is None:
        return None
    done = focus_view(zone, {**checked, now.check_id: True}, language, visited) if now.check_id else None
    trial, added = dict(checked), []
    for ident in story:
        if checked.get(ident):
            continue
        trial[ident] = True
        added.append(ident)
        view = focus_view(zone, trial, language, visited)
        if view is None:
            return None
        if (view.check_id in story and not view.next_zone
                and view.current not in (now.current, done.current if done else "")):
            return CatchUp(tuple(added), view)
    return None
