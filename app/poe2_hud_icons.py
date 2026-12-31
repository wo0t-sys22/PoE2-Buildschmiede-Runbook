"""Font-independent, scalable line icons for the native HUD."""

import re
from base64 import b64encode
from functools import lru_cache
from math import atan2, ceil, cos, hypot, pi, radians, sin, sqrt
from struct import pack
from tkinter import PhotoImage
from zlib import compress, crc32


def ring(x, y, radius):
    return tuple((x + radius * cos(i * pi / 8), y + radius * sin(i * pi / 8)) for i in range(17))


def arc(x, y, radius, start, end, steps=14):
    """Points of a circle arc; angles in degrees, clockwise from the right on the screen."""
    return tuple((x + radius * cos(radians(start + (end - start) * i / steps)),
                  y + radius * sin(radians(start + (end - start) * i / steps))) for i in range(steps + 1))


_PATH_TOKEN = re.compile(r"[MmLlHhVvCcSsAaZz]|-?(?:\d+\.?\d*|\.\d+)")


def _arc_points(x1, y1, rx, ry, angle, large, sweep, x2, y2):
    """An SVG elliptical arc as points (SVG 1.1, appendix F.6.5), the start left out."""
    if not rx or not ry:
        return [(x2, y2)]
    c, s = cos(radians(angle)), sin(radians(angle))
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    xp, yp = c * dx + s * dy, -s * dx + c * dy
    rx, ry = abs(rx), abs(ry)
    grow = xp * xp / (rx * rx) + yp * yp / (ry * ry)
    if grow > 1:
        rx, ry = rx * sqrt(grow), ry * sqrt(grow)
    top = rx * rx * ry * ry - rx * rx * yp * yp - ry * ry * xp * xp
    bottom = rx * rx * yp * yp + ry * ry * xp * xp
    factor = sqrt(max(0, top / bottom)) * (-1 if large == sweep else 1)
    cxp, cyp = factor * rx * yp / ry, -factor * ry * xp / rx
    cx, cy = c * cxp - s * cyp + (x1 + x2) / 2, s * cxp + c * cyp + (y1 + y2) / 2
    ux, uy, vx, vy = (xp - cxp) / rx, (yp - cyp) / ry, (-xp - cxp) / rx, (-yp - cyp) / ry
    start, turn = atan2(uy, ux), atan2(ux * vy - uy * vx, ux * vx + uy * vy)
    if not sweep and turn > 0:
        turn -= 2 * pi
    elif sweep and turn < 0:
        turn += 2 * pi
    steps = max(2, ceil(abs(turn) / (pi / 10)))
    return [(c * rx * cos(start + turn * k / steps) - s * ry * sin(start + turn * k / steps) + cx,
             s * rx * cos(start + turn * k / steps) + c * ry * sin(start + turn * k / steps) + cy)
            for k in range(1, steps + 1)]


