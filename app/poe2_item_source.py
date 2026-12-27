"""Where an item drops, from the Lexicon and the client's base data: the line every price check shows (Fabi,
22.12.2026: "Die Tipps für die Fundorte nehmen wir auch im Preis-Check direkt mit rein ohne umschalten zu müssen").

Data and words, no window: item_source() names a unique's or a Lineage Support's documented places, or the level a base
drops from; chip_words() and source_tip() say it in the three languages. What nobody documented stays empty (None): no
guess, no "unknown". It reads local data only, so it is there while the Trade search still runs.
"""

from dataclasses import dataclass, replace
from functools import lru_cache

RARITIES = ("normal", "magic", "rare")
CAPTION = {"de": "Fundort", "hybrid": "Fundort", "en": "Where to find"}


@dataclass(frozen=True)
class Place:
    """Where a unique or Lineage Support drops, as the Lexicon has it. `title`, `map` and `hint` in de/hybrid/en."""
    ident: str
    title: dict
    map: dict | None = None
    access: tuple = ()       # (English name, German name) of the key items
    hint: dict | None = None
    anywhere: bool = False   # listed as a global drop: no fixed place
    patch: str = ""


@dataclass(frozen=True)
class Source:
    """An item's places, or for a base the level it drops from."""
    places: tuple = ()
    level: int = 0


# ---------------------------------------------------------------- places

@lru_cache(maxsize=1)
def _boss_places():
    """({unique: places}, {support id: places}) from the Lexicon's bosses."""
    from poe2_lexicon import bundled_lexicon

    entries = bundled_lexicon()
    uniques, supports = {}, {}
    for ident, entry in entries.items():
        drops = [drop for drop in entry.get("drops", ()) if drop.get("kind") in ("unique", "support")]
        if not drops:
            continue
        where = next((entries[key]["title"] for key in entry.get("related", ())
                      if key.startswith("map.") and key in entries), None)
        place = Place(ident, entry["title"], where,
                      tuple((item["name"], item.get("de") or item["name"]) for item in entry.get("access", ())),
                      patch=entry.get("patch", ""))
        for drop in drops:
            found = (uniques if drop["kind"] == "unique" else supports).setdefault(drop["ref"], [])
            # A boss in several states (Manoki, the Chosen/Defiled/Fevered) is one place. Two bosses of one map (It That
            # Was Esh and It That Was Tul) are two.
            boss = entry["title"]["en"].split(",")[0]
            if not where or all((known.map, known.title["en"].split(",")[0]) != (where, boss) for known in found):
                found.append(place)
    return uniques, supports


def unique_places(name):
    return tuple(_boss_places()[0].get(name, ()))


def _summary(ident, location):
    """The location's summary, None where it lists what drops there without naming this support: the Arbiter of
    Divinity's names two of its four."""
    from poe2_lexicon import catalogue

    supports, text = catalogue()["supports"], location["summary"]
    names = {drop["supportId"]: supports.get(drop["supportId"], {}).get("name") for drop in location["drops"]}
    listed = [key for key, name in names.items() if name and name in text["en"]]
    return text if ident in listed or not listed else None


def support_places(ident):
    """A Lineage Support's places: the bosses of the 1.0 Lexicon and the maps of the reviewed list of Lineage sources
    that none of them stands in (Paquate's Pact: The Bodach and the Sealed Vault), else that list. Its hint on
    reaching a map goes with the boss of that map as well."""
    from poe2_lexicon import bundled_lexicon, lineage_sources

    sources = lineage_sources()
    listed = []
    for key, drop in sources.by_support.get(ident, ()):
        location = sources.locations[key]
        listed.append(Place(key, location["title"],
                            hint=drop.get("note") or location.get("tooltipSummary") or _summary(ident, location),
                            anywhere=key == "website.global-lineage-drops"))
    bosses = _boss_places()[1].get(ident, ())
    hints = {place.title["en"]: place.hint for place in listed}
    if not bosses:
        return tuple(listed)
    maps = ({entry["title"]["en"] for entry in bundled_lexicon().values() if entry.get("kind") == "map"}
            - {place.map["en"] for place in bosses if place.map})
    return (*(replace(place, hint=hints.get((place.map or place.title)["en"])) for place in bosses),
            *(place for place in listed if place.title["en"] in maps))


