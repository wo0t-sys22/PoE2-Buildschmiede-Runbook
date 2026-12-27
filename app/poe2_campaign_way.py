"""The way through a campaign area as 2 to 5 signs: Waypoint -> ritual altar -> Crowbell -> Ogham Farmlands.

Two kinds of areas follow a rule and need no entry of their own: Varric's battles (commander -> Varric -> treasury ->
camp), and areas whose compact rows ("Waypoint → Vermin Lord → Plaza of Patrons") already name the stations in
order. All others are written out in poe2_campaign_way.json, from the same rows and focus steps.

Every station keeps the checklist ID of its row or focus step, so it counts as done together with it. Names come
from the term catalogue, the boss guide and the area names; the JSON only adds short forms and plain words.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from poe2_focus_route import focus_zone_key
from poe2_language import CATALOG, LANGUAGES, area_label, boss_text
from poe2_r18_features import TERM_CATALOG, area_key, hub_kind, hud_check_id
from poe2_shared_content import campaign_section_rows

BASE_DIR = Path(__file__).parent
DATA_FILE = BASE_DIR / "poe2_campaign_way.json"
TIPS_FILE = BASE_DIR / "poe2_campaign_tips.json"
BOSS_FILE = BASE_DIR / "shared-data" / "bosses.json"

# The kinds of station. The names are the keys of the drawn signs.
STATION_ICONS = (
    "waypoint",
    "checkpoint",
    "town",           # an exit that leads to a town or camp
    "exit",           # the next area
    "portal",
    "npc",
    "boss",
    "fight",          # enemy waves or troops without a boss
    "quest_item",
    "altar",          # altars, shrines, seals, obelisks: something to use
    "lever",
    "chest",
    "map",            # the Desert Map, the world map, the ship
    "passive_point",  # permanent: Weapon Set Passive Skill Points
    "spirit",         # permanent: Spirit
    "bonus",          # permanent: anything else (life, resistance, charm slot)
    "ascendancy",     # Ascendancy points
    "crafting",       # the anvil, the Well of Souls
)
MAX_STATIONS = 5
BONUS_HEADING = "Permanenter Bonus"
WAY_HEADINGS = ("Layout", "Quest", BONUS_HEADING)
ROLE_ICONS = {"gold": "boss", "blue": "npc", "quest": "quest_item"}
# What names a permanent bonus: who or what gives it.
BONUS_NAMES = ("boss", "altar", "quest_item", "npc")
BATTLE_START = "Preparations → troops"
STATION_KEYS = ("icon", "name", "check", "also", "to", "bonus", "optional", "ref")


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def _data():
    return _read(DATA_FILE)


@lru_cache(maxsize=1)
def _area_names():
    """area key -> the game's name of the area, as focus steps use it for their destination."""
    return {area_key(name): name for name in _read(TIPS_FILE).get("clientAreaIds", {}).values()}


@lru_cache(maxsize=1)
def _bosses():
    return {boss["id"]: {language: boss_text(boss, language)["name"] for language in LANGUAGES}
            for boss in _read(BOSS_FILE).get("bosses", ())}


@lru_cache(maxsize=1)
def _sections():
    """area key -> ID of the area's section, the most important section of an area first."""
    layouts, sections = CATALOG.get("areaLayouts", {}), {}
    clues = sorted(_read(TIPS_FILE).get("clues", ()), key=lambda clue: not clue.get("mandatory"))
    for key, ident in CATALOG.get("sharedZones", {}).items():
        sections[area_key(key)] = ident
    for clue in clues:
        if clue["id"] in layouts:
            for name in clue.get("zoneMatch") or [clue["zone"]]:
                sections.setdefault(area_key(name), clue["id"])
    return sections


def section_id(zone):
    """The section (areaLayouts) of an area given by its name in any language or by the section's own ID."""
    if zone in CATALOG.get("areaLayouts", {}):
        return zone
    sections = _sections()
    return sections.get(area_key(zone)) or sections.get(focus_zone_key(zone))


def _term_area(term):
    """The game's name of the area a term stands for, "" for other terms."""
    entry = TERM_CATALOG[term]
    names = [(entry.get("labels") or {}).get("en"), *entry.get("routeAliases", ())]
    return next((area for name in names if name and (area := _area_names().get(area_key(name)))), "")


