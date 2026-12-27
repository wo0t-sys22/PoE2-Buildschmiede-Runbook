"""Classes and Ascendancies as Lexicon terms, built from the catalogue's passive tree.

An Ascendancy term names its class and its starting point and links its notables and the skills they grant. Every
Ascendancy node and every granted skill links back to the term, so a node found by name never ends in a dead end.
The 1.0 preview keeps its own terms for the classes and Ascendancies the catalogue does not know yet.
"""

from functools import lru_cache
import re

from poe2_build_art import PORTRAIT
from poe2_preview import ASCENDANCY_LABELS, CLASS_LABELS, _slug, name_key


# The build editor lists these eight classes; the 1.0 classes follow with the game export.
CLASS_DE = {"Ranger": "Waldläuferin", "Witch": "Hexe", "Sorceress": "Zauberin", "Mercenary": "Söldner",
            "Warrior": "Krieger", "Monk": "Mönch", "Huntress": "Jägerin", "Druid": "Druide"}
NEW_CLASS_DE = {"Duelist": "Duellant", "Shadow": "Schatten"}
CLASS_LABELS_DE = {**CLASS_DE, **NEW_CLASS_DE}
GRANTS = re.compile(r"^Grants Skill: (.+)$")


def _catalogue():
    from poe2_lexicon import catalogue  # poe2_lexicon imports this module for its terms
    return catalogue()


@lru_cache(maxsize=1)
def ascendancies():
    """Each catalogue Ascendancy by English name: class, starting node, notables, small nodes and granted skills."""
    data = _catalogue()
    tree = data.get("plannerTree", {})
    roots, names = tree.get("ascRoots", {}), data.get("ascendancyLabelsDe", {})
    skills = {row["name"] for row in data["skills"].values()}
    result = {}
    for class_name, row in tree.get("classes", {}).items():
        for name in row.get("ascendancies", ()):
            root = data["nodes"].get(roots.get(name, ""), {})
            # The German starting node has a name of its own: "Barbar" on the Kriegsbringer's tree.
            result[name] = {"name": name, "de": names.get(name) or root.get("de") or name,
                            "class": class_name, "root": roots.get(name, ""),
                            "start": root.get("name", ""), "image": tree.get("ascArt", {}).get(name, ""),
                            "notables": [], "small": 0, "skills": []}
    for ident, row in data["nodes"].items():
        entry = result.get(row.get("class") or "")
        if not entry or ident == entry["root"]:
            continue
        if row.get("type") == "notable":
            entry["notables"].append(row["name"])
        else:
            entry["small"] += 1
        entry["skills"].extend(match.group(1) for line in row.get("stats", ())
                               if (match := GRANTS.match(line)) and match.group(1) in skills)
    for entry in result.values():
        entry["skills"] = list(dict.fromkeys(entry["skills"]))
    return result


@lru_cache(maxsize=1)
def classes():
    tree = _catalogue().get("plannerTree", {})
    return {name: {"name": name, "de": CLASS_LABELS_DE.get(name, name), "image": row.get("image", ""),
                   "ascendancies": list(row.get("ascendancies", ()))}
            for name, row in tree.get("classes", {}).items()}


@lru_cache(maxsize=None)
def base_class(name):
    """The class a class or Ascendancy name stands for, in English or German as Client.txt and the builds write it,
    else ""."""
    key = str(name or "").strip().casefold()
    owners = [(row["name"], row) for row in classes().values()] + [(row["class"], row) for row in ascendancies().values()]
    return next((owner for owner, row in owners if key and key in (row["name"].casefold(), row["de"].casefold())), "")


def term_id(name, role):
    return f"{role}.{_slug(name)}"


def _modes(de, hybrid, en):
    return {"de": de, "hybrid": hybrid, "en": en}


def _poe2db(name):
    """Every Lexicon term names a source; PoE2DB has a page for each class and Ascendancy."""
    return [{"label": "PoE2DB", "url": "https://poe2db.tw/us/" + name.replace(" ", "_")}]