def svg_path(data):
    """The polylines of an SVG path in a 24 unit box (M L H V C S A Z), so a glyph can be taken over from a drawn
    design as it is (Fabi, 18.12.2026: the symbols of design B "1:1")."""
    tokens, index = _PATH_TOKEN.findall(data), 0
    lines, line, command = [], [], "M"
    x = y = start_x = start_y = 0.0
    control = None

    def number():
        nonlocal index
        index += 1
        return float(tokens[index - 1])

    while index < len(tokens):
        if tokens[index].isalpha():
            command = tokens[index]
            index += 1
            if command in "Zz":
                line.append((start_x, start_y))
                x, y, control = start_x, start_y, None
                continue
        relative, kind = command.islower(), command.upper()
        base_x, base_y = (x, y) if relative else (0.0, 0.0)
        if kind == "M":
            if len(line) > 1:
                lines.append(tuple(line))
            x, y = base_x + number(), base_y + number()
            start_x, start_y, line, control = x, y, [(x, y)], None
            command = "l" if relative else "L"
            continue
        if kind == "L":
            x, y = base_x + number(), base_y + number()
            line.append((x, y))
        elif kind == "H":
            x = base_x + number()
            line.append((x, y))
        elif kind == "V":
            y = (y if relative else 0.0) + number()
            line.append((x, y))
        elif kind in "CS":
            if kind == "C":
                x1, y1 = base_x + number(), base_y + number()
            else:
                x1, y1 = (2 * x - control[0], 2 * y - control[1]) if control else (x, y)
            x2, y2 = base_x + number(), base_y + number()
            end_x, end_y = base_x + number(), base_y + number()
            for step in range(1, 9):
                t = step / 8
                u = 1 - t
                line.append((u * u * u * x + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * end_x,
                             u * u * u * y + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * end_y))
            x, y, control = end_x, end_y, (x2, y2)
            continue
        elif kind == "A":
            rx, ry, angle, large, sweep = number(), number(), number(), number(), number()
            end_x, end_y = base_x + number(), base_y + number()
            line.extend(_arc_points(x, y, rx, ry, angle, large, sweep, end_x, end_y))
            x, y = end_x, end_y
        control = None
    if len(line) > 1:
        lines.append(tuple(line))
    return tuple(lines)


def circle(x, y, radius):
    return svg_path(f"M{x - radius} {y}a{radius} {radius} 0 1 0 {2 * radius} 0a{radius} {radius} 0 1 0 {-2 * radius} 0")


def round_rect(x, y, width, height, radius):
    return svg_path(f"M{x + radius} {y}h{width - 2 * radius}a{radius} {radius} 0 0 1 {radius} {radius}"
                    f"v{height - 2 * radius}a{radius} {radius} 0 0 1 {-radius} {radius}h{2 * radius - width}"
                    f"a{radius} {radius} 0 0 1 {-radius} {-radius}v{2 * radius - height}"
                    f"a{radius} {radius} 0 0 1 {radius} {-radius}Z")


