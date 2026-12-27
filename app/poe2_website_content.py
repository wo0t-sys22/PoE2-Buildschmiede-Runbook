"""Content exchange with buildschmiede.de: one set of rules for export, website and Companion.

The contract is described in Doku/SCHNITTSTELLE_WEBSITE.md with JSON schemas in Doku/schemas/.
Packages the Companion loads from the website:

- buildschmiede.lexicon.v1  short glossary entries with a link to the full article,
- buildschmiede.builds.v1   published builds with their leveling stages,
- buildschmiede.guides.v1   the published guides of the website's Build Planner, each fetched in full
                            (buildschmiede.guide.v1, the Build Editor file the guide page shows).

Downloads run in the background. A package is used only after it passed validation;
otherwise the last valid copy in the user data folder stays in use. Bundled content
always works offline.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException, HTTPSConnection
import json
import logging
import os
from pathlib import Path
import re
from threading import Lock, Thread
import time
from urllib.parse import unquote, urlsplit, urlunsplit

from poe2_build_editorial import BUILD_TOPICS, PHASE_TOPICS
from poe2_overlay_version import BUILD_LABEL
from poe2_files import replace_file
from poe2_website_connection import connection_problem, website_response

API_BASE = "https://buildschmiede.de/wp-json/buildschmiede/v1/companion"
BUILD_PLANNER_URL = "https://buildschmiede.de/buildplaner/"
PACKAGES = {"lexicon": "buildschmiede.lexicon.v1", "builds": "buildschmiede.builds.v1"}
MAX_BYTES = 2_000_000
GUIDE_MAX_BYTES = 8_000_000  # the planner accepts guides up to 8 MB
GUIDES_SCHEMA = "buildschmiede.guides.v1"
GUIDE_SCHEMA = "buildschmiede.guide.v1"
GUIDE_ID = re.compile(r"editor-guide-[0-9]{1,12}")
TIMEOUT = 8
LANGUAGES = ("de", "hybrid", "en")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
TERM_ID = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*")
WEBSITE_HOSTS = ("buildschmiede.de",)
LIMITS = {"entries": 5000, "aliases": 30, "title": 120, "summary": 400, "builds": 200, "stages": 20, "lines": 30, "line": 600,
          "guides": 50}


class ContentError(ValueError):
    """A package does not follow the contract. `reason` names what a player can do about it, where the import knows
    ("gone", "busy", "newer", "poe1", "save", "cut": poe2_build_import_interface.import_problem)."""

    def __init__(self, *args, reason=""):
        super().__init__(*args)
        self.reason = reason


def _text(value, field, limit, *, required=True):
    if value is None and not required:
        return
    if not isinstance(value, str) or (required and not value.strip()) or len(value) > limit:
        raise ContentError(f"{field}: Text fehlt oder ist länger als {limit} Zeichen.")


def _localized(value, field, limit, *, required=True, needs=("de",)):
    """Texts per language. `needs` lists the languages that must be present; any other may be missing."""
    if value is None and not required:
        return
    if not isinstance(value, dict) or not value or set(value) - set(LANGUAGES):
        raise ContentError(f"{field}: Erwartet ein Objekt mit de, hybrid und/oder en.")
    for language in LANGUAGES:
        _text(value.get(language), f"{field}.{language}", limit, required=language in needs)


def _strings(value, field, count, limit):
    if not isinstance(value, list) or len(value) > count:
        raise ContentError(f"{field}: Erwartet höchstens {count} Einträge.")
    for index, item in enumerate(value):
        _text(item, f"{field}[{index}]", limit)


def _unique(ids, field):
    if len(set(ids)) != len(ids):
        raise ContentError(f"{field}: IDs sind nicht eindeutig.")


# Only a host in plain letters up to the first "/", "?" or "#", no user name and no port. A browser ends the host at a
# backslash as well, urlsplit does not: evil.com\@buildschmiede.de passed for the website.
WEBSITE_LINK = re.compile(r"(?i:https)://([A-Za-z0-9.-]+)(?:[/?#][^\x00-\x1f\x7f]*)?")


def website_url(value, field):
    link = WEBSITE_LINK.fullmatch(value) if isinstance(value, str) else None
    host = link[1].lower() if link else ""
    if not any(host == name or host.endswith("." + name) for name in WEBSITE_HOSTS):
        raise ContentError(f"{field}: Nur https-Links auf buildschmiede.de sind erlaubt.")


def source_url(value, field):
    url = urlsplit(value) if isinstance(value, str) else None
    if not url or url.scheme not in ("https", "http") or not url.hostname:
        raise ContentError(f"{field}: Ungültiger Quellenlink.")


def _envelope(data, schema):
    if not isinstance(data, dict) or data.get("schema") != schema:
        raise ContentError(f"Schema {schema} erwartet.")
    source = data.get("source")
    if not isinstance(source, dict) or not isinstance(source.get("revision"), str) or not source["revision"]:
        raise ContentError("source.revision fehlt.")


# Lexicon ------------------------------------------------------------------------------------

def validate_lexicon(data):
    _envelope(data, PACKAGES["lexicon"])
    entries = data.get("entries")
    if not isinstance(entries, list) or len(entries) > LIMITS["entries"]:
        raise ContentError(f"entries: Erwartet eine Liste mit höchstens {LIMITS['entries']} Einträgen.")
    for index, entry in enumerate(entries):
        field = f"entries[{index}]"
        if not isinstance(entry, dict) or not TERM_ID.fullmatch(str(entry.get("id", ""))):
            raise ContentError(f"{field}.id: Stabile ID wie mechanic.spirit erwartet.")
        _localized(entry.get("title"), f"{field}.title", LIMITS["title"])
        _localized(entry.get("summary"), f"{field}.summary", LIMITS["summary"], required=False, needs=())
        if entry.get("url") is not None:
            website_url(entry["url"], f"{field}.url")
        if entry.get("aliases") is not None:
            _strings(entry["aliases"], f"{field}.aliases", LIMITS["aliases"], LIMITS["title"])
    _unique([entry["id"] for entry in entries], "entries")
    return data


def lexicon_index(data):
    """Validated package -> {id: entry} for the lookup."""
    return {entry["id"]: entry for entry in (data or {}).get("entries", ())}


def localized_text(value, language):
    """Requested language; hybrid falls back to English; then German, then English."""
    if not value:
        return ""
    return (value.get(language) or (value.get("en") if language == "hybrid" else "")
            or value.get("de") or value.get("en") or "")


# Builds -------------------------------------------------------------------------------------

STAGE_FIELDS = ("id", "min_level", "label", "quick", "next", "skills", "passives", "craft", "sources", "loadout",
                "names", "editorial")
PASSIVE_PATHS = ("main", "weaponSet1", "weaponSet2", "ascendancy")
EDITOR_FORMAT = "buildschmiede-editor"
EDITOR_PATHS = {"main": "main", "I": "weaponSet1", "II": "weaponSet2", "asc": "ascendancy"}
# The 18.6 public catalog predates className. Only these published guide IDs have a known class.
LEGACY_BUILD_CLASSES = {"whirling-assault": "Monk", "twister-spirit-walker": "Huntress",
                        "varashta-archon": "Sorceress", "tactician-supporting-fire": "Mercenary"}
PUBLISHED_GUIDE_SLUGS = {
    ("varashta-archon", "guide-varashta-3401"): "archon-djinn-%c2%b7-varashta",
    ("tactician-supporting-fire", "guide-165"): "supporting-fire-%c2%b7-taktiker",
    ("twister-spirit-walker", "guide-167"): "twister-%c2%b7-spirit-walker",
    ("whirling-assault", "guide-168"): "whirling-assault-%c2%b7-martial-artist",
}


def build_guide_url(build):
    """Resolve a canonical public guide from an editor export or a known guide ID."""
    provenance = build.get("provenance")
    original = provenance.get("guide") if isinstance(provenance, dict) else None
    for candidate in (build.get("websiteGuide"), original):
        if not isinstance(candidate, str):
            continue
        try:
            url = urlsplit(candidate)
        except ValueError:
            continue
        if (url.scheme == "https" and url.netloc.lower() == "buildschmiede.de"
                and re.fullmatch(r"/builds/\w[\w·-]*/?", unquote(url.path))):
            return urlunsplit(("https", "buildschmiede.de", url.path.rstrip("/") + "/", "", ""))

    for identities, slug in PUBLISHED_GUIDE_SLUGS.items():
        if build.get("id") in identities:
            return f"https://buildschmiede.de/builds/{slug}/"
    return ""


def build_planner_url(build, language):
    """Open the embedded planner on its build's page in the active guide language."""
    if not (guide := build_guide_url(build)):
        return ""
    query = f"?sprache={language}" if language in LANGUAGES else ""
    return f"{guide}{query}#build-setup"


