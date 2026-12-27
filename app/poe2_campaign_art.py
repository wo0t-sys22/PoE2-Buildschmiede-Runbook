"""The pictures of the campaign page "Intelligent (Modern)": round ones for the stations of an area's way and the
large one at the head (Fabi, 22.12.2026). Both are made by tools/import_campaign_art.py; a screenshot of our own
takes the place of the game's art there."""

from functools import lru_cache
import json
from pathlib import Path
import re

from poe2_build_art import knows_art

INDEX = Path(__file__).with_name("poe2_campaign_art.json")
PICTURES = Path(__file__).with_name("images") / "campaign"


@lru_cache(maxsize=1)
def _index():
    return json.loads(INDEX.read_text(encoding="utf-8"))


def _path(name):
    path = PICTURES / name if name else None
    return path if path and path.is_file() else None


def area_picture(ident):
    """The path of the picture for an area (the ID of its section), None without one."""
    return _path(_index()["areas"].get(ident))


def goal_picture(ident, station):
    """The picture of a goal of its own: the boss, or the way out of this area; None shows the area's picture."""
    goals = _index()["goals"]
    if station["to"]:
        return _path(goals.get(f"{ident}.{re.sub(r'[^a-z0-9]+', '-', station['to'].lower()).strip('-')}"))
    return _path(goals.get(station["ref"].replace(":", ".")))


def station_art(station):
    """The art reference of a station's round picture: its own, else that of its kind; "" keeps the HUD's sign."""
    return next((ref for name in (station["ref"], f"icon/{station['icon']}") if knows_art(ref := f"campaign/{name}")), "")
