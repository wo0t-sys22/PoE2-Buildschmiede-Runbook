"""Offline artwork shared by the build HUD and planner. Requires only Tcl/Tk."""

from array import array
from collections import OrderedDict
from functools import lru_cache
from itertools import compress
import json
import math
from operator import mul
from pathlib import Path
import re
import struct
import tkinter as tk
from zipfile import BadZipFile, ZipFile
import zlib

from poe2_hud_icons import hud_icon


PACK = Path(__file__).with_name("poe2_build_art.zip")
CURRENCY_PACK = PACK.with_name("poe2_currency_art.zip")
CLASS_PACK = PACK.with_name("poe2_class_art.zip")
TOPIC_PACK = PACK.with_name("poe2_topic_art.zip")
MARKET_PACK = PACK.with_name("poe2_market_art.zip")
MARKET_ITEM_PACK = PACK.with_name("poe2_market_item_art.zip")
ATLAS_PACK = PACK.with_name("poe2_atlas_art.zip")
# Icons of the game's interface from the client, e.g. the pencil of the Atlas planning mode (tools/add_topic_art.py).
UI_PACK = PACK.with_name("poe2_ui_art.zip")
# Stations of the campaign: the game's map symbols, portraits and quest items (tools/import_campaign_art.py).
CAMPAIGN_PACK = PACK.with_name("poe2_campaign_art.zip")
# The Atlas quests' own pictures (tools/import_quest_art.py).
QUEST_PACK = PACK.with_name("poe2_quest_art.zip")
# What the Atlas puts on a map: the client's icons of it (tools/build_map_content_lexicon.py).
MAP_CONTENT_PACK = PACK.with_name("poe2_map_content_art.zip")
# The Item-Finder's few large pictures of bases (tools/import_item_finder_art.py).
FINDER_PACK = PACK.with_name("poe2_item_finder_art.zip")
# Artwork of the switchable 1.0 preview (tools/import_preview.py); missing without app/preview.
PREVIEW_PACK = PACK.parent / "preview" / "poe2-1.0-art.zip"
# Symbols kept per Tk root. 256 were too few for a round through search, market, item check and planners: 475 were made
# small again each time, 2 s of the window standing still (night run 23.12.2026). After a round of 1500
# symbols that takes 32 MB more than before at 40 pixels, 111 MB more at 90.
_CACHE_LIMIT = 1500
# Ascendancy and class art is a faint background of the passive tree. A ref with this prefix shows the same
# picture opaque and lighter, so a small Lexicon picture stays visible on the dark panels.
PORTRAIT = "portrait:"
# The ascendancy view lays its art behind the tree as the website does: prepared at this side, softened and
# magnified by a whole factor. Pictures of a few hundred pixels then cost milliseconds without an image library.
BACKDROP_WORK = 112
# Share of the art over the tree's surface at the picture's centre; it fades out toward the edge.
BACKDROP_STRENGTH = .34
_BACKDROP_LIMIT = 6


@lru_cache(maxsize=1)
def _pack():
    # Opening a ZIP rereads its entire directory. Keep one read-only handle for
    # the process so drawing a viewport costs only the visible images.
    return _read_pack(PACK)


@lru_cache(maxsize=1)
def _currency_pack():
    if not CURRENCY_PACK.is_file():
        return None, {"refs": {}}
    return _read_pack(CURRENCY_PACK)


@lru_cache(maxsize=1)
def _class_pack():
    return _read_pack(CLASS_PACK)


@lru_cache(maxsize=1)
def _topic_pack():
    return _read_pack(TOPIC_PACK)


@lru_cache(maxsize=1)
def _market_pack():
    return _read_pack(MARKET_PACK)


@lru_cache(maxsize=1)
def _market_item_pack():
    return _read_pack(MARKET_ITEM_PACK)


@lru_cache(maxsize=1)
def _atlas_pack():
    return _read_pack(ATLAS_PACK)


@lru_cache(maxsize=1)
def _ui_pack():
    return _read_pack(UI_PACK)


@lru_cache(maxsize=1)
def _campaign_pack():
    return _read_pack(CAMPAIGN_PACK)


@lru_cache(maxsize=1)
def _quest_pack():
    return _read_pack(QUEST_PACK)


@lru_cache(maxsize=1)
def _map_content_pack():
    return _read_pack(MAP_CONTENT_PACK)


@lru_cache(maxsize=1)
def _finder_pack():
    return _read_pack(FINDER_PACK)


