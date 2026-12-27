"""Small, DPI-aware ornaments for the native Companion themes."""

from dataclasses import dataclass
from math import cos, pi, sin


BUILD_GUIDE_ACCENT = "#dab568"
BUILD_TOPIC_ACCENTS = {
    "checklist": "#cedeae", "build": "#d3d9b8", "gem": "#9adbd0", "inventory": "#e6ce9b",
    "passive": "#d1c2e4", "quest": "#e4d7ac", "external": "#c8d5d9",
}


@dataclass(frozen=True)
class ThemeTreatment:
    motif: str = "classic"
    body_fonts: tuple[str, ...] = ()
    heading_fonts: tuple[str, ...] = ()
    card_inset: int = 8
    card_padding: int = 5
    card_border: int = 1
    tab_padding: int = 5
    button_relief: str = "flat"
    slider_thumb: str = "diamond"


CLASSIC = ThemeTreatment()

CHRISTMAS_RED = "#e9a1a1"
CHRISTMAS_MOTIF = "christmas"
RED_GREEN_STATUS = {
    "#a0ee7d": "#80cbff",
    "#ffbdb0": "#ffac73",
    "#ff615b": "#ffa068",
    "#ff8278": "#ff9d67",
}


def card_color(theme):
    """The one grey of the HUD's cards without an edge: the build pages, the search's hits, the market's prices."""
    return mix_color(theme.control, theme.text, .05)


def mix_color(base, accent, amount):
    return "#" + "".join(f"{round(int(base[i:i+2], 16) * (1 - amount) + int(accent[i:i+2], 16) * amount):02x}"
                         for i in (1, 3, 5))


def status_color(theme, color):
    """Use blue and orange for Runbook status colors when the aid is enabled."""
    return RED_GREEN_STATUS.get(color, color) if getattr(theme, "red_green_aid", False) else color


def theme_family(app, *, heading=False):
    """The theme's font, as the options window uses it. Without theme fonts the Runbook's neutral sans-serif font."""
    theme_font = getattr(app, "theme_font", None)
    if theme_font is not None:
        return theme_font(heading=heading)
    return getattr(app, "neutral_family", None) or app.ui_family


def _paint_star(canvas, x, y, radius, color, tag):
    # Tk 9 draws a black edge around a polygon without an outline of its own, Tk 8.6 drew none. A tiny star would be
    # a mere dot without one.
    notch = radius * .26
    canvas.create_polygon(x, y-radius, x+notch, y-notch, x+radius, y, x+notch, y+notch,
                          x, y+radius, x-notch, y+notch, x-radius, y, x-notch, y-notch,
                          fill=color, outline=color if radius < 3 else "", tags=tag)