def _editorial(record, path, topics):
    if "editorial" not in record:
        return
    notes = record["editorial"]
    if not isinstance(notes, dict):
        raise ContentError(f"{path}.editorial: Objekt erwartet.")
    for topic in topics.keys() & notes.keys():
        localized = notes[topic]
        if not isinstance(localized, dict) or set(localized) - set(LANGUAGES):
            raise ContentError(f"{path}.editorial.{topic}: Sprachfassungen de, hybrid und/oder en erwartet.")
        for lang, lines in localized.items():
            _strings(lines, f"{path}.editorial.{topic}.{lang}", LIMITS["lines"], LIMITS["line"])


def validate_editor_export(data):
    """Validate the editable Website Build Editor v1 file before any local write."""
    if not isinstance(data, dict) or data.get("format") != EDITOR_FORMAT or type(data.get("version")) is not int or data["version"] != 1:
        raise ContentError("Buildschmiede Build Editor JSON (Version 1) erwartet.")
    build = data.get("build")
    if not isinstance(build, dict):
        raise ContentError("build: Build fehlt.")
    _text(build.get("name"), "build.name", LIMITS["title"])
    _text(build.get("id"), "build.id", 160, required=False)
    empty_gear_setups = []

    def setup(value, field):
        if not isinstance(value, dict):
            raise ContentError(f"{field}: Setup fehlt.")
        for key in ("className", "ascendancy"):
            _text(value.get(key), f"{field}.{key}", LIMITS["title"], required=False)
        for key in ("targetPatch", "treeVersion"):
            _text(value.get(key), f"{field}.{key}", 32, required=False)
        wishes = value.get("wishAffixes", [])
        if not isinstance(wishes, list) or len(wishes) > 200:
            raise ContentError(f"{field}.wishAffixes: Höchstens 200 Wunschmods erwartet.")
        for wish in wishes:
            _text(wish, f"{field}.wishAffixes", 240)
        for name, gem in _records(value.get("gems", []), f"{field}.gems", 64):
            _text(gem.get("id"), f"{name}.id", 240)
            sockets = gem.get("sockets", [])
            if not isinstance(sockets, list) or len(sockets) > 5:
                raise ContentError(f"{name}.sockets: Höchstens fünf Sockel erwartet.")
            for socket in sockets:
                if socket in (None, ""):
                    continue
                _text(socket.get("id") if isinstance(socket, dict) else socket, f"{name}.sockets.id", 240)
        gear = value.get("gear", {})
        if gear == []:
            # Older WordPress exports encoded an empty equipment map as an array.
            empty_gear_setups.append(value)
            gear = {}
        if not isinstance(gear, dict) or len(gear) > 64:
            raise ContentError(f"{field}.gear: Höchstens 64 Slots erwartet.")
        for key, item in gear.items():
            _text(key, f"{field}.gear.slot", 48)
            if not isinstance(item, dict):
                raise ContentError(f"{field}.gear.{key}: Ausrüstung erwartet.")
            for prop in ("base", "unique", "item", "sourceName", "goal", "mod"):
                _text(item.get(prop), f"{field}.gear.{key}.{prop}", LIMITS["line"], required=False)
            if item.get("sourceText") is not None and not isinstance(item["sourceText"], str):
                raise ContentError(f"{field}.gear.{key}.sourceText: Gegenstandstext erwartet.")
            if item.get("editedImport") is not None and not isinstance(item["editedImport"], bool):
                raise ContentError(f"{field}.gear.{key}.editedImport: Wahrheitswert erwartet.")
            hints = item.get("sourceAffixes")
            if hints is not None and (not isinstance(hints, dict) or any(
                    not isinstance(line, str) or not re.fullmatch(r"[0-9]{1,8}", line)
                    or not isinstance(ref, list) or len(ref) != 2 or not all(isinstance(part, str) and part for part in ref)
                    for line, ref in hints.items())):
                raise ContentError(f"{field}.gear.{key}.sourceAffixes: Affixfamilie und Rang je Textzeile erwartet.")
        tree = value.get("tree", {})
        if not isinstance(tree, dict):
            raise ContentError(f"{field}.tree: Passivbaum erwartet.")
        for key in EDITOR_PATHS:
            nodes = tree.get(key, [])
            if not isinstance(nodes, list) or len(nodes) > 300:
                raise ContentError(f"{field}.tree.{key}: Höchstens 300 Knoten erwartet.")
            for node in nodes:
                _text(str(node) if type(node) is int else node, f"{field}.tree.{key}", 32)

    setup(build, "build")
    _editorial(build, "build", BUILD_TOPICS)
    ids = []
    for field, phase in _records(build.get("phases", []), "build.phases", 500):
        _text(phase.get("id"), f"{field}.id", 160)
        ids.append(phase["id"])
        _text(phase.get("name"), f"{field}.name", LIMITS["title"])
        _text(phase.get("range"), f"{field}.range", LIMITS["title"], required=False)
        if "names" in phase:
            _localized(phase["names"], f"{field}.names", LIMITS["title"], needs=())
        _editorial(phase, field, PHASE_TOPICS)
        setup(phase.get("setup"), field)
    _unique(ids, "build.phases")
    for value in empty_gear_setups:
        value["gear"] = {}
    return build


