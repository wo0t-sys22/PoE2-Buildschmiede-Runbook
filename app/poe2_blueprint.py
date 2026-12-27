"""Blueprint codes of the website's Schmiedeplan: one line of text that carries a whole build.

The Build Editor (modules/editor/blueprint.js) writes "BSBP2." and the base64url of the gzipped JSON of a
buildschmiede-editor document. Older codes start with "BSBP1." and carry the JSON without gzip. A code holds only
the gameplay fields of each setup, as the website's export projects them, and the Runbook's own item text.

A short link https://buildschmiede.de/b/<32 hex>/ opens the planner with the shared build embedded in the page
(modules/editor/blueprint-share.php). Reading it needs no account; creating one does, so the Runbook only reads.
"""

import base64
import binascii
from contextlib import closing
from datetime import datetime, timezone
import gzip
from http.client import HTTPException, HTTPSConnection
import json
import re
from uuid import uuid4
import zlib

from poe2_overlay_version import BUILD_LABEL
from poe2_website_content import EDITOR_FORMAT, MAX_BYTES, TIMEOUT, ContentError
from poe2_website_connection import website_response

PREFIX, LEGACY_PREFIX = "BSBP2.", "BSBP1."
LIMIT = 8_000_000
RULESET = "buildschmiede-poe2-0.5-v1"
SETUP_FIELDS = ("className", "ascendancy", "targetPatch", "treeVersion", "tree", "treeOptions", "treeOrder",
                "questBudget", "clusterEnds", "gear", "gems")
PHASE_FIELDS = ("id", "name", "range", "guideSection", "guidePath", "guideBaseId")
# grantedGems keeps the settings of granted skills (on/off, supports) under their grant key (blueprint-grants.js).
PLAN_FIELDS = ("weaponSet", "statsBySet", "stats", "statsPatch", "statsWeaponSet", "skillValues", "calculation",
               "grantedGems")
ITEM_FIELDS = ("base", "unique", "level", "levelMode", "levelConfirmed", "quality", "node", "rarity", "sourceFormat",
               "armourQuality", "exportedProperties", "levelInterval", "socketed", "sockets", "implicitRolls",
               "uniqueRolls", "corrupted", "mirrored", "editedImport", "snapshotRollsOpen")
# The Runbook keeps its item text in these fields; the website takes gear items over whole.
RUNBOOK_ITEM_FIELDS = ("item", "sourceName", "sourceText", "sourceAffixes", "goal", "mod")
MOD_FIELDS = ("group", "tier", "tierRank", "rolls", "side", "kind", "lines", "assigned", "planned", "socketIndex",
              "candidates", "craftIgnoresLevel", "ambiguousLength", "pendingReveal", "inferredTier", "affixId",
              "statRolls", "previewFlatDamage", "previewLocalPhysicalDamage", "trapReference")
CLIPBOARD_FIELDS = ("rarity", "properties", "requirements", "statuses", "fractured")
AFFIX_FIELDS = ("side", "affixId", "ranges", "fractured")
CATALYST_FIELDS = ("name", "tags", "quality")
# As exportSetup() in blueprint.js projects them (plugin 1.0.0-rc.1.18). A skill group's groupId keys its
# skillValues and the scenario's skillGroup, so it has to survive the round trip; monster is the English client name
# of the monster a Bind Spectre group binds.
GEM_FIELDS = ("id", "groupId", "kind", "level", "quality", "globalLevelBonus", "enabled", "weaponSet", "monster")
CALCULATION_FIELDS = ("level", "penalty", "rewards", "rewardChoices", "combat", "scenario")
SCENARIO_FIELDS = ("name", "enemyLevel", "accuracy", "hit", "damageType", "secondaryType", "secondaryShare",
                   "incomingCritExtra", "dot", "dotType", "wardFull", "guardActive", "guardPool", "guardPercent",
                   "fireResistance", "coldResistance", "lightningResistance", "chaosResistance", "enemyArmour",
                   "distance", "uptime", "projectileOnce", "skill", "skillGroup", "variant", "minionCount", "fullLife",
                   "fullES", "shapeshifted", "power", "endurance", "frenzy", "stationary", "ignited", "chilled",
                   "shocked", "lifeFlask", "manaFlask", "charm1", "charm2", "charm3")
PHASE_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
SHORT_LINK = re.compile(r"(?:https?://)?(?:www\.)?buildschmiede\.de/b/([a-f0-9]{32})/?(?:[?#]\S*)?", re.I)
SEED = re.compile(r'<script type="application/json" class="bsbe-seed">(.*?)</script>', re.S)
SITE = "buildschmiede.de"


def is_code(text):
    return isinstance(text, str) and re.match(r"BSBP\d+\.", text.strip()) is not None


def _project(source, fields):
    source = source if isinstance(source, dict) else {}
    return {key: json.loads(json.dumps(source[key])) for key in fields if key in source and source[key] is not None}


def _numbers(record):
    return {key: value for key, value in (record or {}).items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)}


def _mod(row):
    return _project(row, MOD_FIELDS)


