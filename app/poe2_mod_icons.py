"""Small signs for modifiers: a heart for Life, a flame for Fire, a shield for defences (crafting workbench, draft L282).

mod_sign(line) names the sign and colour of an English modifier line, mod_icon draws it at any size with smooth edges.
Filled signs are rastered here, the others are line icons as everywhere in the HUD (poe2_hud_icons).
"""

from base64 import b64encode
from functools import lru_cache
from re import compile as pattern, escape
from struct import pack
from tkinter import PhotoImage
from zlib import compress

from poe2_hud_icons import SHAPES, _alpha_mask, _chunk, circle, hud_icon, svg_path

FILLED = {
    "heart": svg_path("M12 20.5C5 15.5 2.6 12 2.6 8.6C2.6 5.8 4.7 3.8 7.2 3.8C9.2 3.8 11 4.9 12 6.8"
                      "C13 4.9 14.8 3.8 16.8 3.8C19.3 3.8 21.4 5.8 21.4 8.6C21.4 12 19 15.5 12 20.5Z"),
    "flame": svg_path("M12.6 2C13 6 17.8 8.4 18.6 13.4C19.2 18 16 21.8 12 21.8C8 21.8 5 18.8 5.3 14.8"
                      "C5.5 12.2 7 10.6 8 9C8.6 10.6 9.4 11.4 10.2 11.6C9.6 8 10.6 4.4 12.6 2Z"),
    "bolt": svg_path("M14 2L4.6 13.6H10.6L9 22L19.4 9.8H13.2Z"),
    "shield": svg_path("M12 2.4L20 5.2V11.4C20 16.4 16.6 20 12 21.8C7.4 20 4 16.4 4 11.4V5.2Z"),
    "drop": svg_path("M12 2.4C15.4 7 18.6 10.8 18.6 14.6C18.6 18.6 15.6 21.6 12 21.6C8.4 21.6 5.4 18.6 5.4 14.6"
                     "C5.4 10.8 8.6 7 12 2.4Z"),
    "spark": svg_path("M12 1.8C12.8 8.4 15.6 11.2 22.2 12C15.6 12.8 12.8 15.6 12 22.2C11.2 15.6 8.4 12.8 1.8 12"
                      "C8.4 11.2 11.2 8.4 12 1.8Z"),
    "sword": svg_path("M20.6 2.6L20.2 7.4L11.4 16.2L13 17.8L11.4 19.4L8.8 16.8L5.4 20.2C4.4 21.2 2.8 19.6 3.8 18.6"
                      "L7.2 15.2L4.6 12.6L6.2 11L7.8 12.6L16.6 3.8Z"),
    "dot": circle(12, 12, 6.5),
    "gem": svg_path("M7 3.6H17L21.6 9.4L12 21L2.4 9.4Z"),
    # A place on the map; its hole falls out of the even and odd crossings.
    "pin": (*svg_path("M12 1.8C7.4 1.8 4 5.2 4 9.6C4 15 12 22.4 12 22.4C12 22.4 20 15 20 9.6C20 5.2 16.6 1.8 12 1.8Z"),
            *circle(12, 9.6, 3.1)),
    # The website's Ko-fi cup (brands/support-tasse.svg), its two fills; the line "cup" lies between them.
    "cup_body": svg_path("M3 9h14v5a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4z"),
    "cup_heart": svg_path("M10 7 6.8 4.1A1.8 1.8 0 0 1 9.4 1.6l.6.6.6-.6a1.8 1.8 0 0 1 2.6 2.5z"),
}
CUP = ("cup_body", "#ad6744"), ("cup", "#f6ca83"), ("cup_heart", "#ef866e")
SHAPES.update({
    "cup": svg_path("M3 9h14v5a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4zM17 10h2a2 2 0 0 1 0 4h-2M2 21h16"),
    "mod_snow": svg_path("M12 2.5V21.5M3.8 7.2L20.2 16.8M20.2 7.2L3.8 16.8M9.4 4.4L12 6.8L14.6 4.4"
                         "M9.4 19.6L12 17.2L14.6 19.6"),
    "mod_speed": svg_path("M2.5 7.5H10M1.5 12H20M2.5 16.5H10M14 6L20.5 12L14 18"),
    "mod_ring": circle(12, 12, 7),
    "check": svg_path("M5 12.8L10 17.6L19.2 7"),
    "plus": svg_path("M12 5V19M5 12H19"),
    # The Atlas planner's signs (draft c2, 22.12.2026)
    "copy": svg_path("M9 9h10v11H9zM15 9V4H5v11h4"),
    "right": svg_path("M9 5l7 7-7 7"), "left": svg_path("M15 5l-7 7 7 7"), "down": svg_path("M5 9l7 7 7-7"),
    "up": svg_path("M5 15l7-7 7 7"),
    "again": svg_path("M19.5 12a7.5 7.5 0 1 1-2.4-5.5M19.5 3.5v4.4h-4.4"),
    "pencil": svg_path("M4 20l1-4.2L16.2 4.6l3.2 3.2L8.2 19z"),
    "map": svg_path("M4 6.5l5-2 6 2 5-2v13l-5 2-6-2-5 2zM9 4.5v13M15 6.5v13"),
    "question": svg_path("M8.5 9a3.5 3.5 0 1 1 5 3.2c-1 .5-1.5 1.2-1.5 2.3M12 18.5v.1"),
    # The search text tool's signs (draft B, 23.12.2026)
    "bookmark": svg_path("M6.5 3.5H17.5V20.5L12 16L6.5 20.5Z"),
    "keep": svg_path("M6.5 3.5H17.5V20.5L12 16L6.5 20.5ZM12 6.6V12.4M9.1 9.5H14.9"),
    "globe": (*circle(12, 12, 8.8), *svg_path("M3.2 12H20.8M12 3.2C16.2 7 16.2 17 12 20.8M12 3.2C7.8 7 7.8 17 12 20.8")),
    "swap": svg_path("M4.5 8.2H19.5M16 4.7L19.5 8.2L16 11.7M19.5 15.8H4.5M8 12.3L4.5 15.8L8 19.3"),
    "minus": svg_path("M5 12H19"),
    "sliders": svg_path("M4 7.5H10M16 7.5H20M4 16.5H8M14 16.5H20") + circle(13, 7.5, 2.7) + circle(11, 16.5, 2.7),
})
# The first words that fit name the sign; order matters ("Cold Resistance" before "Resistance").
SIGNS = (
    (("movement speed",), "mod_speed", "#a9c8f0"),
    (("attack speed", "cast speed", "skill speed"), "mod_speed", "#e0c193"),
    (("fire, cold or lightning", "all elemental"), "spark", "#d9dbe0"),
    (("fire", "ignite", "burning"), "flame", "#f0a062"),
    (("cold", "freeze", "chill"), "mod_snow", "#8ec1ec"),
    (("lightning", "shock"), "bolt", "#efd06a"),
    (("chaos", "poison", "wither"), "drop", "#c79ae6"),
    (("rarity of items", "gold"), "gem", "#e6c86e"),
    (("spirit",), "spark", "#d5bb79"),
    (("energy shield",), "shield", "#8fc7dd"),
    (("to strength",), "dot", "#e2907f"),
    (("to dexterity",), "dot", "#93cf8e"),
    (("to intelligence",), "dot", "#8fb3ec"),
    (("armour", "evasion", "stun threshold", "deflection", "block", "ward"), "shield", "#a9cf93"),
    (("mana",), "drop", "#7ea6e6"),
    (("life",), "heart", "#e58a85"),
    (("physical", "damage", "critical", "accuracy", "melee", "projectile"), "sword", "#d9b38c"),
    (("spell", "minion", "level of all"), "spark", "#b9a7e8"),
)
OTHER = "mod_ring", "#b9bcc2"
# A word has to begin with the key, whatever its ending ("Ignited", "Minions"): "ward" is not in "Rewards" or "towards",
# "mana" not in "Amanamu", and a "Warden" wards nothing off.
RULES = tuple((pattern(r"\b(?:" + "|".join(map(escape, keys)).replace("ward", "ward(?!en)") + ")"), (sign, color))
              for keys, sign, color in SIGNS)