def _records(value, field, limit):
    if not isinstance(value, list) or len(value) > limit:
        raise ContentError(f"{field}: Erwartet eine Liste mit höchstens {limit} Einträgen.")
    for index, record in enumerate(value):
        name = f"{field}[{index}]"
        if not isinstance(record, dict):
            raise ContentError(f"{name}: Erwartet ein Objekt.")
        yield name, record


def _asset_ref(record, field):
    if not isinstance(record, dict) or not (record.get("id") or record.get("name")):
        raise ContentError(f"{field}: ID oder Name fehlt.")
    for key in ("id", "name"):
        if key in record:
            _text(record[key], f"{field}.{key}", 240)


def validate_loadout(loadout, field):
    """Validate public read-only Planner data. Return whether it contains displayable entries."""
    if not isinstance(loadout, dict):
        raise ContentError(f"{field}: Erwartet ein Objekt.")
    for name, group in _records(loadout.get("gems", []), f"{field}.gems", 32):
        _asset_ref(group.get("skill"), f"{name}.skill")
        for path, support in _records(group.get("supports", []), f"{name}.supports", 5):
            _asset_ref(support, path)
        if "sockets" in group:
            for path, socket in _records(group["sockets"], f"{name}.sockets", 5):
                _asset_ref(socket, path)
                if socket.get("kind", "support") not in ("skill", "support"):
                    raise ContentError(f"{path}.kind: skill oder support erwartet.")
    slots = []
    for name, entry in _records(loadout.get("items", []), f"{field}.items", 64):
        _text(entry.get("slot"), f"{name}.slot", 48)
        slots.append(entry["slot"])
        if "item" in entry:
            _asset_ref(entry["item"], f"{name}.item")
        if not (entry.get("item") or entry.get("goal") or entry.get("base") or entry.get("mod")):
            raise ContentError(f"{name}: Gegenstand oder Ausrüstungsziel fehlt.")
        for key in ("goal", "base", "mod"):
            if key in entry:
                _text(entry[key], f"{name}.{key}", LIMITS["line"])
    _unique(slots, f"{field}.items")
    passives = loadout.get("passives", {})
    if not isinstance(passives, dict):
        raise ContentError(f"{field}.passives: Erwartet ein Objekt.")
    for key in PASSIVE_PATHS:
        for name, node in _records(passives.get(key, []), f"{field}.passives.{key}", 300):
            _asset_ref(node, name)
            if "note" in node:
                _text(node["note"], f"{name}.note", LIMITS["line"])
    if "treeUrl" in loadout:
        website_url(loadout["treeUrl"], f"{field}.treeUrl")
    return bool(loadout.get("gems") or slots or any(passives.get(key) for key in PASSIVE_PATHS))