SHAPES = {
    # Five-pointed star for the favourites list
    "star": (tuple((12 + (9.5 if i % 2 == 0 else 3.9) * cos(radians(-90 + 36 * i)),
                    12.8 + (9.5 if i % 2 == 0 else 3.9) * sin(radians(-90 + 36 * i))) for i in range(11)),),
    "inventory": (((5, 7), (12, 3), (19, 7), (19, 17), (12, 21), (5, 17), (5, 7)),
                  ((5, 7), (12, 11), (19, 7)), ((12, 11), (12, 21))),
    "gem": (((3, 9), (8, 4), (16, 4), (21, 9), (12, 21), (3, 9)),
            ((3, 9), (21, 9)), ((9, 9), (12, 20), (15, 9))),
    "currency": (ring(11, 12, 7), ((16, 6), (19, 7), (21, 10), (21, 14), (19, 17), (16, 18)),
                 ((11, 9), (11, 15)), ((8, 12), (14, 12))),
    "keyboard": (((3, 6), (21, 6), (21, 18), (3, 18), (3, 6)),
                 ((7, 10), (7, 10)), ((12, 10), (12, 10)), ((17, 10), (17, 10)),
                 ((8, 14), (16, 14))),
    "faq": (((6.5, 7), (7, 5), (9, 3.5), (13.5, 3.5), (16.5, 5.5), (17, 8.5),
             (15.5, 10.5), (12, 13), (12, 15.5)), ((12, 20.5), (12, 20.5))),
    "book": (((12, 7), (8, 4), (3, 5), (3, 18), (8, 17), (12, 20), (16, 17), (21, 18),
              (21, 5), (16, 4), (12, 7), (12, 20)), ((6, 9), (9, 9)), ((15, 9), (18, 9))),
    "market": (((12, 3), (12, 20)), ((7, 21), (17, 21)), ((4, 7), (20, 7)),
               ((6, 7), (2, 14), (4, 16), (8, 16), (10, 14), (6, 7)), ((2, 14), (10, 14)),
               ((18, 7), (14, 14), (16, 16), (20, 16), (22, 14), (18, 7)), ((14, 14), (22, 14))),
    "ritual": (((12, 3), (14, 7), (16, 9), (16, 11), (14, 13), (10, 13),
                (8, 11), (8, 9), (12, 3)),
               ((4, 15), (7, 18), (17, 18), (20, 15)), ((5, 15), (19, 15)),
               ((12, 18), (12, 21)), ((8, 21), (16, 21))),
    "home": (((3, 11), (12, 3), (21, 11)), ((5.5, 9), (5.5, 20), (18.5, 20), (18.5, 9)),
             ((10, 20), (10, 14), (14, 14), (14, 20))),
    "modifier": (((5, 7), (19, 7)), ((9, 4), (9, 10)),
                 ((5, 17), (19, 17)), ((15, 14), (15, 20))),
    "passive": (ring(12, 12, 7), ((12, 2), (12, 5)), ((12, 19), (12, 22)),
                ((2, 12), (5, 12)), ((19, 12), (22, 12)), ((12, 12), (12, 12))),
    "empty_socket": (ring(12, 12, 7.5),),
    "save": (((4, 3), (16, 3), (20, 7), (20, 21), (4, 21), (4, 3)),
             ((8, 3), (8, 8), (15, 8), (15, 3)), ((8, 20), (8, 13), (16, 13), (16, 20))),
    "import": (((12, 2), (12, 14)), ((7, 9), (12, 14), (17, 9)),
               ((4, 14), (4, 20), (20, 20), (20, 14))),
    "switch": (((4, 8), (20, 8)), ((16, 4), (20, 8), (16, 12)),
               ((20, 16), (4, 16)), ((8, 12), (4, 16), (8, 20))),
    "trash": (((4, 7), (20, 7)), ((9, 7), (9, 4), (15, 4), (15, 7)),
              ((6, 7), (7, 20), (17, 20), (18, 7)), ((10, 10), (10, 17)), ((14, 10), (14, 17))),
    "close": (((6, 6), (18, 18)), ((6, 18), (18, 6))),
    "play": (((8, 5), (19, 12), (8, 19), (8, 5)), ((10.5, 9.5), (14.5, 12), (10.5, 14.5), (10.5, 9.5))),
    "pause": (((8, 5.5), (8, 18.5)), ((9.5, 5.5), (9.5, 18.5)), ((14.5, 5.5), (14.5, 18.5)), ((16, 5.5), (16, 18.5))),
    "power": (arc(12, 13, 8, -55, 235), ((12, 3), (12, 12))),
    "external": (((11, 5), (5, 5), (5, 20), (20, 20), (20, 14)),
                 ((12, 12), (20, 4)), ((13, 4), (20, 4), (20, 11))),
    # A page as a large window of its own: two arrows apart. The ↗ of "external" is for web pages.
    "expand": (((14, 4), (20, 4), (20, 10)), ((20, 4), (13.5, 10.5)),
               ((10, 20), (4, 20), (4, 14)), ((4, 20), (10.5, 13.5))),
    "contract": (((14, 4), (14, 10), (20, 10)), ((14, 10), (20.5, 3.5)),
                 ((10, 20), (10, 14), (4, 14)), ((10, 14), (3.5, 20.5))),
    "quest": (
        ((5.4, 17.6), (5.4, 6.7), (7.2, 4.4), (18.8, 4.4), (20.7, 6.2), (18.8, 8), (16.7, 8)),
        ((16.7, 4.4), (16.7, 17.6), (14.8, 20.3), (5.5, 20.3), (3.5, 18.7), (5.4, 17.1), (13.1, 17.1)),
        ((8.8, 8.8), (13.1, 8.8)), ((8.8, 12.6), (12.3, 12.6)),
    ),
    "atlas_quests": (
        ((4.3, 20.4), (5.8, 17.3), (5.8, 6), (7.8, 3.9), (19.8, 3.9),
         (18.2, 6.7), (18.2, 18.2), (16.1, 20.4), (4.3, 20.4)),
        ((8.8, 11.1), (10.7, 13.1), (14.9, 8.7)), ((8.8, 16.5), (14.6, 16.5)),
    ),
    "atlas_master_science": (
        ((8, 3.5), (16, 3.5)),
        ((9.5, 3.5), (9.5, 9.5), (4.6, 17.5), (4.5, 19.2), (6.2, 20.5),
         (17.8, 20.5), (19.5, 19.2), (19.4, 17.5), (14.5, 9.5), (14.5, 3.5)),
        ((6.2, 15), (10, 14), (14, 15.5), (17.8, 15)),
    ),
    "atlas_master_hunt": (
        ring(4.8, 10.1, 1.4), ring(9.4, 5.9, 1.6), ring(14.6, 5.9, 1.6), ring(19.2, 10.1, 1.4),
        ((6.7, 18.4), (7.6, 16), (10.4, 12.5), (12, 12), (13.6, 12.5), (16.4, 16),
         (17.3, 18.4), (16.3, 20.5), (14.6, 20.7), (12, 19.6), (9.4, 20.7), (7.7, 20.5), (6.7, 18.4)),
    ),
    "atlas_master_spycraft": (
        ((3, 12), (6.6, 8.5), (10, 7.1), (14, 7.1), (17.4, 8.5), (21, 12),
         (17.4, 15.5), (14, 16.9), (10, 16.9), (6.6, 15.5), (3, 12)),
        ((12, 9.6), (14.2, 12), (12, 14.4), (9.8, 12), (12, 9.6)),
        ((6, 5.5), (8, 3.6), (11, 3.6)), ((13, 20.4), (16, 20.4), (18, 18.5)),
    ),
    "atlas_progression": (
        ((12, 2.7), (18.4, 6.6), (20.5, 13.7), (16.3, 21), (7.7, 21), (3.5, 13.7), (5.6, 6.6), (12, 2.7)),
        ((8.4, 11.1), (12, 7.2), (15.6, 11.1)), ((12, 7.2), (12, 17.1)), ((9.6, 15.4), (14.4, 15.4)),
    ),
    "atlas_tree": (
        ring(12, 5.2, 2.6), ring(5.4, 17.8, 2.6), ring(18.6, 17.8, 2.6),
        ((10.8, 7.5), (6.6, 15.5)), ((13.2, 7.5), (17.4, 15.5)), ((8, 17.8), (16, 17.8)),
    ),
    # There is more to read here: a quiet i in a ring (poe2_price_detail, 28.12.2026).
    "info": circle(12, 12, 9.5) + (((12, 11), (12, 17)), ((12, 7), (12, 7))),
    "atlas_tablets": (
        ((4.8, 20), (3.9, 6.9), (6.8, 3.5), (16.7, 3.5), (20.2, 6.8), (18.8, 20.5), (4.8, 20)),
        ((12, 7.2), (15.4, 11.1), (12, 15), (8.6, 11.1), (12, 7.2)), ((9.2, 17.2), (14.8, 17.2)),
    ),
    "boss": (
        ((6, 18), (19, 5), (20, 4), (20, 8), (9, 19)),
        ((4, 20), (6, 18)), ((5, 15), (9, 19)),
        ((18, 18), (5, 5), (4, 4), (4, 8), (9, 13)),
        ((20, 20), (18, 18)), ((19, 15), (15, 19)),
    ),
    "build": (
        ring(12, 17.7, 3.3), ring(5, 8.2, 2.25), ring(12, 4.3, 2.25), ring(19, 8.2, 2.25),
        ((6.6, 9.8), (10, 15.1)), ((12, 6.6), (12, 14.4)), ((17.4, 9.8), (14, 15.1)),
    ),
    "endgame": (
        ((12, 2.1), (14.1, 9.9), (21.9, 12), (14.1, 14.1), (12, 21.9),
         (9.9, 14.1), (2.1, 12), (9.9, 9.9), (12, 2.1)),
        ((5.1, 8.5), (6.5, 6.5), (8.5, 5.1)), ((15.5, 5.1), (17.5, 6.5), (18.9, 8.5)),
        ((18.9, 15.5), (17.5, 17.5), (15.5, 18.9)), ((8.5, 18.9), (6.5, 17.5), (5.1, 15.5)),
        ((12, 12), (12, 12)),
    ),
    "lookup": (ring(10, 10, 6), ((14.5, 14.5), (20, 20))),
    "back": (((14.5, 4.5), (7, 12), (14.5, 19.5)),),
    "forward": (((9.5, 4.5), (17, 12), (9.5, 19.5)),),
    "eye_off": (((3, 12), (6.2, 8.8)), ((8.8, 7), (12, 6), (17, 8), (21, 12), (17.7, 15.4)),
                ((15.2, 17.1), (12, 18), (7, 16), (3, 12)), ((4, 3.5), (20, 20.5))),
    "refresh": (((20, 10), (18, 6), (14, 4), (9, 4.5), (5, 8), (4, 12),
                 (5, 16), (9, 19.5), (14, 20), (18, 18), (20, 14)), ((16, 10), (20, 10), (20, 6))),
    "learn": (((2, 9), (12, 4), (22, 9), (12, 14), (2, 9)),
              ((6, 11), (6, 16), (12, 19), (18, 16), (18, 11)), ((22, 9), (22, 15))),
    "zoom_out": (ring(10, 10, 6), ((14.5, 14.5), (20, 20)), ((7, 10), (13, 10))),
    "zoom_in": (ring(10, 10, 6), ((14.5, 14.5), (20, 20)), ((7, 10), (13, 10)), ((10, 7), (10, 13))),
    "timer": (ring(12, 13, 7), ((9, 2), (15, 2)), ((12, 2), (12, 6)), ((18, 7), (20, 5)),
              ((12, 9), (12, 13), (15, 13))),
    "checklist": (
        ((5, 3), (19, 3), (19, 21), (5, 21), (5, 3)),
        ((8, 9), (9, 10), (12, 7)), ((14, 9), (16, 9)),
        ((8, 16), (9, 17), (12, 14)), ((14, 16), (16, 16)),
    ),
    "checklist_off": (
        ((5, 3), (19, 3), (19, 21), (5, 21), (5, 3)),
        ((8, 9), (10, 9)), ((13, 9), (16, 9)),
        ((8, 16), (10, 16)), ((13, 16), (16, 16)),
    ),
    "checkbox": (((4, 4), (20, 4), (20, 20), (4, 20), (4, 4)),),
    "checked": (((4, 4), (20, 4), (20, 20), (4, 20), (4, 4)), ((8, 12), (11, 15), (16, 9))),
    "settings": (
        ring(12, 12, 7), ring(12, 12, 3),
        *(((12 + 7 * cos(i * pi / 4), 12 + 7 * sin(i * pi / 4)),
           (12 + 9.5 * cos(i * pi / 4), 12 + 9.5 * sin(i * pi / 4))) for i in range(8)),
    ),
    "tools": (
        ((4, 3), (6.5, 6), (4.5, 8), (2, 5.5), (2.5, 8.5), (5, 11), (8, 11),
         (18.5, 21), (21, 21), (21.5, 18.5), (11, 8), (11, 5.5), (8.5, 3), (4, 3)),
        ((14, 8), (16, 6), (14.5, 4.5), (17.5, 2), (22, 6.5), (19, 9.5), (17.5, 8), (15.5, 10)),
        ((10, 15), (5, 21), (3, 21), (2.5, 19), (8, 13)),
    ),
    "detailed": (
        ((4, 6), (4, 6)), ((9, 6), (20, 6)),
        ((4, 12), (4, 12)), ((9, 12), (20, 12)),
        ((4, 18), (4, 18)), ((9, 18), (20, 18)),
    ),
    "compact": (((4, 8), (20, 8)), ((4, 16), (14, 16))),
    "locked": (
        ((5, 10), (19, 10), (19, 21), (5, 21), (5, 10)),
        ((8, 10), (8, 6), (10, 3), (14, 3), (16, 6), (16, 10)), ((12, 14), (12, 17)),
    ),
    "unlocked": (
        ((5, 10), (19, 10), (19, 21), (5, 21), (5, 10)),
        ((8, 10), (8, 5), (10, 2), (15, 2), (18, 5), (18, 6)), ((12, 14), (12, 17)),
    ),
    "eye": (
        ((3, 12), (7, 8), (12, 6), (17, 8), (21, 12), (17, 16), (12, 18), (7, 16), (3, 12)),
        ring(12, 12, 2.5),
    ),
}