def _short(name, language):
    """The name without its epithet and article: "Azarian, the Forsaken Son" -> "Azarian"."""
    name = name.split(",")[0].strip()
    for article in ("Der ", "Die ", "Das ") if language == "de" else ("The ",):
        name = name.removeprefix(article)
    return name


def _name(ref, phrases=None):
    """The three names of a station: a short form from the JSON, a boss, a term of the catalogue or an area."""
    own = _data().get("names", {}).get(ref, {})
    if "de" in own:
        return {language: own[language] for language in LANGUAGES}
    if ref.startswith("boss:"):
        names = _bosses()[ref.removeprefix("boss:")]
    elif ref in TERM_CATALOG:
        if area := _term_area(ref):
            return _name(area)
        names = TERM_CATALOG[ref].get("labels") or phrases or {}
    else:
        names = {language: area_label(ref, language) for language in LANGUAGES}
    return {language: _short(names.get(language, ""), language) for language in LANGUAGES}


def _exit_icon(zone):
    return "town" if hub_kind(zone) else "exit"


def _icon(ref):
    if own := _data().get("names", {}).get(ref, {}).get("icon"):
        return own
    if ref.startswith("boss:"):
        return "boss"
    if ref not in TERM_CATALOG:
        return ""
    if area := _term_area(ref):
        return _exit_icon(area)
    return ROLE_ICONS.get(TERM_CATALOG[ref]["role"], "")


def _station(ref, check="", *, icon="", to="", bonus=False, optional=False, also=(), phrases=None):
    return {"icon": icon or _icon(ref), "name": _name(ref, phrases), "check": check, "also": tuple(also), "to": to,
            "bonus": bonus, "optional": optional, "ref": ref}


def _exit(zone, check="", *, icon="", **station):
    return _station(zone, check, icon=icon or _exit_icon(zone), to=zone, **station)


def _terms(row):
    """(term, its phrase per language) in the order of the row's text; a longer phrase hides those inside it."""
    refs = row.get("termRefs", {})
    text, placed = row["hybrid"], []
    for phrase, term in sorted(refs.get("hybrid", {}).items(), key=lambda item: -len(item[0])):
        at = text.find(phrase)
        if at >= 0 and term in TERM_CATALOG:
            text = text[:at] + "\0" * len(phrase) + text[at + len(phrase):]
            placed.append((at, term))
    return [(term, {language: next((phrase for phrase, ident in found.items() if ident == term), "")
                    for language, found in refs.items()}) for _, term in sorted(placed)]


def _rows(ident):
    """(heading, checklist ID, row) of the compact rows, with the ID the HUD gives a row without one."""
    layout = CATALOG["areaLayouts"][ident]
    if "sections" not in layout:
        return
    for section, _, rows in campaign_section_rows(layout, "veteran"):
        untracked = 0
        for row in rows:
            check = row.get("checkId")
            if not check:
                check = hud_check_id("area", ident, section["heading"], untracked)
                untracked += 1
            yield section["heading"], check, row


def _battle(ident, rows):
    """Varric's battles: the commander or the troops, then Varric and the treasury, then back to the act's camp."""
    way, commanders = [], []
    for _, check, row in rows:
        found = [_station(term, check, phrases=phrases) for term, phrases in _terms(row) if _icon(term)]
        if row["en"].startswith(BATTLE_START):
            commanders = [station for station in found if station["icon"] == "boss"]
            way += commanders or [_station("troops", check)]
        else:
            way += [station for station in found if station["ref"] == "npc.varric"]
            way.append(_station("treasury" if commanders else "reward_chests", check))
    if town := _data().get("towns", {}).get(ident.split("-")[0]):
        way.append(_exit(town))
    return way