def validate_stages(stages, field="stages"):
    if not isinstance(stages, list) or not stages or len(stages) > LIMITS["stages"]:
        raise ContentError(f"{field}: Erwartet 1 bis {LIMITS['stages']} Stufen.")
    for index, stage in enumerate(stages):
        if not isinstance(stage, dict) or not SLUG.fullmatch(str(stage.get("id", ""))):
            raise ContentError(f"{field}[{index}].id: Kleingeschriebene ID wie act-1 erwartet.")
    _unique([stage["id"] for stage in stages], field)
    levels = [stage.get("min_level") for stage in stages]
    if (levels[0] != 1 or any(type(level) is not int or not 1 <= level <= 100 for level in levels)
            or levels != sorted(set(levels))):
        raise ContentError(f"{field}: min_level beginnt bei 1 und steigt streng an.")
    for index, stage in enumerate(stages):
        name = f"{field}[{index}]"
        has_loadout = "loadout" in stage and validate_loadout(stage["loadout"], f"{name}.loadout")
        _text(stage.get("label"), f"{name}.label", LIMITS["line"])
        if "names" in stage:
            _localized(stage["names"], f"{name}.names", LIMITS["title"], needs=())
        _editorial(stage, name, PHASE_TOPICS)
        _text(stage.get("next"), f"{name}.next", LIMITS["line"], required="next" in stage or not has_loadout)
        _text(stage.get("quick"), f"{name}.quick", LIMITS["line"], required=False)
        for key in ("skills", "passives", "craft", "sources"):
            if key in stage:
                _strings(stage[key], f"{name}.{key}", LIMITS["lines"], LIMITS["line"])


