"""The pictures of the Item-Finder's bases, each fitted into the place it has.

The Runbook's art pack holds every base at 96 pixels, enough for the tiles of a list. The start page and the tiles of a
kind show some of them larger; poe2_item_finder_art.zip has the client's own pictures for those, in the sizes the
window needs (tools/import_item_finder_art.py), so nothing has to be scaled while it opens.
"""

from functools import lru_cache

from poe2_build_art import _pixels, _source, build_icon, item_art_ref

# The start page: slot -> its tiles (two rings, as in game), each with rows of pictures: several kinds at one glance
# (Fabi, 29.12.2026).
START_ART = {
    "weapon": ((("Fanatic Bow", "Extravagant Crossbow"), ("Aegis Quarterstaff", "Dueling Wand", "Chronal Sceptre"),
                ("Molten Shortsword", "Fortified Hammer")),),
    "offhand": ((("Tawhoan Tower Shield", "Visceral Quiver"), ("Tasalian Focus",), ("Desert Buckler",)),),
    "helmet": ((("Goliath Greathelm",), ("Freebooter Cap", "Ancestral Tiara")),),
    "body-armour": ((("Champion Cuirass", "Corsair Coat"), ("Feathered Raiment", "Grand Regalia")),),
    "gloves": ((("Ornate Gauntlets",), ("Polished Bracers", "Sirenscale Gloves")),),
    "boots": ((("Bladed Shoes",), ("Drakeskin Boots", "Sekhema Sandals")),),
    "ring": ((("Sapphire Ring",), ("Gold Ring", "Topaz Ring")), (("Ruby Ring",), ("Amethyst Ring", "Emerald Ring"))),
    "amulet": ((("Gold Amulet",), ("Solar Amulet", "Lunar Amulet")),),
    "belt": ((("Heavy Belt",), ("Utility Belt", "Fine Belt")),),
    "jewel": ((("Emerald",), ("Ruby", "Sapphire")),),
    "charm": ((("Golden Charm",), ("Ruby Charm", "Sapphire Charm")),),
    "flask": ((("Ultimate Life Flask", "Ultimate Mana Flask"),),),
}
# The tiles of the start page, as the game shows one's gear: (slot, which of its tiles, column, row, rows it takes).
PLACES = (("weapon", 0, 0, 0, 2), ("jewel", 0, 1, 0, 1), ("helmet", 0, 2, 0, 1), ("amulet", 0, 3, 0, 1),
          ("offhand", 0, 4, 0, 2), ("ring", 0, 1, 1, 1), ("body-armour", 0, 2, 1, 1), ("ring", 1, 3, 1, 1),
          ("gloves", 0, 0, 2, 1), ("flask", 0, 1, 2, 1), ("belt", 0, 2, 2, 1), ("charm", 0, 3, 2, 1),
          ("boots", 0, 4, 2, 1))
# Their widths and heights at 100 % in the window's own size: what the pictures of the pack are made for.
START_COLUMNS, START_ROWS, START_GAP = (156, 144, 172, 144, 156), (177, 226, 173), 14
START_EDGE = 12, 14, 12, 46  # left, top, right, bottom of a tile without pictures: the name stands at the bottom
ART_GAP = 10  # between two pictures of a tile
KIND_SIZE = 130, 132  # the picture on a large tile: a kind of armour, shield or flask
HEAD_SIZE = 76, 80  # the picture above the modifiers
FEW = 7  # an entry list of up to so many has large tiles
TILE_SIZE = 66, 60  # the picture on a small tile
# The Runbook's art pack has another picture for these than the client of 1.0: they always come from the finder's pack.
OWN_ART = ("Broadsword", "Ornate Buckler", "Runeforged Ornate Buckler", "Runeforged Gladiatorial Helm")
START_STEPS, KIND_STEPS = (1, 1.12, 1.25, 1.35, 1.5, 1.7, 1.9), (1, 1.25, 1.5)
NEAR = .9  # a stored size down to this share of the wanted one is taken as it is
QUICK = .87  # the same on the start page: between two START_STEPS nothing is scaled


def large_pictures(data):
    """{base: the sizes its picture is wanted in, as ((width, height), ...)}: what the pack holds."""
    found = {}
    for slot, index, column, row, span in PLACES:
        rows, (left, top, right, bottom) = START_ART[slot][index], START_EDGE
        wide = START_COLUMNS[column] - left - right
        high = sum(START_ROWS[row:row + span]) + START_GAP * (span - 1) - top - bottom
        places = in_rows([[shape_of(data, name) for name in names] for names in rows], wide, high, ART_GAP)
        for name, (_, _, each, tall) in zip((name for names in rows for name in names), places):
            found.setdefault(name, []).extend((each * step, tall * step) for step in START_STEPS)
    for slot in data.slots.values():
        names = [data.rail[entry]["art"] for entry in slot["rail"] if data.rail[entry].get("base") is None]
        wide, high = KIND_SIZE if len(slot["rail"]) <= FEW else HEAD_SIZE
        for name in names:
            if isinstance(name, str):
                found.setdefault(name, []).extend((wide * step, high * step) for step in KIND_STEPS)
    for name in OWN_ART:
        found.setdefault(name, []).extend((TILE_SIZE, *((HEAD_SIZE[0] * step, HEAD_SIZE[1] * step) for step in KIND_STEPS)))
    return found


