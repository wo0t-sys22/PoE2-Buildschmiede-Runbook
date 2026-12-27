"""The drawn signs of the campaign's way, one per kind of station (poe2_campaign_way.STATION_ICONS).

Line signs in a 24 unit box like every symbol of the HUD (poe2_hud_icons), so they stay sharp at any size; Waypoint,
altar and signpost follow the draft Fabi chose (L286, 22.12.2026).
"""

from poe2_hud_icons import SHAPES, circle, svg_path

WAY_SIGNS = {
    "waypoint": svg_path("M12 2.6L17 9L12 18L7 9ZM4 21.4H20"),
    "checkpoint": svg_path("M6 21.4V3M6 4H18L15 8L18 12H6"),
    "town": svg_path("M3 11L12 3L21 11V21H15V15H9V21H3Z"),
    # A signpost with an arm to each side.
    "exit": svg_path("M12 21.4V3.4M12 5.6H18.8L21.2 8.1L18.8 10.6H12M12 12.2H5.2L2.8 14.7L5.2 17.2H12"),
    "portal": svg_path("M12 2.8A6.6 9.2 0 1 0 12 21.2A6.6 9.2 0 1 0 12 2.8M12 7.6A3 4.4 0 1 0 12 16.4A3 4.4 0 1 0 12 7.6"),
    "npc": (*circle(12, 7.6, 4), *svg_path("M4.4 20.8C4.4 16 7.6 14 12 14C16.4 14 19.6 16 19.6 20.8")),
    "boss": SHAPES["boss"],
    # Two crossed blades.
    "fight": svg_path("M4 3.6L16.6 16.2M20 3.6L7.4 16.2M13.4 19.4L19.4 13.4M10.6 19.4L4.6 13.4M17.6 17.6L20.8 20.8"
                      "M6.4 17.6L3.2 20.8"),
    "quest_item": svg_path("M8.4 8V6.6A3.6 3.6 0 0 1 15.6 6.6V8M5 8H19L20.6 20.8H3.4ZM9.4 12.4H14.6"),
    "altar": svg_path("M4 20.6H20M6 20.6V13.4H18V20.6M9 13.4V8.4H15V13.4M12 8.4V4"),
    "lever": (*circle(17.6, 5, 2), *svg_path("M4.6 20.8H19.4M7.6 20.8V16.6H16.4V20.8M11.6 16.6L16.4 6.8")),
    "chest": svg_path("M4 11C4 7.4 5.6 5 8.4 5H15.6C18.4 5 20 7.4 20 11V19.8H4ZM4 11.4H20M10.2 11.4V15H13.8V11.4"),
    "map": svg_path("M3.4 6L9 3.8L15 6.2L20.6 4V18L15 20.2L9 17.8L3.4 20ZM9 3.8V17.8M15 6.2V20.2"),
    "passive_point": SHAPES["passive"],
    "spirit": svg_path("M12 2.8C15.8 7.4 18.2 10.6 18.2 14.4A6.2 6.2 0 0 1 5.8 14.4C5.8 10.6 8.2 7.4 12 2.8"
                       "M12 11.4C13.8 13.4 14.6 14.4 14.6 15.8A2.6 2.6 0 0 1 9.4 15.8"),
    "bonus": (*circle(12, 12, 9), *svg_path("M12 7.6V16.4M7.6 12H16.4")),
    "ascendancy": svg_path("M12 3.4L15.4 9.6L21 7.2L18.6 17H5.4L3 7.2L8.6 9.6ZM6 20.6H18"),
    # An anvil.
    "crafting": svg_path("M3.4 7.6H8V6H20.6C20.4 9.6 17.6 11.6 14.4 11.8V15.4L17 18.4V20.4H7.4V18.4L10 15.4V11.8"
                         "C6.4 11.4 4 10.2 3.4 7.6"),
}
SHAPES.update({f"way_{name}": shape for name, shape in WAY_SIGNS.items()})
SHAPES["info"] = (*circle(12, 12, 9), *svg_path("M12 11V16.6M12 7.4V7.6"))


def way_sign(name):
    """The symbol name for a kind of station; any other symbol of the HUD stays itself."""
    return f"way_{name}" if name in WAY_SIGNS else name if name in SHAPES else "quest"
