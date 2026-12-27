"""Editable build files and their projections into the HUD's build guide."""

from copy import deepcopy
import json
import logging
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import unquote
from uuid import uuid4

from poe2_ascendancies import CLASS_DE, CLASS_LABELS_DE  # noqa: F401 (for the builders)
from poe2_build_editorial import WEBSITE_FIELDS, plain_guide_text, read_website_export, website_export
from poe2_files import replace_file
from poe2_website_content import (ContentError, EDITOR_FORMAT, EDITOR_PATHS, LEGACY_BUILD_CLASSES, LIMITS, PACKAGES,
                                  build_guide_url, companion_builds, utc_time, validate_builds,
                                  validate_editor_export)


FILE_LIMIT = 8_000_000
LOCAL_ID = re.compile(r"(?:build-import|planner)-[0-9a-f]{32}")
LEVEL = re.compile(r"(?:^\s*(\d{1,3})(?:\s*[-–—]|\s*$)|\b(?:level|stufe|lvl\.?)\s*(\d{1,3})\b)", re.I)
LEVEL_UPPER_BOUND = re.compile(r"\b(?:bis|up\s+to|until|through|before)\s*$", re.I)



def blank_setup():
    return {"className": "", "ascendancy": "", "gear": {}, "gems": [],
            "tree": {key: [] for key in EDITOR_PATHS}}


def new_plan(name=""):
    return {"id": uuid4().hex, "name": name, "phases": [], **blank_setup()}


def phase_setup(build):
    keys = (*blank_setup(), "treeOptions", "treeNotes", "treeOrder", "questBudget", "notablePriority", "clusterEnds",
            "rotations", "statPriorities", "setAdvice", "overlayPassives", "targetPatch", "treeVersion", "wishAffixes")
    return {key: deepcopy(build[key]) for key in keys if key in build}


def editor_file(build):
    return {"format": EDITOR_FORMAT, "version": 1, "build": build}


def _read_bytes(path):
    with path.open("rb") as source:
        raw = source.read(FILE_LIMIT + 1)
    if len(raw) > FILE_LIMIT:
        raise ContentError("Die Datei ist größer als 8 MB.")
    return raw


def _json(raw):
    try:
        return json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise ContentError("Die Datei enthält kein lesbares JSON.") from error


def _read(path):
    return _json(_read_bytes(path))


def plan_from_guide(build, sources):
    """Create an independent editor draft from a visible HUD guide and its cited sources."""
    def ident(ref):
        return ref.get("id") or ref["name"]

    plan = new_plan(build["name"])
    plan["className"] = build.get("className") or LEGACY_BUILD_CLASSES.get(build.get("id"), "")
    plan.update(author=build["author"], glossary=build["glossary"], sources=build["sources"])
    plan.update({key: build[key] for key in ("editorial", *WEBSITE_FIELDS) if key in build})
    if guide_url := build_guide_url(build):
        plan["websiteGuide"] = guide_url
    for stage in build["stages"]:
        data, setup = stage.get("loadout", {}), blank_setup()
        setup["className"] = plan["className"]
        setup["gems"] = [{"id": ident(group["skill"]), "overlayRef": group["skill"],
                          "sockets": [{"id": ident(ref), "overlayRef": ref,
                                       **({"kind": "skill"} if ref.get("kind") == "skill" else {})}
                                      for ref in group.get("sockets", group.get("supports", []))]}
                         for group in data.get("gems", [])]
        setup["gear"] = {row["slot"]: {**{k: row[k] for k in ("base", "goal", "mod") if k in row},
                                      **({"overlayRef": row["item"]} if "item" in row else {})}
                         for row in data.get("items", [])}
        setup["tree"] = {key: [ident(ref) for ref in data.get("passives", {}).get(value, [])]
                         for key, value in EDITOR_PATHS.items()}
        setup["overlayPassives"] = {ident(ref): ref for path in data.get("passives", {}).values()
                                    if isinstance(path, list) for ref in path
                                    if isinstance(ref, dict) and (ref.get("id") or ref.get("name"))}
        phase = {"id": stage["id"], "name": stage.get("name") or stage["label"], "min_level": stage["min_level"],
                 "setup": setup, "overlayStage": stage}
        phase.update({key: stage[key] for key in ("names", "range", "editorial") if key in stage})
        plan["phases"].append(phase)
    cited = {key for part in (build, *build["stages"]) for key in part.get("sources", [])}
    plan["overlaySources"] = {key: sources[key] for key in cited if key in sources}
    return deepcopy(plan)