def fitting(shape, wide, high):
    """The longer side of a picture of that shape (width, height) as large as it fits into the place."""
    return max(shape) * min(wide / shape[0], high / shape[1])


def shape_of(data, base):
    """(width, height) of what one sees of a base's picture, to any scale."""
    if known := _large().get(base):
        return known[0]
    try:
        left, top, right, bottom = _visible(item_art_ref(data.base_art(base) if base in data.bases else base))
    except (OSError, KeyError, ValueError, TypeError):
        return 1, 1
    return right - left, bottom - top


def side_by_side(shapes, wide, high, gap):
    """Pictures of these shapes in one place, each with a place of its own: [(right of the middle, below it, width,
    height), ...]. In a row, one below the other or one above two, whichever leaves the smallest of them largest."""
    best, found = 0, []
    count = len(shapes)
    for rows in ((count,), *(((1, count - 1),) if count > 2 else ()), (1,) * count):
        tall, places = (high - gap * (len(rows) - 1)) / len(rows), []
        each = (wide - gap * (max(rows) - 1)) / max(rows)
        for line, length in enumerate(rows):
            places += [((place - (length - 1) / 2) * (each + gap), (line - (len(rows) - 1) / 2) * (tall + gap), each, tall)
                       for place in range(length)]
        smallest = min((min(each / shape[0], tall / shape[1]) ** 2 * shape[0] * shape[1] for shape in shapes), default=0)
        if smallest > best * 1.05:
            best, found = smallest, places
    return found


def in_rows(rows, wide, high, gap):
    """Rows of pictures of these shapes in one place, as large as they fit, those of a row equally high: [(right of the
    middle, below it, width, height), ...]."""
    room = (high - gap * (len(rows) - 1)) / len(rows)
    ratios = [[shape[0] / shape[1] for shape in row] for row in rows]
    heights = [min(room, (wide - gap * (len(row) - 1)) / sum(row)) for row in ratios]
    down, found = -(sum(heights) + gap * (len(rows) - 1)) / 2, []
    for row, tall in zip(ratios, heights):
        right = -(tall * sum(row) + gap * (len(row) - 1)) / 2
        for ratio in row:
            found.append((right + ratio * tall / 2, down + tall / 2, ratio * tall, tall))
            right += ratio * tall + gap
        down += tall + gap
    return found


@lru_cache(maxsize=1)
def _large():
    """{base: (its shape, its sizes)} of the pack with the client's own pictures."""
    from poe2_build_art import _finder_pack

    try:
        return {name: (tuple(row["shape"]), tuple(row["sizes"])) for name, row in _finder_pack()[1]["pictures"].items()}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


@lru_cache(maxsize=2048)
def _visible(ref):
    """What of a square picture of the art pack is not clear: (left, top, right, bottom) as shares of its side."""
    read_pack, key = _source(ref)
    images = _pixels(key, read_pack)
    side = max(images)
    shown = bytes(value > 24 for value in range(256))
    alpha = bytes(images[side][3::4]).translate(shown)
    rows = [int.from_bytes(alpha[row * side:(row + 1) * side], "big") for row in range(side)]
    drawn = [index for index, row in enumerate(rows) if row]
    if not drawn:
        return 0, 0, 1, 1
    across = 0
    for row in rows:
        across |= row
    columns = [index for index, value in enumerate(across.to_bytes(side, "big")) if value]
    return columns[0] / side, drawn[0] / side, (columns[-1] + 1) / side, (drawn[-1] + 1) / side


def fitted(master, data, base, wide, high, quick=False):
    """(the picture of a base as large as it fits into a place of this size, how far its middle lies right of and below
    what one sees of it). (None, 0, 0) without a picture. quick: a small one may be a little smaller than its place too, so
    that a page of many has none to scale; in a list it would stand out beside its neighbours."""
    if known := _large().get(base):
        shape, sizes = known
        side = fitting(shape, wide, high)
        stored = max((size for size in sizes if size <= side + 1), default=0)  # one pixel is rounding
        if stored >= side * (QUICK if quick else NEAR if side > 96 else 1) or quick and side > sizes[-1]:
            return build_icon(master, f"finder/{base}/{stored}", stored, limit=stored), 0, 0
        if side > 96 or base in OWN_ART:
            stored = min((size for size in sizes if size >= side), default=sizes[-1])
            return build_icon(master, f"finder/{base}/{stored}", round(side), limit=round(side)), 0, 0
    return fitted_ref(master, item_art_ref(data.base_art(base) if base in data.bases else base), wide, high)


def fitted_ref(master, ref, wide, high):
    """The same for any picture of the Runbook, by what of it is not clear."""
    if not ref:
        return None, 0, 0
    try:
        left, top, right, bottom = _visible(ref)
    except (OSError, KeyError, ValueError):
        return None, 0, 0
    side = max(1, round(min(wide / (right - left), high / (bottom - top))))
    photo = build_icon(master, ref, side, limit=max(side, 108))
    return photo, round((.5 - (left + right) / 2) * side), round((.5 - (top + bottom) / 2) * side)