def validate_builds(data):
    _envelope(data, PACKAGES["builds"])
    builds, sources = data.get("builds"), data.get("sources", {})
    if not isinstance(builds, list) or len(builds) > LIMITS["builds"]:
        raise ContentError(f"builds: Erwartet eine Liste mit höchstens {LIMITS['builds']} Builds.")
    if not isinstance(sources, dict):
        raise ContentError("sources: Erwartet ein Objekt.")
    for key, source in sources.items():
        if not isinstance(source, dict):
            raise ContentError(f"sources.{key}: Erwartet label und url.")
        _text(source.get("label"), f"sources.{key}.label", LIMITS["title"])
        source_url(source.get("url"), f"sources.{key}.url")
    for index, build in enumerate(builds):
        field = f"builds[{index}]"
        if not isinstance(build, dict) or not SLUG.fullmatch(str(build.get("id", ""))):
            raise ContentError(f"{field}.id: Kleingeschriebene ID wie mein-stormweaver erwartet.")
        for key in ("name", "author"):
            _text(build.get(key), f"{field}.{key}", LIMITS["title"])
        _text(build.get("className"), f"{field}.className", LIMITS["title"], required=False)
        _editorial(build, field, BUILD_TOPICS)
        leveling = build.get("leveling")
        if not isinstance(leveling, dict):
            raise ContentError(f"{field}.leveling: Leveling-Modul fehlt.")
        validate_stages(leveling.get("stages"), f"{field}.leveling.stages")
        refs = [*build.get("sources", []), *(ref for stage in leveling["stages"] for ref in stage.get("sources", []))]
        _strings(build.get("sources", []), f"{field}.sources", LIMITS["lines"], LIMITS["title"])
        missing = sorted(set(refs) - set(sources))
        if missing:
            raise ContentError(f"{field}: Unbekannte Quellen {missing}.")
        glossary = build.get("glossary", {})
        if not isinstance(glossary, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in glossary.items()):
            raise ContentError(f"{field}.glossary: Erwartet Begriff → Erklärung.")
    _unique([build["id"] for build in builds], "builds")
    return data


def companion_builds(data):
    """Validated catalog -> builds in the Companion's own format plus their source table."""
    builds = []
    for build in (data or {}).get("builds", ()):
        stages = [{key: stage[key] for key in STAGE_FIELDS if key in stage} for stage in build["leveling"]["stages"]]
        builds.append({"id": build["id"], "name": build["name"], "author": build["author"],
                       "className": build.get("className") or LEGACY_BUILD_CLASSES.get(build["id"], ""),
                       "sources": list(build.get("sources", [])), "glossary": dict(build.get("glossary", {})),
                       **({"editorial": build["editorial"]} if "editorial" in build else {}),
                       "stages": stages, "origin": "website"})
    return builds, dict((data or {}).get("sources", {}))