@lru_cache(maxsize=1)
def _preview_pack():
    return _read_pack(PREVIEW_PACK)


def _read_pack(path):
    archive = ZipFile(path)
    try:
        return archive, json.loads(archive.read("art-index.json"))
    except Exception:
        archive.close()
        raise


# Uniques the item pack lacks, with the picture the Runbook shows for them elsewhere (Fabi, 19.12.2026: the Heart of
# the Well showed its Diamond base in the item check and not its own picture in the lexicon).
EXTRA_ITEM_ART = {"heart of the well": "preview/unique/heart-of-the-well",
                  "herz des abgrunds": "preview/unique/heart-of-the-well"}


# What the key of a base has around the name of its picture: a runeforged base looks like its plain one, and the pack
# has the 1.0 bases with an older key's name ("Messer 1.0", poe2_lexicon.website_bases) by that name.
ART_KEY_EXTRAS = re.compile(r"^(?:runeforged|runemastered) | 1\.0$")
# Four bases whose key is the 1.0 name of another one: the pack has their pictures by their own 1.0 names. The other renamed
# bases (Greatbow, Arcane Raiment) are in it by their keys.
KEY_ART = {"messer": "kopis", "falchion": "slaughter blade", "dark blade": "falchion",
           "regalia longsword": "twilight longsword"}


def item_art_ref(name, base=""):
    """Resolve either a unique item or its base, in English or German. `name` is a name as the game has it now, `base` the
    catalogue's key: "Messer" alone is the Messer, as the key of a base it is the Kopis (KEY_ART). A caller that knows
    only the key gives it as both."""
    if isinstance(name, str) and (extra := EXTRA_ITEM_ART.get(name.strip().casefold())):
        return extra
    try:
        index = _pack()[1]["items"]
    except (BadZipFile, OSError, KeyError, ValueError):
        return ""
    name, base = (value.strip().casefold() if isinstance(value, str) else "" for value in (name, base))
    keys = ("" if name == base else name, KEY_ART.get(base, base))
    return next((index[known] for key in keys for known in (key, ART_KEY_EXTRAS.sub("", key)) if known in index), "")


def slot_art_ref(slot):
    """The picture of what lies in a slot of a build (poe2_build_loadout.ItemSlot): a unique's by its name, every other
    item's by its base's key, as the item cards do. Ten bases' names of now are the keys of others: a Greatbow showed the
    picture of the Double Limb Bow."""
    if slot.item is None:
        return item_art_ref(slot.base, slot.base) if slot.base else ""
    record = slot.item.record or {}
    plain = slot.base and (record.get("kind") or "base") in ("base", "unique base")
    name = slot.base if plain else record.get("name") or slot.item.name
    return item_art_ref(name, slot.base) or slot.item.icon or ""


# Items of the endgame with their picture elsewhere: the Barya is the client's coin on the campaign map, and the coin of
# the first trial is the same one (client 1.0.0.5.2, ItemVisualIdentity). The item pack holds the waystones by tier, the
# relics and the other coins (tools/import_client_sharp_art.py).
WAYSTONE_ART = "topics/waystones.webp"
UNIQUE_TABLET_ART = "topics/market/UniqueTablets"
BARYA_ART = "campaign/equipment.djinn_barya"


def endgame_art_ref(base, unique=False):
    """The picture of a waystone, tablet or Barya by its English base; "" for anything else (23.12.2026: the price
    check headed them without a picture)."""
    if ref := item_art_ref(base):
        return ref
    if base.startswith("Waystone (Tier "):
        return WAYSTONE_ART
    if base in ("Djinn Barya", "Test of Strength Barya"):
        return BARYA_ART
    if not base.endswith(" Tablet"):
        return ""
    return UNIQUE_TABLET_ART if unique else market_item_art_ref(base.casefold())


def market_item_art_ref(name, source=""):
    """Prefer the website's per-row image before looking up an unambiguous item name."""
    try:
        index = _market_item_pack()[1]
        ref = "market/" + source
        if ref in index["refs"]:
            return ref
        return index.get("items", {}).get(name, "")
    except (BadZipFile, KeyError, OSError, ValueError):
        return ""


