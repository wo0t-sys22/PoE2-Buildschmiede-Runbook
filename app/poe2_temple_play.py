"""How a farm is played where the map is not the point but what one builds: Atziri's Temple (Fabi, 27.12.2026: "es gibt
genau zwei wirkliche Strategien", the rush to Atziri and the snake).

A strategy of poe2_farming_strategies.json says it in "play": its steps in order, what never to do, notes one has to
know before starting, and the temple as a grid of 9 × 9 tiles as on the Temple Console. The rooms behind the grid's
letters stand in poe2_temple_rooms.json (names and tiers from the client). play_view() reads it without Tk; draw_grid()
paints the grid on any LookCanvas, so the Farm card and the Atlas planner show the same one.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from poe2_build_art import build_icon
from poe2_farming_strategies import text as data_text
from poe2_language import display_label
from poe2_overlay_theme_art import mix_color

ROOMS_PATH = Path(__file__).with_name("poe2_temple_rooms.json")
SIZE = 9  # the Temple Console's tiles a side; the entrance is the middle one of the lowest row
TOKEN = re.compile(r"([A-Z])([1-4]?)(\+?)$")
PATHS = {"path", "entrance"}  # tiles one walks through: drawn as a road, not as a room
ROOM, ROAD, LINE = "#ffffff", "#c9b28c", "#f6a08a"  # a room's tile (lightened), the road, the snake
TEXT = {
    "steps": ("Ablauf", "Ablauf", "Steps"),
    "grid": ("Raster", "Raster", "Grid"),
    "maps": ("Maps", "Maps", "Maps"),
    "do": ("bauen, laufen", "bauen, laufen", "build, run"),
    "how": ("So spielst du den Tempel", "So spielst du den Temple", "How to play the Temple"),
    "tier": ("Level {tier}", "Tier {tier}", "Tier {tier}"),
    "medallion": ("Level {tier}, dazu Quipolatls Medaillon", "Tier {tier}, dazu Quipolatl's Medallion",
                  "Tier {tier}, plus Quipolatl's Medallion"),
    "place": ("Raum {number} der Schlange", "Room {number} der Snake", "Room {number} of the snake"),
    "tiers": ("Name je Level", "Name je Tier", "Name by tier"),
    "source": ("Quelle: {source}", "Quelle: {source}", "Source: {source}"),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


@lru_cache(maxsize=1)
def load_rooms():
    return json.loads(ROOMS_PATH.read_text(encoding="utf-8"))["rooms"]


def tiles(grid):
    """{(x, y): (letter, tier or 0, whether Quipolatl's Medallion goes on it)} of a grid; "." is an empty tile."""
    found = {}
    for y, row in enumerate(grid["rows"]):
        for x, token in enumerate(row.split()):
            if token != "." and (part := TOKEN.match(token)):
                found[x, y] = part[1], int(part[2] or 0), bool(part[3])
    return found


def chain(grid):
    """The tiles of the snake in order, from the entrance to the Architect."""
    return [(int(place[0]), int(place[1])) for place in grid.get("chain", ())]


def room_name(letter, language):
    """A room by the client's name: German for de, English for hybrid and en."""
    name = load_rooms()[letter]["name"]
    return data_text(name if "hybrid" in name else {**name, "hybrid": name["en"]}, language)


def _tile(letter, tier, medallion, number, language):
    """What stands behind a tile: (title, [lines])."""
    room, lines = load_rooms()[letter], []
    if tier:
        lines.append(text("medallion" if medallion else "tier", language, tier=tier))
    if number:
        lines.append(text("place", language, number=number))
    if room.get("levels"):
        game = "de" if language == "de" else "en"
        lines.append(text("tiers", language) + ": " + ", ".join(
            f"{names[game]} ({step})" for step, names in sorted(room["levels"].items())))
    return room_name(letter, language), lines


def grid_view(grid, language):
    """The grid for drawing: {"cells": {(x, y): cell}, "chain": [(x, y)], "top": cell or None, "note": text, "legend":
    [(name, art, kind)]}; a cell is {"art", "kind", "title", "lines"}. The legend names the tiles of a grid that has few
    kinds; the snake's rooms carry their pictures of the Temple Console and their name under the pointer."""
    rooms, order = load_rooms(), {place: number for number, place in enumerate(chain(grid), 1)}

    def cell(letter, tier=0, medallion=False, number=0):
        title, lines = _tile(letter, tier, medallion, number, language)
        return {"letter": letter, "art": rooms[letter].get("art", ""), "kind": rooms[letter].get("kind", "room"),
                "title": title, "lines": lines}

    cells = {place: cell(*found, order.get(place, 0)) for place, found in tiles(grid).items()}
    letters = [grid["top"]] if grid.get("top") else []
    letters += [found["letter"] for found in cells.values()]
    kinds = list(dict.fromkeys(letters))
    legend = [(room_name(letter, language), rooms[letter].get("art", ""), rooms[letter].get("kind", "room"))
              for letter in kinds] if len(kinds) <= 6 else []
    return {"cells": cells, "chain": list(order), "top": cell(grid["top"]) if grid.get("top") else None,
            "note": data_text(grid.get("note"), language), "legend": legend}


def play_view(entry, language):
    """What a strategy's "play" says in the language, None for a farm that is only maps: its place's id, name and
    picture, the steps [(title, text, [(room, art)])], what never to do (title, [lines]) or None, the notes [(label,
    text)], the grid (grid_view), the grids by name when one stands before it, and where it comes from."""
    play = entry.get("play")
    if not play:
        return None
    rooms = load_rooms()

    def shown(letters):
        return [(room_name(letter, language), rooms[letter].get("art", "")) for letter in letters
                if rooms[letter].get("art")]

    avoid, grid = play.get("avoid"), grid_view(play["grid"], language)
    grids = [(data_text(play["before"]["label"], language), grid_view(play["before"], language)),
             (data_text(play["grid"]["label"], language), grid)] if play.get("before") else []
    return {
        "id": play["id"], "label": data_text(play["label"], language), "art": play["art"],
        "title": text("how", language),
        "steps": [(data_text(step["title"], language), data_text(step["text"], language), shown(step.get("rooms", "")))
                  for step in play["steps"]],
        "avoid": (data_text(avoid["title"], language), [data_text(line, language) for line in avoid["lines"]])
        if avoid else None,
        "notes": [(data_text(note["label"], language), data_text(note["text"], language))
                  for note in play.get("notes", ())],
        "grid": grid, "grids": grids,
        "source": text("source", language, source=entry["sources"][0]["label"]),
    }


def played_at(state, place, language):
    """(the strategy's name, its steps in a line each, what never to do or "") where the chosen strategy
    (AtlasTreeState) is played in this place, else None."""
    from poe2_farming_strategies import load_strategies, strategy
    entry = strategy(load_strategies(), state.strategy) if state is not None and state.strategy else None
    if not entry or entry.get("play", {}).get("id") != place:
        return None
    view = play_view(entry, language)
    return (data_text(entry["title"], language), [title for title, _text, _rooms in view["steps"]],
            view["avoid"][0] if view["avoid"] else "")


def validate_play(entry):
    """What does not fit in a strategy's "play", as readable lines; [] when it is fine or there is none."""
    play = entry.get("play")
    if not play:
        return []
    rooms, problems = load_rooms(), []

    def spoken(where, value):
        if not (isinstance(value, dict) and all(isinstance(value.get(key), str) and value[key].strip()
                                                for key in ("de", "hybrid", "en"))):
            problems.append(f"{where}: Text braucht de, hybrid und en")

    for key in ("id", "art"):
        if not isinstance(play.get(key), str) or not play[key]:
            problems.append(f"play.{key} fehlt")
    spoken("play.label", play.get("label"))
    if not play.get("steps"):
        problems.append("play.steps ist leer")
    for number, step in enumerate(play.get("steps", ()), 1):
        spoken(f"Schritt {number}", step.get("title"))
        spoken(f"Schritt {number}", step.get("text"))
        problems += [f"Schritt {number}: Raum {letter} unbekannt" for letter in step.get("rooms", "")
                     if letter not in rooms]
    for number, note in enumerate(play.get("notes", ()), 1):
        spoken(f"Hinweis {number}", note.get("label"))
        spoken(f"Hinweis {number}", note.get("text"))
    if play.get("avoid"):
        spoken("play.avoid", play["avoid"].get("title"))
        for line in play["avoid"].get("lines", ()):
            spoken("play.avoid", line)
    for key in ("before", "grid") if play.get("before") else ("grid",):
        if play.get("before"):
            spoken(f"play.{key}.label", play.get(key, {}).get("label"))
        problems += _validate_grid(f"play.{key}", play.get(key, {}), spoken)
    return problems + blocked_labs(*(tiles(play[key]) for key in ("before", "grid") if play.get(key, {}).get("rows")))


def blocked_labs(*stages):
    """Alchemy Labs that would reach tier 3 and block the snake (RsFearless 8:36, 25:05, 29:16): between two
    Thaumaturges, or upgraded with one beside it. Rooms of one stage still stand while the next one is built, and an
    upgrade stays: so each lab is looked at as every stage has it, with the Thaumaturges of all stages for
    neighbours."""
    thaumaturges = [{place for place, found in stage.items() if found[0] == "T"} for stage in stages]
    problems = []
    for stage, now in zip(stages, thaumaturges):
        for (x, y), (letter, tier, medallion) in stage.items():
            if letter != "L":
                continue
            around = {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)}
            beside = len(around & set().union(*thaumaturges))
            upgraded = medallion or tier > 1 + len(around & now)  # tier 1, and one more for each Thaumaturge
            if beside > 1:
                problems.append(f"Feld {x},{y}: Alchemielabor zwischen zwei Thaumaturgen")
            elif tier > 2 or upgraded and beside:
                problems.append(f"Feld {x},{y}: Alchemielabor auf Level 3")
    return sorted(set(problems))


def _validate_grid(name, grid, spoken):
    rooms, problems = load_rooms(), []
    rows = [row.split() for row in grid.get("rows", ())]
    if len(rows) != SIZE or any(len(row) != SIZE for row in rows):
        return [f"{name} hat nicht {SIZE} × {SIZE} Felder"]
    for y, row in enumerate(rows):
        for x, token in enumerate(row):
            part = TOKEN.match(token)
            if token == ".":
                continue
            if part is None or part[1] not in rooms:
                problems.append(f"Feld {x},{y}: {token} unbekannt")
            elif part[2] and part[2] not in rooms[part[1]].get("levels", {}):
                problems.append(f"Feld {x},{y}: {token} gibt es im Spiel nicht auf diesem Level")
    spoken(f"{name}.note", grid.get("note"))
    if grid.get("top") and grid["top"] not in rooms:
        problems.append(f"{name}.top: {grid['top']} unbekannt")
    line = chain(grid)
    if line:
        placed = {place for place, (letter, _tier, _medallion) in tiles(grid).items()
                  if rooms.get(letter, {}).get("kind", "room") == "room"}
        if set(line) != placed or len(line) != len(set(line)):
            problems.append(f"{name}.chain nennt nicht jeden Raum genau einmal")
        if any(abs(x - other) + abs(y - below) != 1 for (x, y), (other, below) in zip(line, line[1:])):
            problems.append(f"{name}.chain springt")
        # Bait or its path beside a room of the snake would close a loop; only the first room touches the entrance.
        problems += [f"{name}: {''.join(map(str, place))} berührt die Schlange" for place in tiles(grid)
                     if place not in placed and any(abs(place[0] - x) + abs(place[1] - y) == 1 for x, y in line[1:])]
    return problems


# Drawing -------------------------------------------------------------------------------------------------------------
def grid_height(grid, side):
    """The height of a grid side wide: a row more where Atziri's chamber stands above it."""
    return side * grid_rows(grid)


def grid_rows(grid):
    """How high a grid is for its width."""
    return (SIZE + (1 if grid["top"] else 0)) / SIZE


def draw_grid(canvas, x0, y0, side, grid, ground, *, sign=None, tile=None):
    """The temple as tiles from x0, y0, side pixels wide: rooms with the picture they have on the Temple Console, the
    road as a band, the snake as a bright line from room to room. sign(name, x, y, size) draws the entrance's arrow,
    tile(box, key, cell) puts the words behind a tile. Returns the bottom."""
    paint, pitch = canvas.paint, side / SIZE
    room = pitch * .84
    top = y0 + (pitch if grid["top"] else 0)
    floor, field = mix_color(ground, "#000000", .22), mix_color(ground, ROOM, .13)
    faint, road = mix_color(ground, ROOM, .035), mix_color(ground, ROAD, .42)
    paint.box(x0, top, x0 + side, top + side, round(pitch * .28), floor, over=ground, tags=("temple",))

    def middle(place):
        return x0 + (place[0] + .5) * pitch, top + (place[1] + .5) * pitch

    def band(start, end, wide, fill):
        (left, high), (right, low) = sorted((middle(start), middle(end)))
        paint.box(min(left, right) - wide / 2, min(high, low) - wide / 2, max(left, right) + wide / 2,
                  max(high, low) + wide / 2, wide / 2, fill, over=floor, tags=("temple",))

    cells, line = grid["cells"], grid["chain"]
    for y in range(SIZE):
        for x in range(SIZE):
            if (x, y) not in cells:
                cx, cy = middle((x, y))
                paint.box(cx - room / 2, cy - room / 2, cx + room / 2, cy + room / 2, round(room * .2), faint,
                          over=floor, tags=("temple",))
    ways = {place for place, cell in cells.items() if cell["kind"] in PATHS}
    for x, y in sorted(ways):
        for other in ((x + 1, y), (x, y + 1)):
            if other in ways:
                band((x, y), other, pitch * .42, road)
    if grid["top"]:
        highest = min((place for place in ways if place[1] == 0), default=(SIZE // 2, 0))
        band((SIZE // 2, -1), highest, pitch * .42, road)
    if line:
        # From the entrance's road into the first room and on to the Architect.
        door = next((place for place in ways if abs(place[0] - line[0][0]) + abs(place[1] - line[0][1]) == 1), None)
        for start, end in zip([door, *line] if door else line, line if door else line[1:]):
            band(start, end, pitch * .3, mix_color(floor, LINE, .8))

    def put(place, cell):
        cx, cy = middle(place)
        wide = room if place not in line else pitch * .74
        kind = cell["kind"]
        if kind != "path":
            fill = road if kind == "entrance" else mix_color(floor, ROOM, .07) if kind in ("junk", "any") else field
            paint.box(cx - wide / 2, cy - wide / 2, cx + wide / 2, cy + wide / 2, round(wide * .24), fill, over=floor,
                      tags=("temple",))
        if cell["art"]:
            shade = .55 if kind == "junk" else 1.0
            paint.image(build_icon(canvas, cell["art"], round(wide * .94), shade=shade, limit=224, zoom=1.2), cx, cy, tags=("temple",))
        elif kind == "entrance" and sign is not None:
            sign("up", cx, cy, pitch * .56)
        elif kind == "any":
            paint.disc(cx, cy, pitch * .22, mix_color(floor, ROOM, .34), over=floor, tags=("temple",))
        if tile is not None:
            tile((cx - pitch / 2, cy - pitch / 2, cx + pitch / 2, cy + pitch / 2), f"temple:{place[0]}:{place[1]}",
                 cell)

    for place, cell in cells.items():
        put(place, cell)
    if grid["top"]:
        put((SIZE // 2, -1), grid["top"])
    return top + side