# The symbols of colour design B (Doku/Entwurf-Farben, Fabi, 18.12.2026: "die Symbole, die in B gezeichnet wurden,
# können 1:1 so verwendet werden"): the main tabs, the header and the search row, drawn from the same paths.
SHAPES.update({
    "quest": svg_path("M8 21h11a2 2 0 0 0 2-2v-2H10v2a2 2 0 1 1-4 0V5a2 2 0 0 0-2-2 2 2 0 0 0-2 2v3h4"
                      "M19 17V5a2 2 0 0 0-2-2H4M14 8h-4M15 12h-5"),
    "build": circle(12, 18, 2.5) + circle(6, 6, 2.5) + circle(18, 6, 2.5)
             + svg_path("M6 8.5c0 4 6 3 6 7M18 8.5c0 4-6 3-6 7"),
    "lookup": circle(11, 11, 7) + svg_path("M20 20l-3.5-3.5"),
    "endgame": svg_path("M12 2 14 10 22 12 14 14 12 22 10 14 2 12 10 10Z") + circle(12, 12, 2.2),
    "settings": circle(12, 12, 3) + svg_path(
        "M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21"
        "a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0"
        " .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1"
        " 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0"
        " 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1"
        "a1.7 1.7 0 0 0-1.5 1Z"),
    "eye": svg_path("M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z") + circle(12, 12, 3),
    "eye_off": svg_path("M9.9 9.9a3 3 0 1 0 4.2 4.2M10.7 5.1A10.4 10.4 0 0 1 12 5c6.4 0 10 7 10 7a13 13 0 0 1-1.7 2.7"
                        "M6.6 6.6A13.5 13.5 0 0 0 2 12s3.6 7 10 7a9.7 9.7 0 0 0 5.4-1.6M2 2l20 20"),
    "locked": round_rect(4, 11, 16, 10, 2) + svg_path("M8 11V7a4 4 0 0 1 8 0v4"),
    # Open, its shackle ends well above the body: at HUD size the half-open arc of B read as locked (Fabi,
    # 18.12.2026: "das Schloss hat nicht richtig angezeigt").
    "unlocked": round_rect(4, 11, 16, 10, 2) + svg_path("M8 11V6a4 4 0 0 1 8 0"),
    "back": svg_path("M15 18l-6-6 6-6"),
    # The item filter window (22.12.2026): a step back, and what a drop has beside its label.
    "undo": svg_path("M9 14 4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11"),
    "sound": svg_path("M11 5 6 9H2v6h4l5 4V5Z") + svg_path("M15.5 8.5a5 5 0 0 1 0 7M18.8 5.2a9.6 9.6 0 0 1 0 13.6"),
    "beam": svg_path("M10.6 3h2.8l1.4 14.4H9.2L10.6 3Z") + svg_path(
        "M6.6 16.8C4.6 17.3 3.5 18 3.5 18.8 3.5 20.3 7.3 21.5 12 21.5c4.7 0 8.5-1.2 "
        "8.5-2.7 0-.8-1.1-1.5-3.1-2"),
    "forward": svg_path("M9 18l6-6-6-6"),
    "home": svg_path("M3 11 12 3l9 8v10h-6v-6H9v6H3Z"),
})
# The chips of the two prices to list for in Item prüfen (Fabi's choice A, 20.12.2026): a bolt for "Schnell weg",
# an hourglass for "Mit Geduld".
SHAPES.update({
    "bolt": svg_path("M13 2 3 14h9l-1 8 10-12h-9l1-8Z"),
    # Where the checked item drops (poe2_item_source_ui, 22.12.2026).
    "pin": svg_path("M12 21.5c4-4.6 7-8 7-11.8a7 7 0 0 0-14 0c0 3.8 3 7.2 7 11.8Z") + circle(12, 9.6, 2.4),
    # Two sheets: copy a search for the game (poe2_build_gear_ui, 22.12.2026).
    "copy": round_rect(9, 9, 12, 12, 2.5) + svg_path("M5.5 15H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v.5"),
    # The menu above the notes (23.12.2026): a point to tick off, a list, a title, bold words.
    "todo": round_rect(3.5, 3.5, 17, 17, 4.5) + svg_path("M8 12.4l2.8 2.8L16 9.4"),
    "bullets": svg_path("M9.5 6H20M9.5 12H20M9.5 18H20") + circle(4.6, 6, .7) + circle(4.6, 12, .7)
               + circle(4.6, 18, .7),
    "heading": svg_path("M5.5 5.5h13M12 5.5V19.5"),
    "letter_bold": svg_path("M7.5 4.5h5.7a3.7 3.7 0 0 1 0 7.4H7.5ZM7.5 11.9h6.6a3.8 3.8 0 0 1 0 7.6H7.5Z"),
    "hourglass": svg_path("M5 22h14M5 2h14M17 22v-4.2a2 2 0 0 0-.6-1.4L12 12l-4.4 4.4a2 2 0 0 0-.6 1.4V22"
                          "M7 2v4.2a2 2 0 0 0 .6 1.4L12 12l4.4-4.4a2 2 0 0 0 .6-1.4V2"),
})