def _merge_stage_loadout(stage, published):
    update = {field: published[field] for field in ("gems", "items", "treeUrl") if published.get(field)}
    passives = published.get("passives", {})
    if any(passives.get(path) for path in PASSIVE_PATHS):
        update["passives"] = passives
    if not update:
        return

    previous = stage.get("loadout", {})
    combined = {**previous, **update}
    if "items" in update and (planner_gear := stage.get("plannerGear")):
        # Local rolls apply only to item rows that still match the local plan.
        old_items = {item["slot"]: item for item in previous.get("items", ())}
        stage["plannerGear"] = {item["slot"]: planner_gear[item["slot"]] for item in update["items"]
                                if item["slot"] in planner_gear and item == old_items.get(item["slot"])}
    if "passives" in update and passives != previous.get("passives"):
        stage.pop("passiveSetup", None)
        if "treeUrl" not in update:
            combined.pop("treeUrl", None)
    stage["loadout"] = combined


def merge_builds(companion, catalog):
    """Add website builds and apply published loadouts to matching bundled stages."""
    if not catalog:
        return []
    builds, sources = companion_builds(catalog)
    known = {build["id"]: build for build in companion.get("builds", [])}
    added = [build for build in builds if build["id"] not in known]
    for build in builds:
        local = known.get(build["id"])
        if local is None:
            continue
        loadouts = {stage["id"]: stage["loadout"] for stage in build["stages"] if stage.get("loadout")}
        for stage in local["stages"]:
            if stage["id"] in loadouts:
                _merge_stage_loadout(stage, loadouts[stage["id"]])
    table = companion.setdefault("sources", {})
    for key, source in sources.items():
        table.setdefault(key, source)
    for build in added:
        build["sources"] = [ref for ref in build["sources"] if ref in table]
        for stage in build["stages"]:
            if "sources" in stage:
                stage["sources"] = [ref for ref in stage["sources"] if ref in table]
    companion.setdefault("builds", []).extend(added)
    return [build["id"] for build in added]


VALIDATORS = {"lexicon": validate_lexicon, "builds": validate_builds}


# Guides of the Build Planner ----------------------------------------------------------------

