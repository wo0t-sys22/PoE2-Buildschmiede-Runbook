"""R18 guide data and checklist shared by the Windows overlay and local browser."""
from __future__ import annotations

from datetime import date
import json
from functools import lru_cache
from hashlib import blake2s
from pathlib import Path
import re
from poe2_shared_content import project
from threading import RLock
from uuid import uuid4
from poe2_files import replace_file

BASE_DIR = Path(__file__).resolve().parent


def read_json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def bundled(name):
    for directory in (BASE_DIR / "web", BASE_DIR.parent.parent / "dist"):
        path = directory / name
        if path.is_file():
            return project(name, read_json(path))
    return {}


GUIDE = bundled("poe2_r18_guide.json")
TIERS = bundled("poe2_r18_tiers.json").get("affixes", {})
PALETTE = GUIDE.get("palette", {})
TERM_DATA = bundled("terms.json")
TERM_CATALOG = TERM_DATA.get("terms", {})
AREA_TERM_ALIASES = TERM_DATA.get("areaAliases", {})


def area_key(name):
    return str(name or "").strip().lower().replace("’", "'").removeprefix("the ")


HUBS = {area_key(name): kind for kind, names in GUIDE.get("hubs", {}).items() for name in names}
# {English name: German name} of the client. Half of the German ones are no "Versteck" („Versteckte Abholzung“), so
# with a German client the hideout page stayed away there (22.12.2026).
HIDEOUTS = GUIDE.get("hideouts", {})
HUBS.update({area_key(name): "hideout" for names in HIDEOUTS.items() for name in names})


def term_key(text):
    return text.lower().replace("’", "'")


@lru_cache(maxsize=64)
def term_pattern(aliases):
    if not aliases:
        return None
    variants = (re.escape(term).replace("'", "['’]") for term in sorted(aliases, key=len, reverse=True))
    return re.compile(r"(?<!\w)(?:" + "|".join(variants) + r")(?!\w)", re.IGNORECASE)


def term_matches(text, aliases, *layers):
    """(start, end, value) of every name in text: whole words only, at each place the longest name.

    layers: more {name: value} dicts over aliases; a later one wins, and the matches equal
    term_matches(text, {**aliases, **layer, ...}). Each dict gets a pattern only for the names the dicts before it
    lack, so a large shared dict (item_and_route_names) is compiled once and a guide row adds a
    small pattern for its own words: a merged pattern per row cost 11 ms in the VM (20.12.2026).
    """
    layers = [layer for layer in layers if layer]
    if layers and ("" in aliases or any("" in layer for layer in layers)):
        # An empty name matches nothing visible; the side-by-side search does not step over empty matches.
        aliases = {key: value for layer in (aliases, *layers) for key, value in layer.items()}
        layers = []
    if layers:
        patterns = [term_pattern(tuple(aliases))]
        for index, layer in enumerate(layers):
            # Set differences in C: a Python test per name cost 0.8 ms per guide row (review 20.12.2026). Sorted, so the
            # same names hit the cache of term_pattern; their order does not change the matches.
            new = layer.keys() - aliases.keys()
            for known in layers[:index]:
                new.difference_update(known)
            patterns.append(term_pattern(tuple(sorted(new))))
        found = _side_by_side(text, *patterns)
    else:
        pattern = term_pattern(tuple(aliases))
        found = pattern.finditer(text) if pattern else ()
    layers.reverse()
    for match in found:
        key = term_key(match[0])
        layer = next((layer for layer in layers if key in layer), aliases)
        if key in layer:
            yield match.start(), match.end(), layer[key]


def whole_names(spans, names):
    """Colours [(start, end, colour)] without those on a part of a longer name of names, [(start, end, colour or
    None)]: "Shield" in "Energy Shield" is no shield. Where the longer name has that colour itself, all of it gets it."""
    kept = {}
    for span in spans:
        start, end, color = span
        whole = next((name for name in names if name[0] <= start and end <= name[1] and name[:2] != (start, end)), None)
        if whole is None or whole[2] == color:
            kept[whole or span] = None
    return list(kept)