def _item(row, depth=0):
    out = _project(row, ITEM_FIELDS + RUNBOOK_ITEM_FIELDS)
    if isinstance(row.get("mods"), list):
        out["mods"] = [_mod(mod) for mod in row["mods"] if isinstance(mod, dict)]
    if isinstance(row.get("catalyst"), dict):
        out["catalyst"] = _project(row["catalyst"], CATALYST_FIELDS)
    clipboard = row.get("clipboard")
    if isinstance(clipboard, dict):
        out["clipboard"] = _project(clipboard, CLIPBOARD_FIELDS)
        if isinstance(clipboard.get("affixes"), list):
            out["clipboard"]["affixes"] = [_project(affix, AFFIX_FIELDS) for affix in clipboard["affixes"]
                                           if isinstance(affix, dict)]
        if isinstance(clipboard.get("groups"), list):
            out["clipboard"]["groups"] = [_mod(mod) for mod in clipboard["groups"] if isinstance(mod, dict)]
    if not depth and isinstance(row.get("craftOriginal"), dict):
        out["craftOriginal"] = _item(row["craftOriginal"], 1)
    return out


def _gem(row):
    if not isinstance(row, dict):
        return row
    out = _project(row, GEM_FIELDS)
    if isinstance(row.get("sockets"), list):
        out["sockets"] = [_gem(socket) for socket in row["sockets"]]
    return out


def export_setup(setup):
    """The gameplay fields of one setup, as the Build Editor's Blueprint export projects them."""
    value = _project(setup, SETUP_FIELDS)
    plan = _project(setup.get("blueprintPlan"), PLAN_FIELDS)
    value["gear"] = {slot: _item(row) for slot, row in (setup.get("gear") or {}).items() if isinstance(row, dict)}
    value["gems"] = [_gem(row) for row in setup.get("gems") or ()]
    if isinstance(value.get("treeOrder"), list):
        value["treeOrder"] = [_project(row, ("id", "group")) if isinstance(row, dict) else row
                              for row in value["treeOrder"]]
    if isinstance(plan.get("stats"), dict):
        plan["stats"] = _numbers(plan["stats"])
    if isinstance(plan.get("statsBySet"), dict):
        plan["statsBySet"] = {key: {"patch": record.get("patch"), "values": _numbers(record.get("values"))}
                              for key, record in plan["statsBySet"].items()
                              if key in ("1", "2") and isinstance(record, dict)}
    if isinstance(plan.get("skillValues"), dict):
        plan["skillValues"] = {key: {skill: _numbers(values) for skill, values in record.items()}
                               for key, record in plan["skillValues"].items()
                               if key in ("1", "2") and isinstance(record, dict)}
    if isinstance(plan.get("calculation"), dict):
        calculation = plan["calculation"] = _project(plan["calculation"], CALCULATION_FIELDS)
        if isinstance(calculation.get("scenario"), dict):
            calculation["scenario"] = _project(calculation["scenario"], SCENARIO_FIELDS)
    value["blueprintPlan"] = plan
    return value