@lru_cache(maxsize=1)
def _lineage_names():
    """{English name: id} of the Lineage Supports."""
    from poe2_lexicon import catalogue, is_lineage_support

    return {row["name"]: ident for ident, row in catalogue()["supports"].items()
            if row.get("name") and is_lineage_support(row)}


def _drop_level(base):
    """The level the client lets the base drop from, 0 for a base the crafting data does not have."""
    from poe2_crafting_engine import bench

    return (bench().bases.get(base) or {}).get("dropLevel") or 0


def item_source(listing):
    """The Source of a trade item (poe2_item_actions.trade_item), None without a documented one. A base without
    a level of its own (1) has nothing to say."""
    if listing is None:
        return None
    if listing.unique:
        places = unique_places(listing.unique)
    elif listing.rarity == "unique":
        return None
    elif listing.rarity in RARITIES:
        level = _drop_level(listing.base)
        return Source(level=level) if level > 1 else None
    else:
        places = support_places(_lineage_names().get(listing.base, ""))
    return Source(places) if places else None


def warm_sources():
    """Reads the Lexicon's bosses and the bases ahead of the first check (0.4 s cold); touches no widget."""
    _boss_places()
    _lineage_names()
    _drop_level("")


# ---------------------------------------------------------------- words

def _say(language, de, hybrid, en):
    return {"de": de, "en": en}.get(language, hybrid)


def place_title(place, language):
    """The place without the Lexicon's heading: "Xesht · Lineage Supports" is Xesht."""
    if place.anywhere:
        return _say(language, "Globaler Drop", "Global Drop", "Global drop")
    return place.title[language].split(" · ")[0]


def chip_words(source, language):
    """(words, rest) of the chip: the boss and " · " its map, or the base's level. The rest gives way in a narrow
    window, the tooltip has it."""
    if not source.places:
        level = source.level
        return _say(language, f"Basis-Drop ab Stufe {level}", f"Base droppt ab Level {level}",
                    f"Base drops from level {level}"), ""
    first = source.places[0]
    if len(source.places) > 1:
        return place_title(first, language), f" {_say(language, 'oder', 'oder', 'or')} {place_title(source.places[1], language)}"
    return place_title(first, language), f" · {first.map[language]}" if first.map else ""


def place_lines(place, language):
    if place.anywhere:
        return [_say(language, "Als globaler Drop gelistet: kein bestimmter Boss, keine feste Karte.",
                     "Als Global Drop gelistet: kein bestimmter Boss, keine feste Map.",
                     "Listed as a global drop: no particular boss, no fixed map.")]
    boss = place.ident.startswith("boss.")
    lines = [f"Boss: {place_title(place, language)}" if boss else place_title(place, language)]
    if place.map:
        lines.append(f"{_say(language, 'Karte', 'Map', 'Map')}: {place.map[language]}")
    if place.access:
        keys = ", ".join(german if language == "de" else english for english, german in place.access)
        lines.append(f"{_say(language, 'Zugang', 'Zugang', 'Access')}: {keys}")
    if place.hint:
        lines.append(place.hint[language])
    return lines


def source_tip(source, language):
    """(title, text) of the chip's tooltip."""
    if not source.places:
        level = source.level
        return CAPTION[language], _say(
            language, f"Diese Basis fällt erst ab Gegenstandsstufe {level}.",
            f"Diese Base droppt erst ab Itemlevel {level}.", f"This base drops from item level {level} on.")
    return CAPTION[language], "\n\n".join("\n".join(place_lines(place, language)) for place in source.places)