def _side_by_side(text, *patterns):
    """The matches of one pattern over the names of all these patterns: leftmost first, there the longest."""
    patterns = [pattern for pattern in patterns if pattern is not None]
    if len(patterns) < 2:
        yield from (patterns[0].finditer(text) if patterns else ())
        return
    ahead = [None] * len(patterns)  # next match at or after pos; False: none left
    pos = 0
    while True:
        best = None
        for i, pattern in enumerate(patterns):
            match = ahead[i]
            if match is not False and (match is None or match.start() < pos):
                match = ahead[i] = pattern.search(text, pos) or False
            if match and (best is None or match.start() < best.start()
                          or match.start() == best.start() and match.end() > best.end()):
                best = match
        if best is None:
            return
        yield best
        pos = best.end()


def template_labels(entry):
    if "templateKey" in entry:
        return {entry["templateKey"]: entry["labels"]}
    return entry.get("templateLabels", {})


def term_labels(entry, language):
    if "templateLabels" in entry:
        return tuple(labels[language] for labels in entry["templateLabels"].values())
    label = entry.get("labels", {}).get(language)
    return (label,) if label else ()


@lru_cache(maxsize=4)
def term_aliases(language=None):
    aliases = {term_key(name): ident for ident, term in TERM_CATALOG.items() for name in term.get("aliases", ())}
    if language:
        for ident, term in TERM_CATALOG.items():
            for name in (*term.get("routeAliases", ()), *term_labels(term, language)):
                aliases[term_key(name)] = ident
    return aliases


ITEM_COLORS = {name: PALETTE.get(TERM_CATALOG[ident]["role"], PALETTE["normal"]) for name, ident in term_aliases().items()}


@lru_cache(maxsize=4)
def item_and_route_names(language):
    """ITEM_COLORS and the route names of a language in one dict: the shared pattern of every guide row.

    Values of names in both are route ids, so term_matches needs a later dict with colours for every route name
    (route_term_colors). One shared dict searched 250 µs faster per row than two (review 20.12.2026).
    """
    return {**ITEM_COLORS, **term_aliases(language)}


def item_spans(text):
    for start, end, ident in term_matches(text, term_aliases()):
        yield start, end, TERM_CATALOG[ident]["role"]


def text_term_refs(text, language, area=None, explicit=None):
    aliases = {**term_aliases(language), **AREA_TERM_ALIASES.get(area, {})}
    aliases.update({term_key(phrase): ident for phrase, ident in (explicit or {}).items()})
    return {text[start:end]: ident for start, end, ident in term_matches(text, aliases)}


def hub_kind(zone):
    key = area_key(zone)
    if key in HUBS:
        return HUBS[key]
    if re.search(r"\b(?:hideout|versteck)\b", key):
        return "hideout"
    return ""


def context_tips(zone):
    hub = hub_kind(zone)
    key = area_key(zone)
    if key == "clearfell" and not hub:
        key = "clearfell zone"
    return [tip for tip in GUIDE.get("tips", []) if key in tip["at"] or hub and hub in tip["at"]]


def localized(row, lang="de"):
    return row.get(lang, row.get("de", ""))


CHECK_KEY = re.compile(r"(?:route|boss|run|setup):[a-zA-Z0-9_.-]{1,100}")
SETUP_KEYS = {f'setup:{tip["id"]}' for tip in GUIDE.get("tips", []) if tip["scope"] == "setup"}

def hud_check_id(*parts):
    identity = json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return "run:hud-" + blake2s(identity, digest_size=12).hexdigest()


def run_ticks(run):
    """What a saved run holds ticked itself. The setup rows belong to the computer and stand beside the runs."""
    return [key for key, value in (run.items() if isinstance(run, dict) else ())
            if value is True and CHECK_KEY.fullmatch(key) and not key.startswith(("run:section-", "setup:"))]