@lru_cache(maxsize=128)
def _pixels(key, read_pack=_pack):
    name = "rgba/" + key
    archive = read_pack()[0]
    if read_pack is _pack and name not in archive.NameToInfo:
        archive = _currency_pack()[0]
        if archive is None:
            raise KeyError(name)
    data = archive.read(name)
    count = data[0]
    sizes = struct.unpack_from(f">{count}H", data, 1)
    offset = 1 + 2 * count
    has_alpha = data[offset]
    palette_start = offset + 1
    index_start = palette_start + 768
    pixel_count = sum(size * size for size in sizes)
    alpha_start = index_start + pixel_count
    if not sizes or len(data) != alpha_start + (pixel_count if has_alpha else 0):
        raise ValueError("Invalid build artwork")
    indices = data[index_start:alpha_start]
    rgba = bytearray(pixel_count * 4)
    for channel in range(3):
        table = palette_start + channel * 256
        rgba[channel::4] = indices.translate(data[table:table+256])
    rgba[3::4] = data[alpha_start:] if has_alpha else b"\xff" * pixel_count
    view = memoryview(rgba)
    offset = 0
    images = {}
    for size in sizes:
        end = offset + 4 * size * size
        images[size] = view[offset:end]
        offset = end
    return images


def _positions(source, target):
    # Half-pixel mapping aligns image centres, including on odd UI scales.
    coordinates = [min(source - 1, max(0, (i + .5) * source / target - .5)) for i in range(target)]
    return [(int(pos), min(source - 1, int(pos) + 1), round(256 * (pos - int(pos)))) for pos in coordinates]


def _weigh(line, positions, length):
    """Every target line from its two source lines, one after the other. A whole line is one integer, so its lanes are
    weighted in C."""
    known, parts = {}, []
    for first, second, share in positions:
        for number in (first, second):
            if number not in known:
                known[number] = int.from_bytes(line(number), "little")
        parts.append((known[first] * (256 - share) + known[second] * share).to_bytes(length, "little"))
    return b"".join(parts)