def bundled_plans(directory=None, stamps=None):
    """Read editable guides shipped with this release; each file uses the import contract. `stamps` receives
    the website's release time of each guide that names one (source.updatedAt)."""
    directory = directory if directory is not None else Path(__file__).parent / "guides"
    plans = {}
    for path in sorted(directory.glob("*.json")):
        try:
            data = _read(path)
            plan = validate_editor_export(data)
            key = plan.get("id")
            if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", key) or key in plans:
                raise ContentError("Eindeutige Build-ID erwartet.")
            plans[key] = plan
            source = data.get("source")
            if stamps is not None and isinstance(source, dict) and (stamp := utc_time(source.get("updatedAt"))):
                stamps[key] = stamp
        except (OSError, ValueError):
            logging.exception("Gebündelter Guide %s konnte nicht geladen werden.", path.name)
    return plans


def import_code(text, *, page=None):
    """A Blueprint code (BSBP1. or BSBP2.) or short link from the website's Schmiedeplan as one editable plan."""
    from poe2_blueprint import read

    document = read(text, page=page) if page else read(text)
    return [read_website_export(validate_editor_export(document), LIMITS["lines"], LIMITS["line"])]


def import_text(text, *, page=None):
    """Plans from a pasted Blueprint code, a buildschmiede.de/b/… short link or a Path of Building 2 export code.
    `page`: the short link's page asked for beforehand (poe2_blueprint.fetch_short_link)."""
    from poe2_blueprint import is_code, short_link_key
    from poe2_build_interchange import pob_code, pob_plan

    text = (text or "").strip()
    if is_code(text) or short_link_key(text):
        return import_code(text, page=page)
    return [validate_editor_export(editor_file(pob_plan(pob_code(text), "Path of Building 2")))]


def guide_address(text):
    """The address of a guide page on buildschmiede.de in a pasted text, or ""; a copy without https counts too."""
    text = (text or "").strip()
    if not text or len(text) > 500 or any(char.isspace() for char in text):
        return ""
    text = re.sub(r"^(?:https?://)?(?:www\.)?", "https://", text, flags=re.I)
    return build_guide_url({"websiteGuide": text}) or ""


def known_guide(text, builds):
    """The id of the build in the Runbook whose guide page a pasted address opens, or None."""
    wanted = guide_address(text)
    if not wanted:
        return None
    return next((build["id"] for build in builds
                 if unquote(build_guide_url(build) or "").casefold() == unquote(wanted).casefold()), None)


PAGE_LINK = re.compile(r"(?:https?://|www\.)\S+|[\w-]+(?:\.[\w-]+)+/\S*", re.I)


def copied_code(text):
    """A copied Path of Building code without the line breaks some pages and mails put into it, or ""."""
    lines = (text or "").split()
    code = "".join(lines)
    if not re.fullmatch(r"[A-Za-z0-9_+/=-]{120,}", code):
        return ""
    # Several lines count only with the start every packed code has: a text of plain words is none.
    return code if len(lines) == 1 or re.match(r"e[AFJN]", code) else ""


# What an import knows about its failure (ContentError.reason), in plain words.
IMPORT_REASONS = {
    "busy": ("Die Website antwortet gerade nicht. Versuch es gleich noch einmal.",
             "The website is not answering right now. Try again in a moment."),
    "gone": ("Hinter diesem Link steht kein Build mehr. Lass dir einen neuen Link geben.",
             "There is no build behind this link any more. Ask for a new link."),
    "newer": ("Dieser Code braucht ein neueres Runbook. Das Update steht unter „Start & Updates“.",
              "This code needs a newer Runbook. You find the update under “Startup & updates”."),
    "poe1": ("Das ist ein Build für PoE 1. Das Runbook liest nur Builds für PoE 2.",
             "This is a build for PoE 1. Runbook only reads builds for PoE 2."),
    "save": ("Der Build ließ sich nicht speichern. Ist die Festplatte voll?",
             "The build could not be saved. Is the disk full?"),
}