@lru_cache(maxsize=2048)
def mod_sign(line):
    """(sign, colour) of an English modifier line; an open ring for everything else."""
    words = line.casefold()
    return next((found for rule, found in RULES if rule.search(words)), OTHER)


@lru_cache(maxsize=64)
def _coverage(name, size, steps=4):
    """The share of every pixel inside a filled sign, by even and odd crossings on `steps` lines a pixel."""
    scale = size / 24
    edges = [((x1 * scale, y1 * scale), (x2 * scale, y2 * scale))
             for shape in FILLED[name] for (x1, y1), (x2, y2) in zip(shape, (*shape[1:], shape[0])) if y1 != y2]
    alpha = bytearray(size * size)
    for row in range(size):
        cover = [0.0] * size
        for step in range(steps):
            y = row + (step + .5) / steps
            cuts = sorted(x1 + (y - y1) * (x2 - x1) / (y2 - y1) for (x1, y1), (x2, y2) in edges
                          if min(y1, y2) <= y < max(y1, y2))
            for left, right in zip(cuts[::2], cuts[1::2]):
                for column in range(max(0, int(left)), min(size, int(right) + 1)):
                    cover[column] += max(0.0, min(right, column + 1) - max(left, column)) / steps
        for column, share in enumerate(cover):
            alpha[row * size + column] = round(255 * min(1.0, share))
    return bytes(alpha)