class Checklists:
    """Per character the run being played ("active") and every earlier one ("runs"), with its ticks. "left" holds the
    day an earlier run was put aside, known since 01.01.2027; older Runbooks keep the field without reading it."""

    def __init__(self, path):
        self.path = path
        self.lock = RLock()

    def configure(self, directory):
        with self.lock:
            self.path = directory / self.path.name

    def _snapshot(self, data, character):
        profiles = data.get("profiles", {})
        user = profiles.get(character.casefold(), {}) if isinstance(profiles, dict) else {}
        user = user if isinstance(user, dict) else {}
        active = user.get("active") or "initial"
        runs = user.get("runs", {})
        checked = runs.get(active, {}) if isinstance(runs, dict) else {}
        saved_setup = data.get("setup", {})
        return {
            "character": character, "runId": active,
            "checked": {
                **dict.fromkeys(run_ticks(checked), True),
                **{key: True for key, value in (saved_setup.items() if isinstance(saved_setup, dict) else ())
                   if value is True and key in SETUP_KEYS},
            },
        }

    def get(self, character):
        with self.lock:
            return self._snapshot(read_json(self.path), character)

    def earlier(self, character):
        """The runs put aside that hold ticks, the last one first: [{"id", "checked", "left"}], left "" where the day
        was not saved."""
        with self.lock:
            data = read_json(self.path)
            active = self._snapshot(data, character)["runId"]
            profiles = data.get("profiles")
            user = profiles.get(character.casefold()) if isinstance(profiles, dict) else None
            runs, left = ((user.get(key) if isinstance(user, dict) else None) for key in ("runs", "left"))
            left = left if isinstance(left, dict) else {}
            return [{"id": ident, "checked": ticks, "left": day if isinstance(day := left.get(ident), str) else ""}
                    for ident, run in reversed((runs if isinstance(runs, dict) else {}).items())
                    if ident != active and (ticks := run_ticks(run))]

    def _put_aside(self, user, ident):
        """The active run becomes the last of the earlier ones. One that never held anything needs no place there."""
        run = user["runs"].pop(ident, None)
        if run:
            user["runs"][ident] = run
            if not isinstance(user.get("left"), dict):
                user["left"] = {}
            user["left"][ident] = date.today().isoformat()

    def _free_name(self):
        """Where a damaged file goes; an earlier damaged one stays."""
        number, path = 1, self.path.with_name(self.path.stem + ".defekt.json")
        while path.exists():
            number += 1
            path = self.path.with_name(f"{self.path.stem}.defekt-{number}.json")
        return path

    def _saved(self, *, move=True):
        """The file for a change. A file that cannot be read now (locked by a scanner) raises OSError instead of
        being overwritten with this one tick; a damaged one is kept beside it as .defekt.json, or raises ValueError
        where nothing is to be written in its place (move)."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except ValueError:  # also a UnicodeDecodeError
            data = None
        if not isinstance(data, dict):
            if not move:
                raise ValueError("Die Checklisten-Datei ist beschädigt.")
            replace_file(self.path, self._free_name())
            return {}
        return data

    def update(self, character, payload):
        """Ticks a row (id, checked), or changes the runs (action): "new" starts an empty one, "open" takes up an
        earlier one (run), "delete" drops it. The active run always stays saved."""
        action = payload.get("action")
        with self.lock:
            data = self._saved(move=action not in ("open", "delete"))
            current = self._snapshot(data, character)
            if payload.get("runId") != current["runId"] or payload.get("character") != character:
                raise ValueError("Die aktive Checkliste hat gewechselt.")
            profiles = data.get("profiles")
            if not isinstance(profiles, dict):
                profiles = data["profiles"] = {}
            user = profiles.setdefault(character.casefold(), {"active": current["runId"], "runs": {}})
            if not isinstance(user, dict):
                user = profiles[character.casefold()] = {"active": current["runId"], "runs": {}}
            if not isinstance(user.get("runs"), dict):
                user["runs"] = {}
            if action == "new":
                self._put_aside(user, current["runId"])
                new_id = uuid4().hex
                user["active"] = new_id
                user["runs"][new_id] = {}
            elif action in ("open", "delete"):
                run = payload.get("run")
                if not isinstance(run, str) or run == current["runId"] or not isinstance(user["runs"].get(run), dict):
                    raise ValueError("Den Durchlauf gibt es nicht.")
                if action == "open":
                    self._put_aside(user, current["runId"])
                    user["active"] = run
                else:
                    del user["runs"][run]
                if isinstance(user.get("left"), dict):
                    user["left"].pop(run, None)
            else:
                key = payload.get("id")
                checked = payload.get("checked")
                if not isinstance(key, str) or not CHECK_KEY.fullmatch(key) or type(checked) is not bool:
                    raise ValueError("Ungültiger Checklisten-Eintrag.")
                if key.startswith("setup:"):
                    if key not in SETUP_KEYS:
                        raise ValueError("Einrichtungspunkt unbekannt.")
                    target = data.get("setup")
                    if not isinstance(target, dict):
                        target = data["setup"] = {}
                else:
                    target = user["runs"].setdefault(current["runId"], {})
                    if not isinstance(target, dict):
                        target = user["runs"][current["runId"]] = {}
                if checked:
                    target[key] = True
                else:
                    target.pop(key, None)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            replace_file(tmp, self.path)
            return self._snapshot(data, character)