def blueprint_document(build, *, now=None):
    """A buildschmiede-editor document with the Blueprint's fields and the Runbook as its origin."""
    snapshot = {**_project(build, ("id", "name", "phaseId", "phaseSection")), **export_setup(build),
                "phases": [{**_project(phase, PHASE_FIELDS), "setup": export_setup(phase.get("setup") or {})}
                           for phase in build.get("phases") or () if isinstance(phase, dict)]}
    moment = (now or datetime.now(timezone.utc)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    origin = {"publisher": "Buildschmiede", "website": "https://buildschmiede.de", "product": "Runbook",
              "formatVersion": 1, "exportId": uuid4().hex, "exportedAt": moment}
    return {"format": EDITOR_FORMAT, "version": 1, "ruleset": RULESET, "origin": origin, "build": snapshot}


def encode(document):
    """BSBP2 code: gzip and base64url without padding, as CompressionStream('gzip') and btoa produce it."""
    raw = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > LIMIT:
        raise ContentError("Der Plan ist für einen Blueprint-Code zu groß.")
    packed = gzip.compress(raw, compresslevel=9, mtime=0)
    code = PREFIX + base64.urlsafe_b64encode(packed).decode("ascii").rstrip("=")
    if len(code) > LIMIT:
        raise ContentError("Der Plan ist für einen Blueprint-Code zu groß.")
    return code


def _gunzip(data):
    stream = zlib.decompressobj(16 + zlib.MAX_WBITS)
    result = stream.decompress(data, LIMIT + 1)
    if len(result) > LIMIT or stream.unconsumed_tail:
        raise ContentError("Der Blueprint-Code ist zu groß.")
    if not stream.eof:
        raise ValueError("unvollständig")
    return result


def decode(text):
    """The document of a BSBP1 or BSBP2 code, checked like the Build Editor checks it."""
    text = "".join((text or "").split())
    compressed = text.startswith(PREFIX)
    if not compressed and not text.startswith(LEGACY_PREFIX):
        raise ContentError("Diese Blueprint-Version wird nicht unterstützt.", reason="newer")
    encoded = text[len(PREFIX):]
    if not encoded or len(text) > LIMIT or not re.fullmatch(r"[A-Za-z0-9_-]+", encoded):
        raise ContentError("Der Blueprint-Code ist ungültig.", reason="cut")
    try:
        data = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        document = json.loads((_gunzip(data) if compressed else data).decode("utf-8"))
        if (not isinstance(document, dict) or document.get("format") != EDITOR_FORMAT
                or document.get("version") != 1 or not isinstance(document.get("build"), dict)):
            raise ValueError("kein Build")
        ids = set()
        for phase in document["build"].get("phases") or ():
            ident = phase.get("id") if isinstance(phase, dict) else None
            if not isinstance(ident, str) or not PHASE_ID.fullmatch(ident) or ident in ids:
                raise ValueError("Phasen-ID")
            ids.add(ident)
        if document["build"].get("phaseId") and document["build"]["phaseId"] not in ids:
            raise ValueError("aktive Phase")
    except ContentError:
        raise
    except (ValueError, binascii.Error, zlib.error, UnicodeError, RecursionError, AttributeError) as error:
        raise ContentError("Der Blueprint-Code ist unvollständig oder beschädigt.", reason="cut") from error
    return document


def named(document, name="Blueprint"):
    """A shared snapshot drops build and phase names; the Runbook needs them to list and save a plan."""
    build = document["build"]
    if not (isinstance(build.get("name"), str) and build["name"].strip()):
        build["name"] = name
    for number, phase in enumerate(build.get("phases") or (), 1):
        if not (isinstance(phase.get("name"), str) and phase["name"].strip()):
            phase["name"] = f"Phase {number}"
    return document


def short_link_key(text):
    """The key of a Schmiedeplan short link, or None."""
    match = SHORT_LINK.fullmatch((text or "").strip())
    return match[1].lower() if match else None


def _page(path):
    with website_response(HTTPSConnection, SITE, None, "GET", path, timeout=TIMEOUT,
                          headers={"Accept": "text/html", "User-Agent": f"Buildschmiede-Runbook/{BUILD_LABEL}"}) as response:
        body = response.read(MAX_BYTES + 1)
    if response.status in (404, 410):
        raise ContentError("Der Kurzlink ist abgelaufen oder wurde zurückgezogen.", reason="gone")
    if response.status != 200:
        raise ContentError(f"Der Kurzlink konnte nicht gelesen werden (HTTP {response.status}).", reason="busy")
    if len(body) > MAX_BYTES:
        raise ContentError("Die Seite hinter dem Kurzlink ist zu groß.")
    return body.decode("utf-8", "replace")


def fetch_short_link(key):
    """`page` for read, with the page behind a short link already asked for: this call waits for the website and may
    run beside the Tk loop, the reading then does not. An error comes back when the page is read."""
    try:
        body, error = _page(f"/b/{key}/"), None
    except (OSError, HTTPException, ValueError) as problem:
        body, error = "", problem

    def page(_path):
        if error is not None:
            raise error
        return body
    return page


def read_short_link(key, *, page=_page):
    """The shared build behind a short link, as the page embeds it for the planner."""
    try:
        match = SEED.search(page(f"/b/{key}/"))
    except (OSError, HTTPException) as error:
        raise ContentError("Die Website ist nicht erreichbar.", reason="busy") from error
    if not match:
        # A maintenance page or a page that broke off: an expired link answers 404.
        raise ContentError("Auf der Kurzlink-Seite steht kein Build.", reason="busy")
    try:
        # WordPress writes the seed with JSON_HEX_TAG and friends: plain JSON with < escapes.
        build = json.loads(match[1])
    except (ValueError, RecursionError) as error:
        raise ContentError("Der Build hinter dem Kurzlink ist beschädigt.") from error
    if not isinstance(build, dict):
        raise ContentError("Der Build hinter dem Kurzlink ist beschädigt.")
    # Like the planner in snapshot mode: older links kept only bases and recognised rolls without saying so.
    for setup in (build, *(phase.get("setup") for phase in build.get("phases") or () if isinstance(phase, dict))):
        gear = setup.get("gear") if isinstance(setup, dict) else None
        for item in gear.values() if isinstance(gear, dict) else ():
            if isinstance(item, dict) and item.get("snapshotRollsOpen") is None and \
                    not any(isinstance(item.get(key), (list, str)) and item[key]
                            for key in ("mods", "implicitRolls", "uniqueRolls")):
                item["snapshotRollsOpen"] = True
    return {"format": EDITOR_FORMAT, "version": 1, "build": build}


def read(text, *, page=_page):
    """A pasted Blueprint code or short link as a named buildschmiede-editor document.

    Nodes the website's 1.0 tree names by IDs of its own get the game's IDs.
    """
    from poe2_tree_versions import game_node_ids

    key = short_link_key(text)
    document = named(read_short_link(key, page=page) if key else decode(text))
    build = document["build"]
    game_node_ids(build)
    for phase in build.get("phases") or ():
        if isinstance(phase, dict):
            game_node_ids(phase.get("setup"))
    return document