def import_problem(kind, value, error=None):
    """What to do after an import that brought no build, in plain words: (German, English). The reader's own message
    (`error`) names the technical reason; the options keep it behind the i."""
    from poe2_blueprint import is_code, short_link_key

    if told := IMPORT_REASONS.get(getattr(error, "reason", "")):
        return told
    if kind == "file":
        if isinstance(error, OSError):
            return ("Die Datei lässt sich nicht öffnen.", "This file cannot be opened.")
        return ("In dieser Datei steckt kein Build. Nimm die Build-Datei selbst, etwa .build, .zip, .json oder .xml.",
                "There is no build in this file. Pick the build file itself, such as .build, .zip, .json or .xml.")
    value = (value or "").strip()
    if not value:
        return ("Kopiere zuerst den Link oder Code deines Builds und klicke dann noch einmal.",
                "Copy the link or code of your build first, then click again.")
    if short_link_key(value):
        return ("Den Build hinter diesem Link kann das Runbook nicht lesen. Lass dir einen neuen Link geben.",
                "Runbook cannot read the build behind this link. Ask for a new link.")
    if guide_address(value):
        return ("Diesen Build kennt dein Runbook noch nicht. Unter „Build auswählen“ stehen alle, die es kennt.",
                "Your Runbook does not know this build yet. “Choose build” lists all it knows.")
    if PAGE_LINK.match(value):
        return ("Diese Seite kann das Runbook nicht lesen. Kopiere dort den Export-Code oder lade die Build-Datei.",
                "Runbook cannot read this page. Copy the export code there or download the build file.")
    if is_code(value) or re.fullmatch(r"[A-Za-z0-9_+/=\s-]{40,}", value):
        if error is None or getattr(error, "reason", "") == "cut":
            return ("Der Code ist nicht vollständig. Kopiere ihn noch einmal ganz.",
                    "The code is not complete. Copy all of it again.")
        return ("In diesem Code steckt kein Build, den das Runbook lesen kann.",
                "There is no build in this code that Runbook can read.")
    return ("Das ist kein Build-Link und kein Build-Code. Kopiere ihn dort, wo du den Build gefunden hast.",
            "This is neither a build link nor a build code. Copy it where you found the build.")


def import_plans(path):
    from poe2_build_interchange import game_archive, pob_code, pob_plan
    from poe2_game_build import game_plan

    path = Path(path)
    raw = _read_bytes(path)
    prefix = raw.removeprefix(b"\xef\xbb\xbf").lstrip()[:1]
    suffix = path.suffix.lower()
    if raw.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"BSBP"):
        return import_code(raw.decode("utf-8-sig", "replace"))
    if suffix == ".zip" or raw.startswith(b"PK\x03\x04"):
        return [validate_editor_export(editor_file(plan)) for plan in game_archive(raw, path.stem)]
    if suffix == ".xml" or prefix == b"<":
        return [validate_editor_export(editor_file(pob_plan(raw, path.stem)))]
    if suffix in (".txt", ".pob", ".pob2") and prefix not in (b"{", b"["):
        try:
            code = raw.decode("utf-8-sig")
        except UnicodeError as error:
            raise ContentError("PoB2: Textdatei erwartet.") from error
        return [validate_editor_export(editor_file(pob_plan(pob_code(code), path.stem)))]
    data = _json(raw)
    if suffix == ".build" or (isinstance(data, dict) and "name" in data and
                               any(key in data for key in ("passives", "skills", "inventory_slots", "ascendancy"))):
        return [validate_editor_export(editor_file(game_plan(data)))]
    if isinstance(data, dict) and data.get("schema") == PACKAGES["builds"]:
        builds, sources = companion_builds(validate_builds(data))
        if not builds:
            raise ContentError("Der Katalog enthält keine Builds.")
        return [{**plan_from_guide(build, sources), "id": build["id"]} for build in builds]
    # A file saved with the website's reconstructed 1.0 tree names new ascendancy nodes by the website's own IDs.
    if isinstance(data, dict):
        from poe2_tree_versions import game_build_ids

        game_build_ids(data.get("build") if isinstance(data.get("build"), dict) else data)
    return [read_website_export(validate_editor_export(data), LIMITS["lines"], LIMITS["line"])]