UPDATED_AT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def utc_time(value):
    """A website time such as 2026-12-13T12:51:14Z as a timestamp; None if it is missing or unreadable. Only
    shown to the player, so a bad time never rejects a guide."""
    if not isinstance(value, str) or not UPDATED_AT.fullmatch(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def validate_guide_index(data):
    """The list of published planner guides with the revision of each (…/companion/guides)."""
    _envelope(data, GUIDES_SCHEMA)
    guides = data.get("guides")
    if not isinstance(guides, list) or len(guides) > LIMITS["guides"]:
        raise ContentError(f"guides: Höchstens {LIMITS['guides']} Guides erwartet.")
    for index, guide in enumerate(guides):
        field = f"guides[{index}]"
        if not isinstance(guide, dict) or not isinstance(guide.get("id"), str) or not GUIDE_ID.fullmatch(guide["id"]):
            raise ContentError(f"{field}.id: Guide-ID der Website erwartet.")
        _text(guide.get("name"), f"{field}.name", LIMITS["title"])
        _text(guide.get("revision"), f"{field}.revision", 80)
        website_url(guide.get("url"), f"{field}.url")
    _unique([guide["id"] for guide in guides], "guides")
    return data


def validate_guide(data, ident):
    """One guide (…/companion/guides/<id>): the Build Editor file of its guide page, under the ID it was asked for."""
    _envelope(data, GUIDE_SCHEMA)
    plan = validate_editor_export(data)
    if plan.get("id") != ident:
        raise ContentError("build.id: Passt nicht zur angefragten Guide-ID.")
    website_url(plan.get("websiteGuide"), "build.websiteGuide")
    return data


# Download and cache -------------------------------------------------------------------------

def api_base():
    """The website API. POE2_WEBSITE_API may point to a test system (https, or http on localhost)."""
    base = os.environ.get("POE2_WEBSITE_API", "").rstrip("/") or API_BASE
    url = urlsplit(base)
    local = url.hostname in ("127.0.0.1", "localhost")
    if url.scheme != "https" and not (url.scheme == "http" and local):
        raise ContentError("POE2_WEBSITE_API muss https verwenden (http nur für localhost).")
    return base


class NotModified(Exception):
    """The website still serves the revision the Runbook keeps (HTTP 304)."""


def fetch(name, base=None, *, revision=None, limit=MAX_BYTES):
    """GET one package. Returns the parsed JSON or raises OSError/ContentError. With the revision of the kept
    copy the website answers 304 while it is current: NotModified, without sending the package again."""
    url = urlsplit(f"{base or api_base()}/{name}")
    connection_type = HTTPSConnection if url.scheme == "https" else HTTPConnection
    headers = {"Accept": "application/json", "User-Agent": f"Buildschmiede-Runbook/{BUILD_LABEL}"}
    if revision and revision.isprintable() and '"' not in revision:
        headers["If-None-Match"] = f'"{revision}"'
    request_path = url.path + ("?" + url.query if url.query else "")
    # Over the way that reaches the website (shipped roots, IPv4): poe2_website_connection.
    with website_response(connection_type, url.hostname, url.port, "GET", request_path, timeout=TIMEOUT,
                          headers=headers, secure=url.scheme == "https") as response:
        body = response.read(limit + 1)
    if response.status == 304 and revision:
        raise NotModified(name)
    if response.status != 200:
        raise ContentError(f"HTTP {response.status}")
    if len(body) > limit:
        raise ContentError("Antwort ist zu groß.")
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise ContentError("Antwort ist kein gültiges JSON.") from error


def website_problem(error):
    """A failed download in the words of the settings (German, English), e.g. "Website nicht erreichbar: Zertifikat
    der Website abgelehnt": Sadred's settings (20.12.2026) only said "mitgelieferte Daten" while every request from
    the Runbook failed."""
    problem = connection_problem(error)
    if problem is None:
        return "Antwort der Website ungültig", "invalid answer from the website"
    if problem[0] == "Website nicht erreichbar":
        return "Website nicht erreichbar", "website not reachable"
    return f"Website nicht erreichbar: {problem[0]}", f"website not reachable: {problem[1]}"


class WebsiteContent:
    """Validated website packages with a cached copy in the user data folder."""

    def __init__(self, directory: Path):
        self.folder = directory / "website"
        self.lock = Lock()
        self.packages = {}
        self.status = {}
        # Why the last download of a package failed, as the settings show it (German, English); website_problem.
        self.problems = {}
        for name in PACKAGES:
            path = self.folder / f"{name}.json"
            try:
                self.packages[name] = VALIDATORS[name](json.loads(path.read_text(encoding="utf-8")))
                self.status[name] = ("cached", self.packages[name]["source"]["revision"])
            except FileNotFoundError:
                self.status[name] = ("bundled", "")
            except (OSError, ValueError) as error:
                logging.warning("Website-Inhalt %s im Cache ungültig, wird ignoriert: %s", name, error)
                self.status[name] = ("bundled", "")
        # The planner guides: their list and a full copy of each, read once here and replaced on download.
        self.guide_index = None
        self.guides = {}
        # When the website last answered for the guide list, also with "unchanged"; None until it did.
        self.guides_checked = None
        try:
            self.guide_index = validate_guide_index(json.loads((self.folder / "guides.json").read_text(encoding="utf-8")))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            logging.warning("Guide-Liste der Website im Cache ungültig, wird ignoriert: %s", error)
        for entry in (self.guide_index or {}).get("guides", ()):
            path = self.folder / "guides" / f"{entry['id']}.json"
            try:
                self.guides[entry["id"]] = validate_guide(json.loads(path.read_text(encoding="utf-8")), entry["id"])
            except FileNotFoundError:
                pass
            except (OSError, ValueError) as error:
                logging.warning("Guide %s im Cache ungültig, wird ignoriert: %s", entry["id"], error)

    def get(self, name):
        with self.lock:
            return self.packages.get(name)

    def refresh(self, names=tuple(PACKAGES), base=None):
        """Download, validate and store each package; keep the last valid copy on any failure."""
        for name in names:
            with self.lock:
                kept = self.packages.get(name)
            try:
                data = VALIDATORS[name](fetch(name, base, revision=kept["source"]["revision"] if kept else None))
            except NotModified:
                with self.lock:
                    self.status[name] = ("current", kept["source"]["revision"])
                    self.problems.pop(name, None)
                continue
            except (OSError, HTTPException, ContentError) as error:
                with self.lock:
                    kept = self.packages.get(name)
                    self.status[name] = ("cached", kept["source"]["revision"]) if kept else ("bundled", "")
                    self.problems[name] = website_problem(error)
                routes = getattr(error, "website_routes", ())
                logging.info("Website-Inhalt %s nicht aktualisiert (%s: %s%s), behalte %s.", name,
                             type(error).__name__, error, f"; versucht: {'; '.join(routes)}" if routes else "",
                             "den letzten gültigen Stand" if kept else "die gebündelten Daten")
                continue
            self.folder.mkdir(parents=True, exist_ok=True)
            path = self.folder / f"{name}.json"
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
            replace_file(temporary, path)
            with self.lock:
                self.packages[name] = data
                self.status[name] = ("current", data["source"]["revision"])
                self.problems.pop(name, None)

    def _store(self, relative, data):
        path = self.folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
        replace_file(temporary, path)

    def refresh_guides(self, base=None):
        """Download the guide list and every guide whose revision changed; keep the last valid copies on any
        failure. A guide the website no longer lists leaves the cache. Returns the IDs that changed."""
        with self.lock:
            kept = self.guide_index
        try:
            index = validate_guide_index(fetch("guides", base, revision=kept["source"]["revision"] if kept else None))
        except NotModified:
            index = kept
        except (OSError, HTTPException, ContentError) as error:
            logging.info("Guide-Liste der Website nicht aktualisiert (%s).", error)
            return set()
        else:
            self._store("guides.json", index)
            with self.lock:
                self.guide_index = index
        with self.lock:
            self.guides_checked = time.time()
        changed = set()
        for entry in index["guides"]:
            ident = entry["id"]
            with self.lock:
                copy = self.guides.get(ident)
            if copy and copy["source"]["revision"] == entry["revision"]:
                continue
            try:
                data = validate_guide(fetch(f"guides/{ident}", base, limit=GUIDE_MAX_BYTES,
                                            revision=copy["source"]["revision"] if copy else None), ident)
            except NotModified:
                continue
            except (OSError, HTTPException, ContentError) as error:
                logging.info("Guide %s nicht aktualisiert (%s), behalte den letzten gültigen Stand.", ident, error)
                continue
            self._store(f"guides/{ident}.json", data)
            with self.lock:
                self.guides[ident] = data
            changed.add(ident)
        listed = {entry["id"] for entry in index["guides"]}
        with self.lock:
            gone = set(self.guides) - listed
            for ident in gone:
                del self.guides[ident]
        for ident in gone:
            try:
                (self.folder / "guides" / f"{ident}.json").unlink()
            except OSError:
                pass
        return changed | gone

    def guide_updated(self, ident, plan):
        """When the website released the guide version `plan`, as a timestamp; None if that copy is not the
        website's. The list's time is the newer one while the revisions match."""
        with self.lock:
            copy, index = self.guides.get(ident), self.guide_index
        if not copy or copy["build"] is not plan:
            return None
        entry = next((entry for entry in (index or {}).get("guides", ())
                      if entry["id"] == ident and entry["revision"] == copy["source"]["revision"]), {})
        return utc_time(entry.get("updatedAt")) or utc_time(copy["source"].get("updatedAt"))

    def official_plans(self, bundled):
        """The official guides: the package's own, replaced by the website's copy of the same guide and joined by
        its newer guides in the website's order. Once the website has listed its guides, a packaged website guide
        it no longer lists is gone. Plans stay the same objects until a download replaces them."""
        with self.lock:
            index, guides = self.guide_index, dict(self.guides)
        if index is None:
            return dict(bundled)
        listed = [entry["id"] for entry in index["guides"]]
        plans = {key: plan for key, plan in bundled.items() if not GUIDE_ID.fullmatch(key) or key in listed}
        for ident in listed:
            if ident in guides:
                plans[ident] = guides[ident]["build"]
        return plans

    def refresh_guides_in_background(self):
        thread = Thread(target=self.refresh_guides, name="website-guides", daemon=True)
        thread.start()
        return thread

    def refresh_in_background(self, on_done=None):
        def work():
            self.refresh()
            self.refresh_guides()
            if on_done:
                on_done()
        thread = Thread(target=work, name="website-content", daemon=True)
        thread.start()
        return thread
