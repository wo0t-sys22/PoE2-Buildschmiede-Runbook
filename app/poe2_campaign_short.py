"""The campaign's steps in a few words for the view "Intelligent (Modern)": a title, at most one sentence and a sign.

The words of poe2_campaign_short.json only shorten the checked step (poe2_focus_route) or the checked rows of an area;
they never add advice. An entry carries the stamp of the text it was written for: once that text changes, the step
shows its own words until the entry follows.

Acts 5 and 6 have no focus steps. way_step makes one from the area's way (poe2_campaign_way), so that they get the
same page as Acts 1 to 4.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from poe2_campaign_way import BONUS_HEADING, _icon, _rows, _terms, section_id, way, way_states
from poe2_focus_act3 import VAAL_PORTAL_HINTS
from poe2_focus_route import FocusView

DATA_FILE = Path(__file__).with_name("poe2_campaign_short.json")
LANGUAGES = ("de", "hybrid", "en")  # the order of the words in the file
LINE_LIMIT = 118
TITLE_LIMIT = 60  # a changed step's first sentence is a title only up to this length


@dataclass(frozen=True)
class ShortStep:
    title: str
    line: str = ""
    sign: str = "quest"  # one of poe2_campaign_way.STATION_ICONS, "quest" for an unknown step
    optional: bool = False
    short: bool = True  # False: the step's own words, nothing was left out


@dataclass(frozen=True)
class WayStep(FocusView):
    """A step made from an area's way."""

    step: ShortStep = ShortStep("")


def stamp(text):
    return hashlib.blake2s(text.encode(), digest_size=6).hexdigest()


@lru_cache(maxsize=1)
def _data():
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {key: data.get(key, kind) for key, kind in (("steps", []), ("bonuses", {}), ("late", {}))}


@lru_cache(maxsize=1)
def _steps():
    return {(language, entry["of"][index]): entry for entry in _data()["steps"]
            for index, language in enumerate(LANGUAGES)}


def _short(entry, language):
    index = LANGUAGES.index(language)
    return ShortStep(entry["title"][index], entry["line"][index] if "line" in entry else "",
                     entry.get("sign", "quest"), bool(entry.get("optional")))


def short_step(text, language, next_zone=None):
    """The step of FocusView.current or .following in a few words, as far as it is known."""
    if entry := _steps().get((language, stamp(text))):
        return _short(entry, language)
    # The hint at a portal can follow every step of the Jungle Ruins (poe2_focus_act3).
    portal = VAAL_PORTAL_HINTS[LANGUAGES.index(language)]
    if entry := _steps().get((language, stamp(text.removesuffix(f" {portal}")))):
        step = _short(entry, language)
        line = f"{step.line} {portal}".strip()
        return replace(step, line=line if len(line) <= LINE_LIMIT else step.line)
    sign = "exit" if next_zone else "quest"
    head, dot, rest = text.partition(". ")
    if dot and len(head) <= TITLE_LIMIT:
        return ShortStep(head, rest, sign, short=False)
    return ShortStep(text.removesuffix("."), "", sign, short=False)


def _of_row(name, ident, check):
    """An area's entry in "bonuses" or "late" with its row, (None, row) once the row changed."""
    row = next((row for _, key, row in _rows(ident) if key == check), None)
    entry = _data()[name].get(f"{ident} {check}".strip())
    if entry and row and "of" in entry and entry["of"] != stamp(row["hybrid"]):
        entry = None
    return entry, row


def area_bonuses(zone, language):
    """The permanent bonuses of an area: [{"check", "gain", "how", "sign", "steps"}]. steps are the things to do in
    order, () where the row's own words say them (poe2_campaign_bonuses.way_steps)."""
    ident = section_id(zone)
    if ident is None:
        return []
    signs = {check: station["icon"] for station in way(ident, language) if station["bonus"]
             for check in (station["check"], *station["also"])}
    # In town no station stands for the bonus: its row names what it is.
    gains = {check: next((icon for term, _ in _terms(row) if (icon := _icon(term)) in ("passive_point", "spirit")), "bonus")
             for heading, check, row in _rows(ident) if heading == BONUS_HEADING}
    index, result = LANGUAGES.index(language), []
    for heading, check, row in _rows(ident):
        if heading != BONUS_HEADING:
            continue
        entry, _row = _of_row("bonuses", ident, check)
        text = row[language]
        how, _arrow, gain = text.rpartition(" → ")
        if entry:
            gain, how = entry["title"][index], entry["line"][index]
        steps = entry["steps"][index] if entry and "steps" in entry else ()
        result.append({"check": check, "gain": gain or text, "how": how, "sign": signs.get(check, gains[check]),
                       "steps": tuple(steps)})
    return result


def _way_title(ident, station, language):
    """The words for one station, or for the last of several that one tick covers."""
    entry, row = _of_row("late", ident, station["check"])
    if entry:
        return _short(entry, language)
    text = row[language] if row and station["check"] else station["name"]
    return ShortStep(text, "", station["icon"], short=False)


def way_step(zone, checked, language):
    """The current step of an area without focus steps, None when its way is unknown."""
    ident = section_id(zone)
    stations = way(ident, language) if ident else []
    if not stations:
        return None
    states = way_states(stations, checked)
    done = [station["check"] for station, state in zip(stations, states) if state == "done" and station["check"]]
    previous = next((check for check in reversed(done) if checked.get(check)), None)
    ahead = [station for station, state in zip(stations, states) if state != "done"]
    if not ahead:
        title = {"de": "Hier ist alles erledigt", "hybrid": "Hier ist alles erledigt", "en": "All done here"}[language]
        return WayStep(title, "", None, previous, None, step=ShortStep(title, "", "check", short=False))
    index = states.index("now") if "now" in states else len(stations) - len(ahead)
    now = stations[index]
    after = next((station for station, state in zip(stations[index + 1:], states[index + 1:])
                  if state != "done" and station["check"] != now["check"] and not station["optional"]), None)
    step = _way_title(ident, now, language)
    _entry, row = _of_row("late", ident, now["check"])
    text = row[language] if row and now["check"] else step.title
    following = _way_title(ident, after, language).title if after else ""
    return WayStep(text, following, now["check"] or None, previous, now["to"] or None, step=step)


def step_words(view, language):
    """The short form of the step a FocusView stands for."""
    return view.step if isinstance(view, WayStep) else short_step(view.current, language, view.next_zone)