def _weigh_area(lanes, across, down):
    """An area of four 32-bit lanes per pixel in the target size, column by column: the first two lanes of every pixel
    and the last two. across and down are the _positions of its columns and rows."""
    wide, high = 16 * (across[-1][1] + 1), 8 * len(down)
    rows = memoryview(_weigh(lambda y: lanes[y * wide:(y + 1) * wide], down, wide)).cast("Q")
    return [_weigh(lambda x: rows[2 * x + pair::wide // 8].tobytes(), across, high) for pair in (0, 1)]


def _drawn_part(blank, positions):
    """What the target lines with something of the picture in them need: (first source line, one past the last, their
    positions from there on, first target line). blank(line): whether a source line is empty."""
    drawn = [line for line in range(positions[-1][1] + 1) if not blank(line)]
    kept = [n for n, (first, second, _) in enumerate(positions) if drawn and second >= drawn[0] and first <= drawn[-1]]
    if not kept:
        return None
    top, part = kept[0], positions[kept[0]:kept[-1] + 1]
    start = part[0][0]
    return start, part[-1][1] + 1, [(first - start, second - start, share) for first, second, share in part], top


def _resize(pixels, source, target):
    """Bilinear interpolation with premultiplied alpha, from a filtered mip.

    Pixel by pixel this was the largest single cost of the big windows (night run 24.12.2026). Whole rows and columns are
    weighted at once instead, to the bit the same picture: where all four source pixels are opaque a colour is 255 times
    the mix of theirs, so a whole plane is divided at once, and only the pixels along soft edges are divided by their
    alpha one at a time. The clear margin of an item's picture, half of it and more for a narrow one, stays out of all
    that (night run 30.12.2026)."""
    pixels, positions, result = bytes(pixels), _positions(source, target), bytearray(4 * target * target)
    alpha, clear = pixels[3::4], bytes(source)
    rows = _drawn_part(lambda y: alpha[y * source:(y + 1) * source] == clear, positions)
    columns = rows and _drawn_part(lambda x: alpha[x::source] == clear, positions)
    if not columns:
        return result
    (y0, y1, down, top), (x0, x1, across, left) = rows, columns
    if (x1 - x0) * (y1 - y0) < source * source:
        pixels = b"".join([pixels[4 * (y * source + x0):4 * (y * source + x1)] for y in range(y0, y1)])
        alpha = pixels[3::4]
    height, count = len(down), len(across) * len(down)
    lanes = bytearray(4 * len(pixels))
    lanes[12::16] = alpha
    if whole := alpha.count(255) == len(alpha):
        for k in range(3):
            lanes[4 * k::16] = pixels[k::4]
    else:
        values = memoryview(lanes).cast("I")
        for k in range(3):
            values[k::4] = array("I", map(mul, pixels[k::4], alpha))
    pairs = _weigh_area(lanes, across, down)
    mixed = [int.from_bytes(pair, "little") for pair in pairs]
    half = int.from_bytes(b"\0\x80\0\0" * (2 * count), "little")
    shades = (pairs[1] if whole else (mixed[1] + half).to_bytes(8 * count, "little"))[6::8]
    if not whole:
        # A lane of the mixed alpha is 0 where nothing is drawn and 255 · 65536 between opaque pixels. One more reaches
        # the fourth byte of the lane from there on.
        def reaches(least):
            step = int.from_bytes((0x1000000 - least).to_bytes(4, "little") * (2 * count), "little")
            return (mixed[1] + step).to_bytes(8 * count, "little")[7::8]
        drawn, opaque = reaches(1), reaches(255 * 65536)
        cover = bytearray(8 * count)
        for k in range(8):
            cover[k::8] = opaque
        plain = int.from_bytes(cover, "little") * 255
        mixed = [(pair & plain) // 255 for pair in mixed]
    rounded = [(pair + half).to_bytes(8 * count, "little") for pair in mixed]
    planes = [rounded[0][2::8], rounded[0][6::8], rounded[1][2::8], shades]
    if not whole:
        soft = (int.from_bytes(drawn, "little") ^ int.from_bytes(opaque, "little")).to_bytes(count, "little")
        if any(soft):
            first, second = (memoryview(pair).cast("I") for pair in pairs)
            red, green, blue = planes[:3] = [bytearray(plane) for plane in planes[:3]]
            for spot, r, g, b, share in zip(compress(range(count), soft), *(
                    compress(plane, soft) for plane in (first[::2], first[1::2], second[::2], second[1::2]))):
                even = share >> 1
                red[spot], green[spot], blue[spot] = (r + even) // share, (g + even) // share, (b + even) // share
    start, stop, step = 4 * (top * target + left), 4 * (top + height) * target, 4 * target
    for k, plane in enumerate(planes):
        for x in range(len(across)):
            result[start + 4 * x + k:stop:step] = plane[x * height:(x + 1) * height]
    return result


def _png(pixels, size):
    stride = size * 4
    return _png_rows([pixels[n:n+stride] for n in range(0, len(pixels), stride)], size, 6)


def _png_rows(rows, width, colour_type):
    """PNG of 8-bit rows: colour type 6 for RGBA, 2 for RGB."""
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    data = b"".join(b"\0" + bytes(row) for row in rows)
    header = struct.pack(">2I5B", width, len(rows), 8, colour_type, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(data, 1)) + chunk(b"IEND", b"")


def _shade(pixels, factor):
    """Darken the colour channels and keep alpha: Tk canvas items have no opacity of their own."""
    table = bytes(round(value * factor) for value in range(256))
    result = bytearray(pixels)
    for channel in range(3):
        result[channel::4] = result[channel::4].translate(table)
    return result


@lru_cache(maxsize=32)
def _circle_mask(size):
    """Coverage of a disc filling the square, with a soft one-pixel edge."""
    centre, radius = (size - 1) / 2, size / 2
    return bytes(max(0, min(255, round(255 * (radius + .5 - math.hypot(x - centre, y - centre)))))
                 for y in range(size) for x in range(size))


def _portrait(pixels):
    """Raise the faintest-to-strongest alpha of tree background art to full cover and light the colours by 30%."""
    top = max(pixels[3::4]) or 255
    result = bytearray(pixels)
    result[3::4] = result[3::4].translate(bytes(min(255, round(value * 255 / top)) for value in range(256)))
    light = bytes(min(255, round(value * 1.3)) for value in range(256))
    for channel in range(3):
        result[channel::4] = result[channel::4].translate(light)
    return result


def _crop_middle(pixels, source, side):
    """The middle side × side square of a square picture of source pixels."""
    start = (source - side) // 2
    stride = source * 4
    return b"".join(bytes(pixels[(start + row) * stride + start * 4:(start + row) * stride + (start + side) * 4])
                    for row in range(side))


def _clip_circle(pixels, size):
    """Round artwork the way the website clips it: Tk cannot clip images itself."""
    result, mask = bytearray(pixels), _circle_mask(size)
    alphas = result[3::4]
    result[3::4] = mask if alphas.count(255) == len(alphas) else bytes(
        alpha * cover // 255 for alpha, cover in zip(alphas, mask))
    return result


def _source(ref):
    """The pack reader and picture key of an art reference; no key for unknown art."""
    if ref.startswith("art/classes/"):
        read_pack = _class_pack
    elif ref.startswith("market/"):
        read_pack = _market_item_pack
    elif ref.startswith("topics/"):
        read_pack = _topic_pack
    elif ref.startswith("atlas/"):
        read_pack = _atlas_pack
    elif ref.startswith("preview/"):
        read_pack = _preview_pack
    elif ref.startswith("ui/"):
        read_pack = _ui_pack
    elif ref.startswith("campaign/"):
        read_pack = _campaign_pack
    elif ref.startswith("quests/"):
        read_pack = _quest_pack
    elif ref.startswith("mapcontent/"):
        read_pack = _map_content_pack
    elif ref.startswith("finder/"):
        read_pack = _finder_pack
    else:
        read_pack = _pack
    try:
        key = read_pack()[1]["refs"].get(ref)
        if not key and read_pack is _topic_pack:
            read_pack = _market_pack
            key = read_pack()[1]["refs"].get(ref)
        if not key and ref.startswith("currency/"):
            key = _currency_pack()[1]["refs"].get(ref)
    except (BadZipFile, KeyError, OSError, ValueError):
        return read_pack, None
    return read_pack, key


def knows_art(ref):
    """Whether a pack holds this reference."""
    return bool(_source(ref)[1])


def icon_png(ref, size=32, *, limit=108):
    """The PNG of a square picture as build_icon makes it (no shade, circle or zoom), without Tk: a picture made in
    another thread than Tk's (the Runeshape book's column, poe2_runeshape.BookIcons). None for unknown art; a ref
    that is no picture of the Runbook's packs (a web address) is never fetched."""
    if not ref or not isinstance(ref, str) or ref.startswith(PORTRAIT):
        return None
    read_pack, key = _source(ref)
    if not key:
        return None
    size = max(1, min(limit, int(size)))
    try:
        images = _pixels(key, read_pack)
        source = next((k for k in images if k >= size), max(images))
        return _png(images[source] if source == size else _resize(images[source], source, size), size)
    except (OSError, BadZipFile, KeyError, ValueError, struct.error):
        return None


def _fitted(key, read_pack, size, zoom):
    """The pixels of a picture in its size, before it is darkened or cut round."""
    images = _pixels(key, read_pack)
    if zoom > 1:
        source = max(images)
        side = max(1, round(source / zoom))
        pixels = _crop_middle(images[source], source, side)
        return pixels if side == size else _resize(pixels, side, size)
    source = next((k for k in images if k >= size), max(images))
    return bytes(images[source]) if source == size else _resize(images[source], source, size)


# The crafting bench shows a currency dark until it can be used and light from then on: only the light changes, so the
# last pictures stay in their size (night run 24.12.2026). At most 8 MB.
_kept = lru_cache(maxsize=128)(_fitted)


def build_icon(master, ref, size=32, *, shade=1.0, circle=False, limit=None, zoom=1.0):
    """Return a filtered square PhotoImage; unknown art stays optional.

    shade < 1 darkens the colours, circle cuts the picture to a disc. A PORTRAIT ref shows faint art opaque. `limit`
    lifts the largest size, for a picture that leads a window on a 4K screen. zoom > 1 shows only the middle of the
    picture, so a scene or an emblem with a margin fills its disc (Fabi, 18.12.2026).
    """
    if not ref or not isinstance(ref, str):
        return None
    portrait = ref.startswith(PORTRAIT)
    ref = ref.removeprefix(PORTRAIT)
    read_pack, key = _source(ref)
    if not key:
        return None
    limit = limit or (224 if ref.startswith("art/tree/") else 108)
    size = max(1, min(limit, int(size)))
    root = master._root()
    cache = getattr(root, "_poe2_build_icon_cache", None)
    if cache is None:
        root._poe2_build_icon_cache = cache = OrderedDict()
    zoom = max(1.0, float(zoom or 1))
    entry = key, size, shade, circle, portrait, zoom
    if entry not in cache:
        try:
            pixels = (_kept if size <= 128 else _fitted)(key, read_pack, size, zoom)
            if portrait:
                pixels = _portrait(pixels)
            if shade < 1:
                pixels = _shade(pixels, max(0.0, shade))
            if circle:
                pixels = _clip_circle(pixels, size)
            cache[entry] = tk.PhotoImage(master=root, data=_png(pixels, size), format="png")
        except (tk.TclError, OSError, BadZipFile, KeyError, ValueError, struct.error):
            return None
        if len(cache) > _CACHE_LIMIT:
            cache.popitem(last=False)
    cache.move_to_end(entry)
    return cache[entry]


def cover_icon(master, ref, width, height, radius=0):
    """The middle of a square picture as a wide one with round corners, such as a master beside his choices; None for
    unknown art."""
    if not ref or not isinstance(ref, str):
        return None
    read_pack, key = _source(ref)
    if not key:
        return None
    width, height, radius = max(1, int(width)), max(1, int(height)), max(0, int(radius))
    root = master._root()
    cache = root.__dict__.setdefault("_poe2_cover_cache", OrderedDict())
    entry = key, width, height, radius
    if entry not in cache:
        try:
            images = _pixels(key, read_pack)
            side = max(width, height)
            source = next((size for size in images if size >= side), max(images))
            pixels = images[source] if source == side else _resize(images[source], source, side)
            left, top, stride = (side - width) // 2, (side - height) // 2, side * 4
            rows = [bytearray(pixels[(top + row) * stride + left * 4:(top + row) * stride + (left + width) * 4])
                    for row in range(height)]
            for row in range(min(radius, height)):
                for column in range(min(radius, width)):
                    away = math.hypot(radius - .5 - column, radius - .5 - row)
                    cover = max(0, min(255, round(255 * (radius + .5 - away))))
                    if cover < 255:
                        for line in (rows[row], rows[height - 1 - row]):
                            for at in (4 * column + 3, 4 * (width - 1 - column) + 3):
                                line[at] = line[at] * cover // 255
            cache[entry] = tk.PhotoImage(master=root, data=_png_rows(rows, width, 6), format="png")
        except (tk.TclError, OSError, BadZipFile, KeyError, ValueError, struct.error):
            return None
        if len(cache) > 24:
            cache.popitem(last=False)
    cache.move_to_end(entry)
    return cache[entry]


@lru_cache(maxsize=64)
def _visible_square(key, read_pack):
    """The square of a picture without its clear edge: (pixels, side)."""
    images = _pixels(key, read_pack)
    source = max(images)
    pixels = images[source]
    rows = [pixels[row * source * 4 + 3:(row + 1) * source * 4:4] for row in range(source)]
    drawn = [index for index, row in enumerate(rows) if max(row) > 24]
    if not drawn:
        return pixels, source
    columns = [index for index in range(source) if any(rows[row][index] > 24 for row in drawn)]
    top, left = drawn[0], columns[0]
    high, wide = drawn[-1] - top + 1, columns[-1] - left + 1
    side = min(source, max(high, wide))
    top = max(0, min(source - side, top - (side - high) // 2))
    left = max(0, min(source - side, left - (side - wide) // 2))
    return b"".join(bytes(pixels[((top + row) * source + left) * 4:((top + row) * source + left + side) * 4])
                    for row in range(side)), side


def snug_icon(master, ref, size, *, limit=420):
    """A picture without its clear edge, so it fills its tile: a Tablet of the Atlas planner. None for unknown art."""
    if not ref or not isinstance(ref, str):
        return None
    read_pack, key = _source(ref)
    if not key:
        return None
    size = max(1, min(limit, int(size)))
    root = master._root()
    cache = root.__dict__.setdefault("_poe2_snug_cache", OrderedDict())
    if (key, size) not in cache:
        try:
            pixels, side = _visible_square(key, read_pack)
            cache[key, size] = tk.PhotoImage(master=root, format="png",
                                             data=_png(pixels if side == size else _resize(pixels, side, size), size))
        except (tk.TclError, OSError, BadZipFile, KeyError, ValueError, struct.error):
            return None
        if len(cache) > 48:
            cache.popitem(last=False)
    cache.move_to_end((key, size))
    return cache[key, size]


def disc_icon(master, size, colour):
    """A filled disc with a soft edge, as the ground of a composed tree node."""
    size = max(1, int(size))
    try:
        red, green, blue = (int(colour[i:i+2], 16) for i in (1, 3, 5))
        pixels = bytearray(size * size * 4)
        for channel, value in enumerate((red, green, blue)):
            pixels[channel::4] = bytes((value,)) * (size * size)
        pixels[3::4] = _circle_mask(size)
        return tk.PhotoImage(master=master._root(), data=_png(bytes(pixels), size), format="png")
    except (tk.TclError, ValueError, TypeError, IndexError):
        return None


@lru_cache(maxsize=4)
def _fade_mask(size):
    """Cover of the backdrop, as the website's radial mask: full in the middle, gone before the square's edge,
    so that softening carries no colour onto the edge."""
    centre, radius = (size - 1) / 2, size / 2
    return bytes(round(255 * min(1, max(0, (.88 - math.hypot(x - centre, y - centre) / radius) / .48)))
                 for y in range(size) for x in range(size))


def _fade(pixels, size, background, strength):
    """RGB rows of the art over an opaque background, slightly greyed and fading out toward the edge."""
    ground = [int(background[i:i+2], 16) for i in (1, 3, 5)]
    # Tree art is stored faint; scaling to its strongest alpha makes every picture equally present.
    top = max(pixels[3::4]) or 255
    mask = _fade_mask(size)
    rows = []
    for y in range(size):
        row = bytearray(size * 3)
        for x in range(size):
            index = y * size + x
            source = 4 * index
            weight = pixels[source + 3] * mask[index] * strength / (top * 255)
            if not weight:
                row[3*x:3*x+3] = bytes(ground)
                continue
            red, green, blue = pixels[source:source + 3]
            grey = (red * 3 + green * 6 + blue) / 10
            for channel, (value, base) in enumerate(zip((red, green, blue), ground)):
                value += (grey - value) * .25
                row[3*x + channel] = max(0, min(255, round(base + (value - base) * weight)))
        rows.append(bytes(row))
    return rows


def _soften(rows):
    """One pass of a [1 2 1] filter along and across RGB rows.

    Each row is summed as one integer: the quarter, half and quarter parts of a byte never pass 255, so no
    carry reaches the neighbouring byte. The half takes what the quarters round off, so an even area keeps
    its exact colour and the picture's edge stays the surface's.
    """
    quarter = bytes(v // 4 for v in range(256))
    half = bytes(v - 2 * (v // 4) for v in range(256))

    def mix(before, row, after):
        total = (int.from_bytes(before.translate(quarter), "big") + int.from_bytes(row.translate(half), "big")
                 + int.from_bytes(after.translate(quarter), "big"))
        return total.to_bytes(len(row), "big")

    rows = [mix(row[:3] + row[:-3], row, row[3:] + row[-3:]) for row in rows]
    last = len(rows) - 1
    return [mix(rows[max(0, n - 1)], row, rows[min(last, n + 1)]) for n, row in enumerate(rows)]


def _magnify(rows, width, factor):
    """Linear interpolation of RGB rows by a whole factor; the result has (width - 1) * factor pixels a side.

    Each output column and row blends two neighbours with fixed weights per step, summed as one integer per row.
    The second share is rounded up where the first is rounded down: their sum stays below 256, and an even
    area keeps its colour.
    """
    if factor <= 1:
        return rows
    lower = [bytes(v * (factor - step) // factor for v in range(256)) for step in range(factor)]
    upper = [bytes(v - share for v, share in enumerate(table)) for table in lower]
    span = (width - 1) * 3

    def blend(first, second, step):
        total = (int.from_bytes(first.translate(lower[step]), "big")
                 + int.from_bytes(second.translate(upper[step]), "big"))
        return total.to_bytes(len(first), "big")

    wide = []
    for row in rows:
        out = bytearray(span * factor)
        for step in range(factor):
            mixed = blend(row[:span], row[3:], step)
            for channel in range(3):
                out[3 * step + channel::3 * factor] = mixed[channel::3]
        wide.append(bytes(out))
    return [blend(upper, lower, step) for upper, lower in zip(wide, wide[1:]) for step in range(factor)]


def backdrop_icon(master, ref, size, background, *, strength=BACKDROP_STRENGTH):
    """Class or ascendancy art as the dimmed ground of its tree, at least `size` pixels a side.

    The picture fades into `background` toward its edge, so its square never shows. It is softened before it is
    magnified; a small portrait is softened more, since its pixels would otherwise show as blocks.
    """
    if not ref or not isinstance(ref, str):
        return None
    read_pack, key = _source(ref.removeprefix(PORTRAIT))
    if not key:
        return None
    try:
        images = _pixels(key, read_pack)
        largest = max(images)
        work = min(BACKDROP_WORK, largest)
        # Whole steps of magnification, never short of the side asked for: the art covers the view's height.
        factor = max(1, math.ceil(size / (work - 1)))
        root = master._root()
        cache = getattr(root, "_poe2_backdrop_cache", None)
        if cache is None:
            root._poe2_backdrop_cache = cache = OrderedDict()
        entry = key, work, factor, background, strength
        if entry not in cache:
            source = min(k for k in images if k >= work)
            pixels = images[source] if source == work else _resize(images[source], source, work)
            rows = _fade(pixels, work, background, strength)
            for _ in range(1 if largest > work else 3):
                rows = _soften(rows)
            rows = _magnify(rows, work, factor)
            side = len(rows)
            cache[entry] = tk.PhotoImage(master=root, data=_png_rows(rows, side, 2), format="png")
            if len(cache) > _BACKDROP_LIMIT:
                cache.popitem(last=False)
        cache.move_to_end(entry)
        return cache[entry]
    except (tk.TclError, OSError, BadZipFile, KeyError, ValueError, struct.error):
        return None


def _rgb(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def socket_icon(master, ref, size, *, ring, hollow, rim=.1, art=.72):
    """A rune socket as the game draws it: a dark hollow in a metal ring, with the socketed art inside.

    ref is the art of the rune, soul core or idol; "" draws an empty socket and None a filled one whose rune is
    unknown. ring and hollow are "#rrggbb" colours. rim and art are the ring's width and the art's size as parts
    of size; the hollow cuts the art. Edges are smoothed over 4 × 4 samples per pixel.
    """
    size = max(8, min(108, int(size)))
    root = master._root()
    cache = getattr(root, "_poe2_build_icon_cache", None)
    if cache is None:
        root._poe2_build_icon_cache = cache = OrderedDict()
    entry = "socket", ref, size, ring, hollow, rim, art
    if entry in cache:
        cache.move_to_end(entry)
        return cache[entry]
    inner = max(4, round(size * art))
    width = rim
    art = None
    if ref:
        read_pack, key = _source(ref)
        if key:
            try:
                images = _pixels(key, read_pack)
                source = next((k for k in images if k >= inner), max(images))
                art = images[source] if source == inner else _resize(images[source], source, inner)
            except (OSError, BadZipFile, KeyError, ValueError, struct.error):
                art = None
    metal, dark = _rgb(ring), _rgb(hollow)
    centre, outer = size / 2, size / 2 - .25
    rim = max(1.4, size * width)
    offset = (size - inner) // 2
    pixels = bytearray(size * size * 4)
    steps = (.125, .375, .625, .875)
    for y in range(size):
        for x in range(size):
            disc = hole = 0
            for sy in steps:
                for sx in steps:
                    distance = math.hypot(x + sx - centre, y + sy - centre)
                    disc += distance <= outer
                    hole += distance <= outer - rim
            if not disc:
                continue
            # Metal lit from above, the hollow darker towards its rim.
            light = 1.18 - .36 * (y + .5) / size
            depth = math.hypot(x + .5 - centre, y + .5 - centre) / max(1, outer - rim)
            shade = 1.0 - .35 * min(1, depth) ** 2
            colour = [min(255, round(channel * light)) for channel in metal]
            if hole:
                inside = [round(channel * shade) for channel in dark]
                if ref is None:
                    # A filled socket whose rune is unknown glows faintly in the metal's colour.
                    inside = [round(a * .7 + b * .3) for a, b in zip(inside, metal)]
                elif art is not None and offset <= x < offset + inner and offset <= y < offset + inner:
                    at = ((y - offset) * inner + x - offset) * 4
                    cover = art[at + 3] / 255
                    inside = [round(a * cover + b * (1 - cover)) for a, b in zip(art[at:at + 3], inside)]
                weight = hole / 16
                colour = [round(a * weight + b * (1 - weight)) for a, b in zip(inside, colour)]
            at = (y * size + x) * 4
            pixels[at:at + 4] = bytes((*colour, round(255 * disc / 16)))
    try:
        image = tk.PhotoImage(master=root, data=_png(pixels, size), format="png")
    except tk.TclError:
        return None
    cache[entry] = image
    if len(cache) > _CACHE_LIMIT:
        cache.popitem(last=False)
    return image


def gem_icon(master, ref, size, *, empty=False):
    """Keep gems aligned with unambiguous line symbols for missing art or free sockets."""
    if ref and not empty:
        image = build_icon(master, ref, size)
        if image is not None:
            return image
    root = master._root()
    placeholders = getattr(root, "_poe2_gem_placeholders", None)
    if placeholders is None:
        root._poe2_gem_placeholders = placeholders = {}
    key = ("empty_socket" if empty else "gem", max(1, min(108, int(size))))
    if key not in placeholders:
        placeholders[key] = hud_icon(root, *key, "#79818a")
    return placeholders[key]