@lru_cache(maxsize=1)
def ascendancy_terms():
    """The catalogue's classes and Ascendancies as Lexicon terms, by ID."""
    entries = {}
    for row in classes().values():
        names = [ascendancies()[name] for name in row["ascendancies"] if name in ascendancies()]
        ident = term_id(row["name"], "class")
        entries[ident] = {
            "id": ident, "slug": f"klasse-{_slug(row['name'])}",
            "title": _modes(row["de"], row["name"], row["name"]),
            "summary": _modes("Klasse mit den Aszendenzklassen " + ", ".join(asc["de"] for asc in names) + ".",
                              "Klasse mit den Aszendenzklassen " + ", ".join(asc["name"] for asc in names) + ".",
                              "A class with the Ascendancies " + ", ".join(asc["name"] for asc in names) + "."),
            "article": [], "aliases": list(dict.fromkeys((row["name"], row["de"]))),
            "role": "gem", "topic": "class", "topicLabel": CLASS_LABELS, "links": _poe2db(row["name"]),
        }
        if row["image"]:
            entries[ident]["imageLocal"] = PORTRAIT + row["image"]
    for row in ascendancies().values():
        ident = term_id(row["name"], "ascendancy")
        class_de = classes().get(row["class"], {}).get("de", row["class"])
        counts = (len(row["notables"]), row["small"])
        entries[ident] = {
            "id": ident, "slug": f"aufstiegsklasse-{_slug(row['name'])}",
            "title": _modes(row["de"], row["name"], row["name"]),
            "summary": _modes(f"Aszendenzklasse der Klasse {class_de}.", f"Aszendenzklasse der Klasse {row['class']}.",
                              f"An Ascendancy of the {row['class']} class."),
            "article": [_modes(
                f"Im Aufstiegsbaum beginnt sie am Startpunkt {row['de']}. Dazu kommen {counts[0]} bedeutende und"
                f" {counts[1]} kleine Knoten.",
                f"Im Aufstiegsbaum beginnt sie am Startpunkt {row['start']}. Dazu kommen {counts[0]} Notables und"
                f" {counts[1]} kleine Knoten.",
                f"Its Ascendancy tree starts at {row['start']}, with {counts[0]} notables and {counts[1]} small nodes.")],
            "aliases": list(dict.fromkeys((row["name"], row["de"]))),
            "role": "gem", "topic": "ascendancy", "topicLabel": ASCENDANCY_LABELS, "ascendancy": True, "links": _poe2db(row["name"]),
        }
        if row["image"]:
            entries[ident]["imageLocal"] = PORTRAIT + row["image"]
    return entries


@lru_cache(maxsize=1)
def _granted_by():
    granted = {}
    for row in ascendancies().values():
        data = _catalogue()["nodes"]
        for node in data.values():
            if node.get("class") != row["name"]:
                continue
            for line in node.get("stats", ()):
                if (match := GRANTS.match(line)) and match.group(1) in row["skills"]:
                    granted.setdefault(name_key(match.group(1)), []).append((row["name"], node["name"]))
    return granted


def root_ascendancy(ident):
    """The Ascendancy whose starting node has this ID, or ""."""
    return next((row["name"] for row in ascendancies().values() if row["root"] == ident), "")


def owner_name(owner, language):
    """An Ascendancy's name as the Lexicon shows it: German in DE, English otherwise."""
    row = ascendancies().get(owner)
    return row["de"] if row and language == "de" else owner


def ascendancy_relations(group, facet, record):
    """The class, Ascendancy, starting point, notables and skills of a term, node or skill, by RELATION_LABELS key.

    References are ("term", id), ("gem", name) or ("node", ascendancy, name), resolved like preview_relations.
    """
    groups = []
    # An editorial term that stands for a class or Ascendancy names its catalogue term.
    ident = (record.get("ascendancyTerm") or record.get("id", "")) if group == "terms" else ""
    if ident.startswith("class."):
        row = next((row for row in classes().values() if term_id(row["name"], "class") == ident), None)
        if row:
            groups.append(("ascendancies", [("term", term_id(name, "ascendancy")) for name in row["ascendancies"]]))
    elif ident.startswith("ascendancy."):
        row = next((row for row in ascendancies().values() if term_id(row["name"], "ascendancy") == ident), None)
        if row:
            groups.append(("class", [("term", term_id(row["class"], "class"))]))
            if row["start"]:
                groups.append(("start", [("node", row["name"], row["start"])]))
            groups.append(("notables", [("node", row["name"], name) for name in row["notables"]]))
            groups.append(("skills", [("gem", name) for name in row["skills"]]))
    elif group == "nodes" and facet in ("skill", "support"):
        nodes = _granted_by().get(name_key(record.get("name")), ())
        groups.append(("granted", [("node", owner, name) for owner, name in nodes]))
        groups.append(("ascendancy", [("term", term_id(owner, "ascendancy")) for owner in dict.fromkeys(o for o, _ in nodes)]))
    elif group == "nodes" and record.get("class") in ascendancies():
        groups.append(("ascendancy", [("term", term_id(record["class"], "ascendancy"))]))
        groups.append(("grants", [("gem", match.group(1)) for line in record.get("stats", ())
                                  if (match := GRANTS.match(line))]))
    return tuple((key, refs) for key, refs in groups if refs)