def _derived(ident):
    """The way from the area's compact rows; [] when they do not name 2 to 5 stations."""
    rows = [row for row in _rows(ident) if row[0] in WAY_HEADINGS]
    if any(row["en"].startswith(BATTLE_START) for _, _, row in rows):
        return _battle(ident, rows)
    here = {key for key, section in _sections().items() if section == ident}
    way, exits, seen = [], [], set()
    for heading, check, row in rows:
        found = []
        for term, phrases in _terms(row):
            zone = _term_area(term)
            if not _icon(term) or term in seen or area_key(zone) in here:
                continue
            seen.add(term)
            found.append(_station(term, check, to=zone, phrases=phrases))
        if heading == BONUS_HEADING:
            gain = next((entry["icon"] for entry in found if entry["icon"] in ("passive_point", "spirit")), "bonus")
            named = min((station for station in found if station["icon"] in BONUS_NAMES),
                        key=lambda station: BONUS_NAMES.index(station["icon"]), default=None)
            way += [{**named, "icon": gain, "bonus": True}] if named else []
            continue
        # Leaving the area is what ends its way. The row's tick belongs to what is done before.
        leaving = [station for station in found if station["to"]]
        way += [station for station in found if not station["to"]]
        exits += [{**station, "check": check if len(leaving) == len(found) else ""} for station in leaving]
    way.sort(key=lambda station: station["icon"] != "waypoint")
    way = [*way, *exits[:1]]
    return way if 1 < len(way) <= MAX_STATIONS else []


def _authored(rows):
    """A way of the JSON. A station names what it is ("at": a name, a boss or a term) or where it leads ("to")."""
    return [_station(row["at"], **{key: value for key, value in row.items() if key != "at"}) if "at" in row
            else _exit(row["to"], **{key: value for key, value in row.items() if key != "to"}) for row in rows]


@lru_cache(maxsize=None)
def _way(ident):
    ways = _data().get("ways", {})
    return tuple(_authored(ways[ident]) if ident in ways else _derived(ident))


def way(zone, language, next_zone=None):
    """The stations of an area in order; [] when none are known. zone is the area's name in any language or the ID
    of its section (a1-hunting-exit). Each station is a dict:

    icon      one of STATION_ICONS
    name      a few words in the given language
    check     the checklist ID that marks it as done, "" for most exits
    also      IDs of later steps that can only be ticked after this one, so they mark it as done too
    to        the area an exit leads to, spelled as FocusView.next_zone; "" for all others
    bonus     belongs to a permanent bonus
    optional  the campaign goes on without it
    ref       the boss, term or area the station stands for; names its picture (poe2_campaign_art)

    next_zone (FocusView.next_zone) becomes the last station when the focus step leads elsewhere, for instance back
    to town."""
    ident = section_id(zone)
    stations = list(_way(ident)) if ident else []
    if next_zone and stations and area_key(next_zone) not in {area_key(row["to"]) for row in stations if row["to"]}:
        if stations[-1]["to"] and (not stations[-1]["check"] or len(stations) == MAX_STATIONS):
            stations.pop()
        stations = [*stations[:MAX_STATIONS - 1], _exit(next_zone)]
    return [{**{key: row[key] for key in STATION_KEYS}, "name": row["name"][language]} for row in stations]


def way_states(stations, checked, check_id=None, next_zone=None):
    """"done", "now" or "open" for each station.

    A station is done with its checklist ID; one without an ID, and a Waypoint, once a later station is done: the
    page asks for no tick there. Only the station of the focus step (check_id) waits for its own tick. now is the
    first open station of that step (FocusView.check_id or next_zone). When it belongs to none of the stations,
    nothing is now; without check_id and next_zone it is the first open station the campaign needs."""
    ahead = [bool(next_zone and area_key(row["to"]) == area_key(next_zone)) for row in stations]
    waits = [bool(check_id) and row["check"] == check_id for row in stations]
    ticked = [any(checked.get(check) for check in (row["check"], *(() if wait else row["also"])) if check)
              for row, wait in zip(stations, waits)]
    done = [tick or not (wait or here) and (not row["check"] or row["icon"] == "waypoint") and any(ticked[index + 1:])
            for index, (row, tick, wait, here) in enumerate(zip(stations, ticked, waits, ahead))]
    pending = [index for index, ready in enumerate(done) if not ready]
    if check_id:
        now = [index for index in pending if stations[index]["check"] == check_id]
    elif next_zone:
        now = [index for index in pending if ahead[index]]
    else:
        now = [index for index in pending if not stations[index]["optional"]]
    return ["done" if ready else "now" if index in now[:1] else "open" for index, ready in enumerate(done)]