def export_plan(build, path, website_language=None, *, local_origin=None):
    """Write the editable website contract atomically, including all source and language fields."""
    path = Path(path)
    data = editor_file(website_export(build, website_language) if website_language else build)
    if local_origin is not None:
        data["localOrigin"] = local_origin
    validate_editor_export(data)
    content = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
    if len(content) > FILE_LIMIT:
        raise ContentError("Der Plan ist größer als 8 MB.")
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(content)
        replace_file(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class BuildImportStore:
    def __init__(self, directory):
        self.directory = directory / "build-import-interface"
        self.legacy_directory = directory / "build-planner"
        self.plans = {}
        self.origins = {}
        # Keep old IDs valid so saved HUD build selections still resolve after an update.
        for folder in (self.legacy_directory, self.directory):
            for file in sorted(folder.glob("*.json")):
                if LOCAL_ID.fullmatch(file.stem):
                    try:
                        saved = _read(file)
                        self.plans[file.stem] = validate_editor_export(saved)
                        origin = saved.get("localOrigin")
                        self.origins[file.stem] = origin if origin in ("own", "imported") else "local"
                    except (OSError, ContentError):
                        logging.exception("Build %s konnte nicht geladen werden.", file.name)

    def save(self, build, key=None, *, origin=None):
        key = key or f"build-import-{uuid4().hex}"
        if not LOCAL_ID.fullmatch(key):
            raise ValueError("Ungültige lokale Plan-ID.")
        self.directory.mkdir(parents=True, exist_ok=True)
        origin = origin or self.origins.get(key, "own")
        export_plan(build, self.directory / f"{key}.json", local_origin=origin)
        self.plans[key] = deepcopy(build)
        self.origins[key] = origin
        return key

    def updated_at(self, key):
        """When the local plan was last saved, as a timestamp. A plan saved again lives in the current folder;
        one not saved since the old planner still lies in the old folder."""
        if key not in self.plans:
            return None
        for folder in (self.directory, self.legacy_directory):
            try:
                return (folder / f"{key}.json").stat().st_mtime
            except OSError:
                continue
        return None

    def delete(self, key):
        if key not in self.plans:
            return False
        # Remove the older shadow copy first so it cannot reappear on restart.
        for folder in (self.legacy_directory, self.directory):
            (folder / f"{key}.json").unlink(missing_ok=True)
        del self.plans[key]
        self.origins.pop(key, None)
        return True


def _string(value):
    return value if isinstance(value, str) else ""


def _ref(value):
    return value if isinstance(value, dict) else {}


def guide_sources(build):
    """Read the source table from either an editor export or an existing Runbook plan."""
    return {**_ref(_ref(build.get("provenance")).get("sources")), **_ref(build.get("overlaySources"))}


def _loadout(setup, original):
    gems = []
    for gem in setup.get("gems", []):
        sockets = []
        for socket in gem.get("sockets", []):
            value = {"id": socket} if isinstance(socket, str) else _ref(socket)
            if value.get("id"):
                ref = _ref(value.get("overlayRef")) or {"id": value["id"]}
                sockets.append({**ref, "kind": "skill"} if value.get("kind") == "skill" else ref)
        supports = [ref for ref in sockets if ref.get("kind") != "skill"]
        group = {"skill": _ref(gem.get("overlayRef")) or {"id": gem["id"]}, "supports": supports}
        if len(sockets) != len(supports):
            group["sockets"] = sockets
        gems.append(group)
    items = []
    for slot, gear in setup.get("gear", {}).items():
        name = next((_string(gear.get(k)) for k in ("sourceName", "unique", "item", "base") if gear.get(k)), "")
        row = {k: gear[k] for k in ("base", "goal", "mod") if gear.get(k)}
        if item := _ref(gear.get("overlayRef")) or ({"name": name} if name else None):
            row["item"] = item
        if row:
            items.append({"slot": slot, **row})
    passives = {}
    for raw, key in EDITOR_PATHS.items():
        refs = []
        for value in setup.get("tree", {}).get(raw, []):
            node = str(value)
            ref = _ref(_ref(setup.get("overlayPassives")).get(node)) or {"id": node}
            note = _string(_ref(setup.get("treeNotes")).get(node))
            refs.append({**ref, **({"note": note} if note else {})})
        if refs:
            passives[key] = refs
    result = {"gems": gems, "items": items, "passives": passives}
    if original.get("treeUrl"):
        result["treeUrl"] = original["treeUrl"]
    return result


def _guide_text(stage, phase, *, website_guide=False):
    plain = plain_guide_text

    for key in ("next", "quick"):
        if key in stage:
            stage[key] = plain(stage[key])
    for key in ("skills", "craft", "passives", "nextSteps", "playstyle", "why", "quests"):
        if key in stage:
            stage[key] = [plain(line) for line in stage[key]]
    lines = [line.strip() for line in _string(phase.get("note")).splitlines() if plain(line)]
    if not website_guide:
        lines = [plain(line) for line in lines]
    if len(lines) > 1:
        stage.setdefault("quick", lines[0])
    if lines and not (stage.get("next") or stage.get("nextSteps") or
                      any(stage.get("editorial", {}).get("next", {}).values())):
        if website_guide and len(lines) > 1:
            stage["nextSteps"] = lines[1:]
        else:
            stage["next"] = stage["reference_next"] = "\n".join(lines[1:] or lines)
            if website_guide:
                stage["nowNote"] = lines[0]
    hints = _ref(phase.get("guideHints"))
    # The editor writes its stat priorities a second time as gear hints; the HUD shows them from the setup instead.
    derived = (bool(_ref(phase.get("setup")).get("statPriorities"))
               and hints.get("gear") == phase.get("plannerPriorityHints"))
    for group, field in (("gems", "skills"), ("gear", "craft"), ("tree", "passives")):
        if group == "gear" and derived:
            continue
        if isinstance(hints.get(group), list):
            stage.setdefault(field, []).extend(line.strip() if website_guide else plain(line)
                                              for line in hints[group] if plain(line))
    text = _ref(phase.get("guideText"))
    blocks = text.get("blocks")
    placements = {"gems": "skills", "gemPriority": "skills", "rotation": "skills", "gear": "craft", "itemPriority": "craft",
                  "crafting": "craft", "tree": "passives", "asc": "passives"}
    for block in [*({"type": key, "text": value} for key, value in text.items() if isinstance(value, str)),
                  *(blocks if isinstance(blocks, list) else ())]:
        block = _ref(block)
        body = plain(block.get("text"))
        if body:
            kind = _string(block.get("placement") or block.get("type"))
            field = placements.get(kind)
            # Titled sections for the HUD pages; the flat lines below stay for search and older readers.
            stage.setdefault("guideBlocks", []).append(
                {"topic": field or "playstyle", "title": plain(block.get("title")), "text": body,
                 **({"ordered": True} if kind in ("gemPriority", "itemPriority") else {})})
            if field:
                stage.setdefault(field, []).append(body)
            elif not stage.get("quick"):
                stage["quick"] = body
            else:
                stage.setdefault("notes", []).append(body)


ROTATION_SITUATIONS = ("clear", "boss")


def _localized(row, key):
    """A text field together with the editor's language variants (key + "I18n")."""
    result = {}
    if text := plain_guide_text(row.get(key)):
        result[key] = text
    variants = row.get(key + "I18n")
    if isinstance(variants, dict):
        clean = {lang: plain_guide_text(value) for lang, value in variants.items()
                 if lang in ("de", "hybrid", "en") and plain_guide_text(value)}
        if clean:
            result[key + "I18n"] = clean
    return result


def _guide_setup(stage, phase):
    """Carry rotation, weapon sets, key gems, setup notes and stat priorities of a published guide phase."""
    setup = _ref(phase.get("setup"))
    rotations = {}
    for situation, steps in _ref(setup.get("rotations")).items():
        if situation not in ROTATION_SITUATIONS or not isinstance(steps, list):
            continue
        rows = []
        for step in map(_ref, steps):
            skills = step.get("skills")
            skills = list(dict.fromkeys(ident for ident in skills if isinstance(ident, str) and ident)) \
                if isinstance(skills, list) else []
            row = {"skills": skills, **_localized(step, "note")}
            if len(row) > 1 or skills:
                rows.append(row)
        if rows:
            rotations[situation] = rows
    if rotations:
        stage["rotations"] = rotations
    advice = _ref(setup.get("setAdvice"))
    if sets := {key: value for weapon_set in ("I", "II") for key, value in _localized(advice, weapon_set).items()}:
        stage["setAdvice"] = sets
    text = _ref(phase.get("guideText"))
    if isinstance(text.get("keyGems"), list):
        if gems := list(dict.fromkeys(ident for ident in text["keyGems"] if isinstance(ident, str) and ident)):
            stage["keyGems"] = gems
    if notes := {key: plain_guide_text(value) for key, value in _ref(text.get("notes")).items()
                 if key.startswith(("gem:", "item:")) and plain_guide_text(value)}:
        stage["setupNotes"] = notes
    priorities = {}
    for slot, rows in _ref(setup.get("statPriorities")).items():
        if isinstance(rows, list) and (rows := [entry for row in rows if (entry := _localized(_ref(row), "text"))]):
            priorities[slot] = rows
    if priorities:
        stage["statPriorities"] = priorities
    if purposes := {slot: value for slot, value in _ref(text.get("gearPriority")).items() if isinstance(value, str)}:
        stage["gearPriority"] = purposes


def _gem_references(phase):
    refs = phase.get("gemReferences")
    if not isinstance(refs, list):
        return []
    result = []
    for row in refs:
        if not isinstance(row, dict) or not (ident := _string(row.get("id")).strip()):
            continue
        ref = {"id": ident}
        if row.get("kind") in ("skill", "support"):
            ref["kind"] = row["kind"]
        if name := _string(row.get("name")).strip():
            ref["name"] = name
        if label := _string(row.get("label")).strip():
            ref["note"] = label
        result.append(ref)
    return result


def phase_level(phase):
    """The level a phase starts at: its own field, else what its range says; None where neither names one."""
    phase_range = _string(phase.get("range"))
    match = LEVEL.search(phase_range)
    if match and LEVEL_UPPER_BOUND.search(phase_range[:match.start()]):
        match = None
    level = phase.get("min_level")
    if type(level) is not int:
        if match is None:
            return None
        level = int(next(value for value in match.groups() if value))
    return level if 1 <= level <= 100 else None


def guide_build(key, build):
    stages = []
    website_guide = build.get("isGuide") is True or bool(_ref(build.get("officialGuide")))
    for index, phase in enumerate(build.get("phases") or [{"id": "setup", "name": build["name"], "setup": build}]):
        original = deepcopy(_ref(phase.get("overlayStage")))
        stage = {k: original[k] for k in ("quick", "next") if isinstance(original.get(k), str)}
        for field in ("skills", "craft", "passives", "sources", "nextSteps", "playstyle", "why", "quests"):
            if isinstance(original.get(field), list):
                stage[field] = [value for value in original[field] if isinstance(value, str)]
        phase_range, minimum = _string(phase.get("range")), phase_level(phase)
        # Without a level a phase is picked by hand; only the first one still holds from the start.
        start = 1 if index == 0 and not phase_range and type(phase.get("min_level")) is not int else 101
        stage.update(id=phase["id"], label=" · ".join(filter(None, (phase["name"], phase_range))),
                     min_level=minimum or start, manual_phase=minimum is None,
                     loadout=_loadout(phase["setup"], _ref(original.get("loadout"))))
        if phase.get("guideSection") in ("act1", "act2", "act3", "act4", "act5", "act6"):
            stage["guide_section"] = phase["guideSection"]
        if "names" in phase:
            stage.update(name=phase["name"], names=deepcopy(phase["names"]), range=phase_range)
        if "editorial" in phase:
            stage["editorial"] = deepcopy(phase["editorial"])
        # Only the internal HUD projection carries the editor's imported rolls and socketed items.
        # Keep the published read-only build catalogue's references in their original format.
        setup = phase["setup"]
        stage["plannerGear"] = _ref(setup.get("gear"))
        stage["plannerGems"] = setup.get("gems", [])
        stage["passiveSetup"] = {field: setup[field] for field in ("className", "ascendancy", "treeOptions")
                                 if field in setup}
        if assessment := _ref(phase.get("assessment")):
            stage["assessment"] = deepcopy(assessment)
        if references := _gem_references(phase):
            stage["gemReferences"] = references
        _guide_text(stage, phase, website_guide=website_guide or bool(stage.get("assessment")) or bool(references))
        _guide_setup(stage, phase)
        if index == 0 and (intro := _string(build.get("guideIntro"))):
            stage.setdefault("quick", intro)
        if notes := stage.pop("notes", []):
            stage.setdefault("playstyle", []).extend(notes)
        cited = phase.get("sources", phase.get("sourceIds", stage.get("sources", build.get("sources", []))))
        stage["sources"] = [f"{key}:{ref}" for ref in cited if isinstance(ref, str)] if isinstance(cited, list) else []
        stages.append(stage)
    author = _string(build.get("author")) or _string(_ref(build.get("provenance")).get("author"))
    guide_url = build_guide_url(build)
    return {"id": key, "name": build["name"], "author": author,
            "className": _string(build.get("className")) or LEGACY_BUILD_CLASSES.get(key, ""),
            "origin": "build-import",
            **({"website_guide": True} if website_guide else {}),
            "sources": [f"{key}:{ref}" for ref in build.get("sources", []) if isinstance(ref, str)]
            if isinstance(build.get("sources"), list) else [],
            "glossary": {key: value for key, value in _ref(build.get("glossary")).items() if isinstance(value, str)},
            **{field: deepcopy(build[field]) for field in
               ("editorial", *WEBSITE_FIELDS, "buildTags", "toolRecommendations") if field in build},
            **{field: text for field in ("guideTitle", "classNotes") if (text := plain_guide_text(build.get(field)))},
            **({"websiteGuide": guide_url} if guide_url else {}),
            "stages": stages}