@lru_cache(maxsize=256)
def _filled(name, size, color):
    rgb, alpha = bytes.fromhex(color.removeprefix("#")), _coverage(name, size)
    return _png(size, [(*rgb, opacity) for opacity in alpha])


def _png(size, colors):
    pixels = bytearray()
    for row in range(size):
        pixels.append(0)
        for color in colors[row * size:(row + 1) * size]:
            pixels.extend(color)
    png = (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
           + _chunk(b"IDAT", compress(bytes(pixels))) + _chunk(b"IEND", b""))
    return b64encode(png).decode("ascii")


@lru_cache(maxsize=16)
def _layered(layers, size):
    """Signs of several colours on top of each other, the last one uppermost."""
    result = [(0.0, 0.0, 0.0, 0.0)] * (size * size)
    for name, color in layers:
        rgb = bytes.fromhex(color.removeprefix("#"))
        for index, opacity in enumerate(_coverage(name, size) if name in FILLED else _alpha_mask(name, size)):
            if opacity:
                over, (*below, under) = opacity / 255, result[index]
                share = over + under * (1 - over)
                result[index] = (*((new * over + old * under * (1 - over)) / share for new, old in zip(rgb, below)), share)
    return _png(size, [(round(red), round(green), round(blue), round(255 * share))
                       for red, green, blue, share in result])


def cup_icon(master, size):
    """The Ko-fi cup with its heart, kept per Tk root."""
    cache = master._root().__dict__.setdefault("_mod_icons", {})
    key = CUP, size
    if key not in cache:
        cache[key] = PhotoImage(master=master._root(), data=_layered(CUP, size), format="png")
    return cache[key]


def sign_icon(master, name, size, color):
    """A sign as a picture, kept per Tk root."""
    cache = master._root().__dict__.setdefault("_mod_icons", {})
    key = name, size, color
    if key not in cache:
        cache[key] = (PhotoImage(master=master._root(), data=_filled(name, size, color), format="png") if name in FILLED
                      else hud_icon(master._root(), name, size, color))
    return cache[key]


def mod_icon(master, line, size):
    return sign_icon(master, mod_sign(line)[0], size, mod_sign(line)[1])