def paint_christmas_ornaments(canvas, theme, bounds, px, *, limit=4):
    """Paint a few quiet marks inside unused header space."""
    left, top, right, bottom = bounds
    width, height = right - left, bottom - top
    if width < px(17) or height < px(13):
        return
    gold = mix_color(theme.menu_color, theme.accent, .33)
    frost = mix_color(theme.menu_color, "#dce9ec", .27)
    tag = "christmas_ornament"
    count = min(limit, int(width // px(16)))
    for index in range(count):
        x = left + width * (index + 1) / (count + 1)
        y = top + height * (.45 if index % 2 else .56)
        if index % 2:
            for arm in range(3):
                angle = arm * pi / 3
                dx, dy = px(5) * cos(angle), px(5) * sin(angle)
                canvas.create_line(x-dx, y-dy, x+dx, y+dy, fill=frost, tags=tag)
        else:
            _paint_star(canvas, x, y, px(4), gold, tag)


def paint_christmas_scene(canvas, theme, bounds, px):
    """Draw a small fir and two gifts in a free Options region."""
    left, top, right, bottom = bounds
    width, height = right - left, bottom - top
    if width < px(40) or height < px(32):
        return False
    scale = min((width - px(6)) / 112, (height - px(6)) / 108, px(108) / 108)
    center_x = (left + right) / 2
    center_y = (top + bottom) / 2
    tag = "christmas_scene"

    def coords(*points):
        return tuple((center_x if index % 2 == 0 else center_y) + value * scale
                     for index, value in enumerate(points))

    gold = theme.accent
    evergreen = "#315746"
    outline = "#618467"
    canvas.create_line(*coords(-44, 44, 44, 44), fill=theme.edge, tags=tag)
    canvas.create_rectangle(*coords(-5, 25, 5, 43), fill="#74563d", outline="", tags=tag)
    canvas.create_polygon(*coords(0, -38, 17, -10, 11, -10, 24, 10, 18, 10, 34, 32,
                                  -34, 32, -18, 10, -24, 10, -11, -10, -17, -10),
                          fill=evergreen, outline=outline, tags=tag)
    canvas.create_line(*coords(-12, -9, -1, -3, 10, -3, -16, 10, -3, 17, 18, 12,
                               -24, 23, -8, 29, 22, 23),
                       fill=mix_color(evergreen, gold, .55), tags=tag)
    star_x, star_y = coords(0, -44)
    _paint_star(canvas, star_x, star_y, 6 * scale, gold, tag)
    for x, y, ink in ((-7, -13, gold), (8, 1, CHRISTMAS_RED), (-11, 12, CHRISTMAS_RED), (14, 23, gold)):
        canvas.create_oval(*coords(x-2, y-2, x+2, y+2), fill=ink, outline="", tags=tag)

    for x, y, color in ((-30, 31, "#8d444e"), (38, 29, "#76603f")):
        canvas.create_rectangle(*coords(x-8, y, x+8, 43), fill=color, outline="", tags=tag)
        canvas.create_line(*coords(x-8, y+4, x+8, y+4), fill=gold, tags=tag)
        canvas.create_line(*coords(x, y, x, 43), fill=gold, tags=tag)
        canvas.create_line(*coords(x-4, y-4, x, y, x+4, y-4), fill=gold, tags=tag)

    for x, y in ((-38, -20), (31, -27), (41, -4)):
        star_x, star_y = coords(x, y)
        _paint_star(canvas, star_x, star_y, 3 * scale, mix_color(theme.menu_color, gold, .55), tag)
    return True


def paint_header(canvas, theme, width, height, px):
    if width < px(20) or height < px(10):
        return
    motif = theme.treatment.motif
    left, top, right, bottom = 1, 1, width - 2, height - 2
    if motif == "precision":
        cut = px(8)
        canvas.create_polygon(left, top, right-cut, top, right, top+cut, right, bottom,
                              left+cut, bottom, left, bottom-cut, fill=theme.control, outline=theme.edge)
        canvas.create_line(left+px(3), top+px(5), left+px(3), bottom-px(8), fill=theme.accent, width=px(2))
        for offset in (5, 9, 13):
            x = right - px(offset)
            canvas.create_line(x, bottom-px(3), x-px(3), bottom-px(7), fill=theme.edge)
    elif motif == "temple":
        step = px(5)
        canvas.create_polygon(left, top+step, left+step, top+step, left+step, top,
                              right-step, top, right-step, top+step, right, top+step,
                              right, bottom-step, right-step, bottom-step, right-step, bottom,
                              left+step, bottom, left+step, bottom-step, left, bottom-step,
                              fill=theme.control, outline=theme.edge)
        for x, direction in ((left, 1), (right, -1)):
            a, b = x + direction * px(4), x + direction * px(12)
            canvas.create_line(b, px(4), a, px(4), a, px(11), fill=theme.accent)
            canvas.create_line(b, height-px(5), a, height-px(5), a, height-px(12), fill=theme.accent)
        canvas.create_line(left+px(15), bottom-px(2), right-px(15), bottom-px(2), fill=theme.active)
    elif motif == "terminal":
        canvas.create_rectangle(left, top, right, bottom, fill=theme.control, outline=theme.edge)
        canvas.create_line(left+1, bottom, right-1, bottom, fill=theme.accent)
        canvas.create_rectangle(right-px(11), height//2+px(3), right-px(5), height//2+px(5),
                                fill=theme.accent, outline="")
    elif motif == "ledger":
        canvas.create_rectangle(left, top, right, bottom, fill=theme.control, outline="")
        canvas.create_line(left, top, right, top, fill=theme.edge)
        canvas.create_line(left, bottom-px(2), right, bottom-px(2), fill=theme.edge)
        canvas.create_line(left, bottom, right, bottom, fill=theme.accent)
        canvas.create_line(left+px(11), top, left+px(11), bottom, fill=theme.edge)
    elif motif == "oled":
        canvas.create_rectangle(left, top, right, bottom, fill=theme.control, outline="")
        canvas.create_line(left, bottom, right, bottom, fill=theme.edge)
        canvas.create_line(width*.43, bottom, width*.57, bottom, fill=theme.accent)
    elif motif == "minimal":
        canvas.create_line(left+px(5), bottom, right-px(5), bottom, fill=theme.edge)
    elif motif == CHRISTMAS_MOTIF:
        canvas.create_line(left, bottom, right, bottom, fill=mix_color(theme.menu_color, CHRISTMAS_RED, .25))
    else:
        canvas.create_rectangle(left, top, right, bottom, fill=theme.control, outline=theme.edge)


def paint_rule(canvas, theme, width, height, px):
    """Draw the section divider and the compact trim below the Options title."""
    if width < px(24):
        return
    motif = theme.treatment.motif
    y = height // 2
    edge, accent = theme.edge, theme.accent
    x0, x1 = px(4), width - px(4)
    if motif == "temple":
        step = px(5)
        canvas.create_line(x0, y+px(2), x0+step, y+px(2), x0+step, y,
                           x1-step, y, x1-step, y+px(2), x1, y+px(2), fill=edge)
        center = width // 2
        canvas.create_polygon(center-step, y, center, y-px(3), center+step, y, center, y+px(3), fill=accent,
                              outline="")
    elif motif == "precision":
        canvas.create_line(x0, y, x1, y, fill=edge)
        canvas.create_line(x0, y, x0+px(20), y, fill=accent, width=px(2))
        for x in (x1-px(12), x1-px(7)):
            canvas.create_line(x, y+px(2), x+px(3), y-px(2), fill=accent)
    elif motif == "terminal":
        canvas.create_line(x0, y, x1, y, fill=edge, dash=(px(5), px(3)))
        canvas.create_line(x0, y, x0+px(10), y, fill=accent)
    elif motif == "ledger":
        canvas.create_line(x0+px(11), y-1, x1, y-1, fill=edge)
        canvas.create_line(x0+px(11), y+2, x1, y+2, fill=edge)
        canvas.create_line(x0+px(6), 0, x0+px(6), height, fill=accent)
    elif motif == CHRISTMAS_MOTIF:
        canvas.create_line(x0, y, x1, y, fill=mix_color(theme.menu_color, CHRISTMAS_RED, .23))
        canvas.create_line(x0, y, min(x1, x0+px(45)), y, fill=mix_color(theme.menu_color, CHRISTMAS_RED, .62))
    else:
        first = x0 if motif == "oled" else x0+px(4)
        last = x1 if motif == "oled" else min(x1, first+px(44))
        canvas.create_line(first, y, last, y, fill=edge if motif == "oled" else accent)
