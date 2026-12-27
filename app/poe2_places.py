"""Areas of the endgame that are no Atlas map: Atziri's Temple, the Monastery of the Keepers, the Precursor Towers …

Each has an entry of its own (shared-data/lexicon-places.v1.json, built by tools/build_places.py), which the Lexicon
shows and the HUD opens by itself while the character is there. The client's area id tells which one it is: the names
repeat (two Precursor Towers, the Vaal Ruins of the campaign and of the endgame) and follow the client's language. An
area the campaign knows as well counts from ENDGAME_LEVEL on; below it keeps its campaign page.
"""

from functools import lru_cache
import json
from pathlib import Path

PLACES_FILE = Path(__file__).with_name("shared-data") / "lexicon-places.v1.json"
KIND = "place"  # the entry's kind, and server.AreaEvent.kind of an area that is neither a map nor the campaign
ENDGAME_LEVEL = 65


@lru_cache(maxsize=1)
def place_areas():
    """{client area id in lower case: id of its lexicon entry}."""
    entries = json.loads(PLACES_FILE.read_text(encoding="utf-8"))["entries"]
    return {area.casefold(): entry["id"] for entry in entries for area in entry.get("areas", ())}


@lru_cache(maxsize=1)
def place_names():
    """[(name, client area id)] of every place, in English and German; a page for several areas names them all."""
    entries = json.loads(PLACES_FILE.read_text(encoding="utf-8"))["entries"]
    return [(name, area) for entry in entries for area in entry.get("areas", ())
            for name in dict.fromkeys((entry.get("areaNames", {}).get(area) or entry["title"]).values())]


def place_id(area_id, level):
    """The lexicon id of the place an area is; None for any other area and below the endgame's levels."""
    if not area_id or (level or 0) < ENDGAME_LEVEL:
        return None
    return place_areas().get(str(area_id).casefold())


def place_here(status):
    """The lexicon id of the place the client log's location (server.get_location_status) names, None elsewhere."""
    if status.get("status") not in ("detected", "last_log_entry"):
        return None
    return place_id(status.get("area_id"), status.get("area_level"))
