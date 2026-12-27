"""The drawn signs of the boss guide: what the boss does and what you do, named as in poe2_boss_short.

Line signs in a 24 unit box like every symbol of the HUD (poe2_hud_icons), so they stay sharp at any size; the first
three and "sideways" and "flank" are taken 1:1 from the draft Fabi chose (L286).
"""

from poe2_hud_icons import SHAPES, circle, svg_path
from poe2_mod_icons import sign_icon

ATTACK_INK, ANSWER_INK = "#f0a08f", "#9be0a8"

ATTACK_SIGNS = {
    "charge": svg_path("M3 7H12M3 12H16M3 17H12M14 6L20 12L14 18"),
    "strike": svg_path("M5 19L16 8M13 5L19 11M3 21L6 18"),
    "wave": svg_path("M12 20V9M7 17C5 13 5 9 7 6M17 17C19 13 19 9 17 6M3.5 19C1.5 14 1.5 8 3.5 4"
                     "M20.5 19C22.5 14 22.5 8 20.5 4"),
    # Straight down onto the ground, which breaks.
    "slam": svg_path("M12 3V13.5M7.2 9L12 13.8L16.8 9M3 18H21M8 18L6.4 21.4M16 18L17.6 21.4"),
    "leap": svg_path("M3.5 17C5 7.5 14 4.5 18 13.4M18.9 7.6L18.2 13.8L12.4 12M3 21H21"),
    "projectile": (*circle(17, 7, 3.6), *svg_path("M12.6 11.4L4 20M10.8 6.6L3.4 14M17.4 13.2L10 20.6")),
    "beam": (*circle(5, 12, 2.6), *svg_path("M10.4 12H21.5M10 8.6L20.6 4.4M10 15.4L20.6 19.6")),
    "ground": svg_path("M3 15.4A9 5 0 1 0 21 15.4A9 5 0 1 0 3 15.4M8 15.4A4 2.1 0 1 0 16 15.4A4 2.1 0 1 0 8 15.4"
                       "M12 2.4V6.8"),
    "explosion": svg_path("M12 2.2L14.2 7.8L19.4 4.6L16.6 9.8L22 12L16.6 14.2L19.4 19.4L14.2 16.2L12 21.8L9.8 16.2"
                          "L4.6 19.4L7.4 14.2L2 12L7.4 9.8L4.6 4.6L9.8 7.8Z"),
    "summon": (*circle(9.4, 8, 3.7), *svg_path("M2.8 20.4C2.8 16.4 5.4 14.4 9.4 14.4C13.4 14.4 16 16.4 16 20.4"
                                              "M19 4.4V11.2M15.6 7.8H22.4")),
    # The bars of a cage.
    "grab": svg_path("M4.6 20.5V10.4A7.4 7.4 0 0 1 19.4 10.4V20.5M3 20.5H21M9.5 20.5V4M14.5 20.5V4"),
    "phase": svg_path("M4.6 10.4A7.6 7.6 0 0 1 18.4 7.2M18.9 2.8V7.6H14.1M19.4 13.6A7.6 7.6 0 0 1 5.6 16.8"
                      "M5.1 21.2V16.4H9.9"),
}
ANSWER_SIGNS = {
    # Out of the dashed line of the attack.
    "sideways": svg_path("M9 3V5.2M9 9.2V11.4M9 15.4V17.6M9 21.4V21.6M9 12H21M17 8L21 12L17 16"),
    "flank": (*circle(9, 8, 4), *svg_path("M4 20C14 22 20 17 19 9M15.5 11.5L19 8L22 12")),
    "behind": (*circle(11, 15.4, 4.2), *svg_path("M3 11.4C4 3.8 17 2 20 11.4M21.6 6.2L20.4 12.2L14.8 9.8")),
    "back": svg_path("M20.5 4V20M16.5 12H3.6M8.6 7L3.6 12L8.6 17"),
    "away": svg_path("M10.6 8.2A6.6 6.6 0 1 0 15.8 13.4M10.6 13.4L20.6 3.4M14.2 3.2H20.8V9.8"),
    "inside": (*circle(14.4, 14.4, 7), *svg_path("M3 3L14 14M14.4 8.6V14.4H8.6")),
    "gap": svg_path("M11 2.4V7.6M11 16.4V21.6M3 12H21M16.8 7.8L21 12L16.8 16.2"),
    "dodge_roll": (*circle(12, 12.6, 1.6), *svg_path("M19.6 12.6A7.6 7.6 0 1 1 16.6 6.5M17.4 2.2V7H12.6")),
    "wait": (*circle(12, 12, 8.8), *svg_path("M12 6.8V12L15.8 14.4")),
    "stand_still": (*circle(12, 12, 8.8), *svg_path("M9.7 8.6V15.4M14.3 8.6V15.4")),
    "keep_moving": svg_path("M4 5L11 12L4 19M13 5L20 12L13 19"),
    "clear_ground": svg_path("M3 16.4A9 4.8 0 1 0 21 16.4A9 4.8 0 1 0 3 16.4M7.4 6.4L10.8 9.8L17 3.2"),
    "kill_adds": svg_path("M4 4L17.4 17.4M20 4L6.6 17.4M14 20L20 14M10 20L4 14M18.2 18.2L21 21M5.8 18.2L3 21"),
    # A pillar with a crack.
    "break_object": svg_path("M5 3H19M5 21H19M7.4 3V21M16.6 3V21M13 6.4L10.4 10.8L13.8 13L11.4 17.6"),
    "break_line": svg_path("M2.6 12H8.4M15.6 12H21.4M9.6 7.6L8 3.6M14.4 7.6L16 3.6M9.6 16.4L8 20.4M14.4 16.4L16 20.4"),
}
# An attack without a known sign warns, an answer without one is a plain check mark.
WARNING = svg_path("M12 3L21.8 20.4H2.2ZM12 9.4V14.4M12 17.3V17.5")
SHAPES.update({f"boss_{name}": shape for signs in (ATTACK_SIGNS, ANSWER_SIGNS) for name, shape in signs.items()})
SHAPES.update({
    "boss_attack": WARNING,
    "boss_answer": svg_path("M4.6 12.8L10 18L19.6 6.6"),
    "arrow_right": svg_path("M4 12H19M13 6L19 12L13 18"),
    "download": svg_path("M12 3.5V14.8M7 10.2L12 15.2L17 10.2M4.5 20.4H19.5"),
    "expand": svg_path("M14.4 4H20V9.6M20 4L13.6 10.4M9.6 20H4V14.4M4 20L10.4 13.6"),
})


def attack_sign(name):
    """The symbol name for what the boss does, the warning sign for an unknown one."""
    return f"boss_{name}" if name in ATTACK_SIGNS else "boss_attack"


def answer_sign(name):
    return f"boss_{name}" if name in ANSWER_SIGNS else "boss_answer"


def boss_icon(master, name, size, color):
    """A sign as a picture; name comes from attack_sign or answer_sign, or is any other symbol of the HUD."""
    return sign_icon(master, name, max(8, round(size)), color)