def _chunk(name, data):
    return pack(">I", len(data)) + name + data + pack(">I", crc32(name + data))


@lru_cache(maxsize=128)
def _alpha_mask(name, size):
    scale = size / 24
    # One stroke for all symbols: 1.8 of 24 units like the drawn design B, which Fabi found less heavy
    # ("nicht so fett", 18.12.2026); at small sizes at least 1.4 pixels, so a symbol does not break up.
    reach = max(0.7, 0.9 * scale) + 0.5
    alpha = bytearray(size * size)
    for shape in SHAPES[name]:
        for (x1, y1), (x2, y2) in zip(shape, shape[1:]):
            start_x, start_y = x1 * scale, y1 * scale
            dx, dy = (x2 - x1) * scale, (y2 - y1) * scale
            length = dx * dx + dy * dy or 1
            top = max(0, int(min(start_y, start_y + dy) - reach))
            bottom = min(size, ceil(max(start_y, start_y + dy) + reach))
            left = max(0, int(min(start_x, start_x + dx) - reach))
            right = min(size, ceil(max(start_x, start_x + dx) + reach))
            for row in range(top, bottom):
                for column in range(left, right):
                    offset_x, offset_y = column + 0.5 - start_x, row + 0.5 - start_y
                    fraction = max(0, min(1, (offset_x * dx + offset_y * dy) / length))
                    distance = hypot(offset_x - fraction * dx, offset_y - fraction * dy)
                    pixel = row * size + column
                    alpha[pixel] = max(alpha[pixel], round(255 * max(0, min(1, reach - distance))))
    return bytes(alpha)


@lru_cache(maxsize=128)
def _raster(name, size, color):
    rgb = bytes.fromhex(color.removeprefix("#"))
    alpha = _alpha_mask(name, size)
    pixels = bytearray()
    for row in range(0, len(alpha), size):
        pixels.append(0)
        for opacity in alpha[row:row + size]:
            pixels.extend((*rgb, opacity))
    header = pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", compress(pixels)) + _chunk(b"IEND", b"")
    return b64encode(png).decode("ascii")


def hud_icon(master, name, size, color):
    return PhotoImage(master=master, data=_raster(name, size, color), format="png")
