"""„Mein Charakter“: what the Runbook knows about the player's own character, without any window.

The character is the one of the Blueprint planner (poe2_blueprint_data.BlueprintProgress.character): one stock, whoever
imports it. Beside it lies a short history of its imports, so the next one can say what became better.

    store = CharacterStore(BlueprintProgress(folder))
    result = store.import_code(text)              an Import: result.kind "first", "progress", "same" or "other"
    sheet = store.sheet("de")                     a Sheet, None without a character; store.trouble "locked"/"broken"
    store.sheet("de", guide=(data, index))        with the wishes of a guide's phase (BlueprintData and its index)
    store.forget()                                the character and its history

    sheet.title, sheet.level, sheet.skills        "Lich", 92, the Skills with their pictures, the main one first
    sheet.imported, sheet.before                  when it was imported and the import it is compared with (None: first)
    sheet.resists                                 (Resist(key, label, value, cap, missing=23, complete=True, …), …)
    sheet.values                                  (Value(key="life", label="Leben", text="3.443", complete=True), …)
    sheet.changes                                 (Change(label, before="52 %", after="75 %", better=True), …)
    sheet.places                                  {"helm": Rating(state="good"|"ok"|"weak"|"unique"|"empty"|"open")}
    sheet.label("off1")                           "Nebenhand", with its number only where the weapon sets differ
    sheet.hand("main1")                           where the item for a hand is: "main2" when only that set names one
    sheet.flaws("off1")                           ("Qualität 0 %", "2 Fassungen leer"): what is left to do on the item
    sheet.cheap                                   (Cheap(kind="socket", title="3 leere Fassungen", places=(…)), …)
    sheet.next                                    up to three Upgrades, the most useful first
    sheet.recommends("belt")                      whether its Upgrade is worth telling, the same everywhere
    sheet.trade_off("ring1")                      ("Chaos nur statt Rarity", why), at one place at most
    search_link(upgrade, league, app)             the trade site's search behind "Suchen", "" without one
    upgrade.craft                                 (base, level, wishes) for CraftingWindow.take_goal, None without one

Nothing here asks a server, reads the clipboard or starts a search. Texts are in the reader's language.

What counts as known: Path of Building writes its own results into the code (<PlayerStat>), poe.ninja does as well.
They are taken as they are. Without them, or after an item was changed by hand, the Rechenkern works the values out; one
that hangs on a line it does not understand is `complete=False` and never compared as if it were sure.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from functools import cached_property, lru_cache
import json
import logging
import math
from pathlib import Path
import re

from poe2_blueprint_calc import ELEMENTS, RESISTANCES
from poe2_blueprint_data import MAPS_LEVEL, SLOT_WEIGHT, Character, number_text, say
from poe2_blueprint_match import (CROSSED, NAMES, all_items, base_name, compare, group_of, in_both_sets, item_class,
                                  same_item, two_handed)
from poe2_files import replace_file
from poe2_lexicon import GERMAN_ITEM_TYPES, catalogue
from poe2_trade_interest import CLASSES, TIER_QUALITY, interest, theme
from poe2_website_content import ContentError

HISTORY_FILE = "blueprint-character-history.json"
KEEP = 5  # imports of one character
CHARACTERS = 4  # characters the history knows, so a look at another one costs nothing
SHARED_ITEMS = 2  # the same items in two imports: the same character
SHARED_TREE = .8  # or this much of the older passive tree is still there
TREE_ENOUGH = 15  # passives, below that a tree says nothing
UNCHANGED = .01  # of a value: a smaller difference is rounding

STATS = ("life", "energyShield", "ward", "mana", "armour", "evasion", "spiritTotal")
POB_KEYS = {"life": "Life", "energyShield": "EnergyShield", "ward": "Ward", "mana": "Mana", "armour": "Armour",
            "evasion": "Evasion", "spiritTotal": "Spirit", "fire": "FireResist", "cold": "ColdResist",
            "lightning": "LightningResist", "chaos": "ChaosResist"}
STAT_LABELS = {"life": ("Leben", "Life"), "energyShield": ("Energieschild", "Energy Shield"),
               "ward": ("Runenschutz", "Runic Ward"), "mana": ("Mana", "Mana"), "armour": ("Rüstung", "Armour"),
               "evasion": ("Ausweichwert", "Evasion"), "spiritTotal": ("Wille", "Spirit"),
               **{key: NAMES[key] for key in RESISTANCES}}
# The words of a line that may change a value; what the Rechenkern leaves open counts only for these.
TOUCHES = {"life": r"maximum life|\blife\b.*converted|strength|attributes", "ward": r"runic ward",
           "energyShield": r"energy shield|defences", "mana": r"maximum mana|intelligence|attributes",
           "armour": r"\barmour\b|defences", "evasion": r"evasion|defences", "spiritTotal": r"\bspirit\b",
           **{key: rf"(?:{key}|elemental|all)\b.*\bresistances?\b|^\D*{key} resistance|resistances? (?:are|is)\b"
              for key in RESISTANCES}}
CHAOS_INOCULATION = "56349"

GOOD, OK = .5, .28  # a slot's score from here on is green, yellow
WORTH = {3: 1, 2: .8, 1: .35, 0: 0}  # a modifier's part in the score by how much this character wants it
HELPS = 2  # from this weight on a modifier is one the character wants
OLD_BASE = .6  # a base this far below the character's level holds an item back
OLD_BASE_COST = .75
STRONG = .7  # from this share of its best on a modifier counts as strong
UNKNOWN_QUALITY = .5
FILLER_LOSS = .3  # of the bar of a filler: a high tier of what the build has no use for is still no strong modifier
FILLERS = 2  # with this many of them an item is not "good": something better fits in their place
FULL_QUALITY = 20
WITHIN = 3  # tiers below the best one the character can wear: what a search asks of a new modifier
WEAK_FIRST = 1.5  # a weak item comes before one that could only be better, unless that one brings clearly more
SMALL_LOSS = 10  # percent of a resistance: what an own item gives beyond it is asked for before anything new
NO_SKILLS = ("Default Attack", "Explode")  # what Path of Building lists as skills beside the gems
NEXT = 3
TITLE_WIDTH = 40  # letters of "Fokus mit Kälte- und Blitzwiderstand"
CHAOS_WORTH = .4  # of an elemental resistance: few builds need it at the cap
ROOM = {"magic": 2, "normal": 0}  # modifiers an item holds by its rarity; a rare one 6, a rare jewel 4
RARE_ROOM, JEWEL_ROOM = 6, 4
# What a passive or item says that makes a place no gap: (its line, the slots or flasks that stay empty for good reason).
NOT_NEEDED = ((re.compile(r"while both of your hand slots are empty", re.I), "hands"),
              (re.compile(r"cannot use charms|per empty charm slot|each of your empty charm slots", re.I), "charms"),
              (re.compile(r"^maximum life is 1$|^cannot recover life other than", re.I), "Life Flask"),
              (re.compile(r"^you have no mana$", re.I), "Mana Flask"))
# Mana in all its forms and light: they roll high and say little (Fabi, 26.12.2026), unless the build lives on mana.
FILLER = re.compile(r"\bmana (?:recovery|regeneration)|\bas mana\b|\bmaximum mana\b|\bmana leeched|mana gained|mana per enemy"
                    r"|light radius", re.I)
NO_FILLER = re.compile(r"mana before life|per \d+ maximum mana|\bas armour|life and mana|spell|minion|allies", re.I)
# A build that lives on mana: this much of its damage goes to mana first, or something grows with the mana it has.
MANA_FIRST = re.compile(r"^(?:(\d+)% of|all) (?:elemental )?damage is taken from mana before life", re.I)
MANA_SHIELD = 20
MANA_LINES = re.compile(r"per \d+ (?:of )?(?:your )?maximum mana\b|energy shield to maximum mana|of (?:your )?maximum mana as",
                        re.I)
MANA_GEMS = re.compile(r"based o(?:n|ff of) your (?:maximum|current) mana", re.I)
ALLIED = re.compile(r"\bminions?\b|\ballies\b|\bcompanions?\b", re.I)
# A build with minions spends its passives on them: others have at most three such lines, one with a wolf at its side
# too. A small tree cannot tell yet.
ALLIED_PASSIVES, SMALL_TREE = 5, 20
SUMMONS = frozenset({"minion", "companion", "command", "undead"})  # skeletons and spectres are only "Undead"
# An attribute in a line that is no plain "+31 to Strength": something builds on it.
ATTRIBUTES = {"strength": "Str", "dexterity": "Dex", "intelligence": "Int"}
PLAIN_ATTRIBUTE = re.compile(r"^[+-]?[\d.]+%? (?:to |increased |reduced )(?:(?:all|any|and|or|strength|dexterity|intelligence"
                             r"|attributes?)[, ]*)+$|attribute requirements", re.I)
LOOSE = 3  # from so many own modifiers beside the new one on, a search may miss one of them; in a long one from two on
SKILL_LEVELS = re.compile(r"level of all (.+?) skills?\b", re.I)
DAMAGE = re.compile(r"\b(fire|cold|lightning|chaos|physical|elemental)\b(?: \w+)?? damage", re.I)
GOOD_WORTH = .4  # of a place whose item is good already
RING_BASES = {"fire": "Ruby Ring", "cold": "Sapphire Ring", "lightning": "Topaz Ring", "chaos": "Amethyst Ring"}
WISHES = 4  # lines of one search: more of them find nothing
JEWELLERY = ("ring", "amulet", "belt")
AFFIX = re.compile(r"^(Prefix|Suffix):\s*((?:\{[^}]*\})*)\s*(\S+)$")
FLAG = re.compile(r"\{([^}]*)\}")
NUMBER = re.compile(r"\d+(?:\.\d+)?")
SOCKETS = re.compile(r"^(?:Sockets?|Fassungen?):[ \t]*(S(?:[ \t-]+S)*)[ \t]*$", re.I | re.M)
QUALITY = re.compile(r"^(?:Quality|Qualität):\s*\+?(\d+)\s*%?\s*(?:\(augmented\))?\s*$", re.I | re.M)
CATALYST = re.compile(r"^CatalystQuality:\s*([1-9]\d*)\s*$", re.I | re.M)
CATALYST_NAME = re.compile(r"^Catalyst:[ \t]*(.+?)(?: Catalyst)?[ \t]*$", re.I | re.M)
ITEM_LEVEL = re.compile(r"^(?:Item Level|Gegenstandsstufe):\s*(\d+)", re.I | re.M)
CLOSED = re.compile(r"^(?:Twice )?(?:Corrupted|Mirrored|Sanctified)\s*$"
                    r"|^(?:Verderbt|Doppelt verderbt|Gespiegelt|Geheiligt)\s*$", re.I | re.M)
NO_GEAR = ("Darin steht keine Ausrüstung. Nimm den Path-of-Building-Code deines Charakters.",
           "There is no gear in it. Use the Path of Building code of your character.")
LEVEL_WORDS = {"": ("alle Fertigkeiten", "all skills", "alle Skills"), "spell": ("Zauber", "spells", "Spells"),
               "attack": ("Angriffe", "attacks", "Attacks"), "melee": ("Nahkampf", "melee", "Melee"),
               "projectile": ("Projektile", "projectiles", "Projectiles"), "minion": ("Kreaturen", "minions", "Minions"),
               "trap": ("Fallen", "traps", "Traps"), "mark": ("Male", "marks", "Marks"),
               "wind": ("Wind", "wind", "Wind"), "warcry": ("Kriegsschreie", "warcries", "Warcries"),
               "fire spell": ("Feuerzauber", "fire spells", "Fire Spells"),
               "cold spell": ("Kältezauber", "cold spells", "Cold Spells"),
               "lightning spell": ("Blitzzauber", "lightning spells", "Lightning Spells"),
               "chaos spell": ("Chaoszauber", "chaos spells", "Chaos Spells"),
               "physical spell": ("physische Zauber", "physical spells", "Physical Spells")}
ELEMENT_WORDS = {"fire": ("Feuer", "fire", "Fire"), "cold": ("Kälte", "cold", "Cold"),
                 "lightning": ("Blitz", "lightning", "Lightning"), "chaos": ("Chaos", "chaos", "Chaos")}
# A modifier in a few words as they follow "mit" or "mit mehr" (German, English, hybrid); "=" at the start: never after
# "mehr". The first pattern that matches decides.
WISH_NAMES = tuple((re.compile(pattern, re.I), names) for pattern, names in (
    (r"magnitudes", ("", "", "")),  # about the item's own modifiers
    (r"penetrate", ("Durchdringung", "penetration", "Penetration")),
    (r"all maximum elemental resist", ("maximalen Elementarwiderständen", "maximum elemental resistances",
                                       "maximalen Elemental Resistances")),
    (r"elemental resistances", ("Elementarwiderständen", "elemental resistances", "Elemental Resistances")),
    (r"attack speed", ("Angriffsgeschwindigkeit", "attack speed", "Attack Speed")),
    (r"cast speed", ("Zaubergeschwindigkeit", "cast speed", "Cast Speed")),
    (r"movement speed penalty", ("=weniger Tempoverlust beim Angreifen", "=less slowing while using skills",
                                 "=weniger Movement Speed Penalty")),
    (r"movement speed", ("Bewegungsgeschwindigkeit", "movement speed", "Movement Speed")),
    (r"reduced critical damage", ("=Schutz vor kritischen Treffern", "=protection from critical hits",
                                  "=Schutz vor Critical Hits")),
    (r"critical (?:spell )?damage", ("Bonus für kritische Treffer", "critical damage bonus", "Critical Damage Bonus")),
    (r"critical hit", ("kritischer Trefferchance", "critical hit chance", "Critical Hit Chance")),
    (r"physical damage reduction", ("physischer Schadensminderung", "physical damage reduction",
                                    "Physical Damage Reduction")),
    (r"armour also applies", ("Rüstung gegen Elementarschaden", "armour against elemental damage",
                              "Armour gegen Elemental Damage")),
    (r"break .*armour|armour break|broken armour", ("Rüstungsbruch", "armour break", "Armour Break")),
    (r"deflection", ("Abwendungswert", "deflection rating", "Deflection Rating")),
    (r"recharge rate", ("Aufladung des Energieschilds", "energy shield recharge", "Energy Shield Recharge")),
    (r"maximum life|life regeneration|regenerate .*life", ("Leben", "life", "Life")),
    (r"mana recovery", ("Mana aus Fläschchen", "mana from flasks", "Flask Mana Recovery")),
    (r"maximum mana|mana regeneration", ("Mana", "mana", "Mana")),
    (r"spirit\b", ("Willen", "spirit", "Spirit")),
    (r"armour, evasion and energy", ("Verteidigungswerten", "defences", "Defences")),
    (r"armour and evasion", ("Rüstung und Ausweichwert", "armour and evasion", "Armour und Evasion")),
    (r"armour and energy", ("Rüstung und Energieschild", "armour and energy shield", "Armour und Energy Shield")),
    (r"evasion and energy", ("Ausweichwert und Energieschild", "evasion and energy shield",
                             "Evasion und Energy Shield")),
    (r"energy shield", ("Energieschild", "energy shield", "Energy Shield")),
    (r"\barmour\b", ("Rüstung", "armour", "Armour")),
    (r"evasion", ("Ausweichwert", "evasion", "Evasion")),
    (r"block chance", ("Blockchance", "block chance", "Block Chance")),
    (r"accuracy", ("Treffgenauigkeit", "accuracy", "Accuracy")),
    (r"all attributes", ("Attributen", "attributes", "Attributes")),
    (r"strength", ("Stärke", "strength", "Strength")),
    (r"dexterity", ("Geschick", "dexterity", "Dexterity")),
    (r"intelligence", ("Intelligenz", "intelligence", "Intelligence")),
    (r"rarity of items", ("Seltenheit", "item rarity", "Rarity")),
    (r"additional projectile|additional arrow", ("=zusätzlichen Projektilen", "=additional projectiles",
                                                 "=zusätzlichen Projectiles")),
    (r"additional bolt", ("=zusätzlichen Bolzen", "=additional bolts", "=zusätzlichen Bolts")),
    (r"projectile speed", ("Projektilgeschwindigkeit", "projectile speed", "Projectile Speed")),
    (r"spell damage", ("Zauberschaden", "spell damage", "Spell Damage")),
    (r"elemental damage", ("Elementarschaden", "elemental damage", "Elemental Damage")),
    (r"physical damage", ("physischem Schaden", "physical damage", "Physical Damage")),
    (r"damage with bow", ("Bogenschaden", "bow damage", "Bow Damage")),
    (r"reduced charm charges", ("=sparsameren Phiolen", "=thriftier charms", "=sparsameren Charms")),
    (r"reduced flask charges", ("=sparsameren Fläschchen", "=thriftier flasks", "=sparsameren Flasks")),
    (r"charm effect duration", ("=länger wirkenden Phiolen", "=longer lasting charms", "=länger wirkenden Charms")),
    (r"charm charges", ("Phiolenfüllungen", "charm charges", "Charm Charges")),
    (r"flask", ("Fläschchenfüllungen", "flask charges", "Flask Charges")),
    (r"increased damage", ("Schaden", "damage", "Damage")),
))


class NoCharacter(ContentError):
    """A readable build without the gear of a character; `texts` is (German, English) for the player."""

    texts = NO_GEAR


# The stock and its history -------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Entry:
    """One import: the plan, when it came first and when the same state was imported last."""
    plan: Mapping
    at: datetime
    seen: datetime


@dataclass(frozen=True)
class Import:
    plan: Mapping
    kind: str  # "first", "progress", "same" (nothing new since the last import) or "other" (another character)


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _time(text):
    try:
        found = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


def _mapping(value):
    return value if isinstance(value, Mapping) else {}


def _content(plan):
    """What makes two imports the same state. The values may differ in a digit, the code's own number says nothing."""
    keys = ("className", "ascendancy", "gear", "gems", "tree", "treeJewels", "treeOptions")
    return json.dumps([plan.get("sourceLevel"), *(plan.get(key) or None for key in keys)], sort_keys=True,
                      ensure_ascii=False)


def _worn(plan):
    """The rare and unique items of a plan, each by its name and its lines."""
    rows = [*_mapping(plan.get("gear")).values(), *_mapping(plan.get("treeJewels")).values()]
    found = set()
    for row in rows:
        if isinstance(row, Mapping) and row.get("rarity") in ("rare", "unique", "relic") and row.get("sourceText"):
            lines = [FLAG.sub("", line).strip() for line in str(row["sourceText"]).splitlines()]
            lines = [line for line in lines if line[:1] in "+-0123456789"]
            found.add((row.get("sourceName"), row.get("base"), *lines))
    return found


def _passives(plan):
    tree = _mapping(plan.get("tree"))
    return {str(node) for path in ("main", "I", "II", "asc") for node in tree.get(path) or ()}


def same_character(old, new):
    """Whether `new` is a later state of the character `old`. No code names its character, so this goes by what cannot
    change (class, ascendancy, a level that never drops) and by gear or passives that are still there. In doubt it is
    another one: a progress that is none would be worse than none."""
    if not old or not new or old.get("className") != new.get("className"):
        return False
    if old.get("ascendancy") and old["ascendancy"] != new.get("ascendancy"):
        return False
    before, now = old.get("sourceLevel"), new.get("sourceLevel")
    if type(before) is int and type(now) is int and now < before:
        return False
    if len(_worn(old) & _worn(new)) >= min(SHARED_ITEMS, max(1, len(_worn(old)))) and _worn(old):
        return True
    known = _passives(old)
    return len(known) >= TREE_ENOUGH and len(known & _passives(new)) >= SHARED_TREE * len(known)


class History:
    """The last imports of each character, oldest first. A broken file is moved aside and starts anew, a locked one is
    left alone: it is only a help, the character itself never waits for it."""

    def __init__(self, folder):
        from poe2_item_filter_rules import load_saved

        self.path = Path(folder) / HISTORY_FILE
        data, self.trouble, _kept = load_saved(self.path, aside=True, what="Mein Charakter")
        rows = (data or {}).get("imports")
        self.entries = []
        for row in rows if isinstance(rows, list) else ():
            row = _mapping(row)
            at = _time(row.get("at"))
            if at and isinstance(row.get("plan"), dict) and isinstance(row["plan"].get("gear"), dict):
                self.entries.append(Entry(row["plan"], at, _time(row.get("seen")) or at))

    def entry(self, plan):
        """The import of this very state, None for one that is not in here."""
        return next((entry for entry in reversed(self.entries) if entry.plan.get("id") == plan.get("id")), None)

    def before(self, plan):
        """The import a character is compared with: its last one with another state."""
        found = self.entry(plan)
        rows = self.entries[:self.entries.index(found)] if found else self.entries
        return next((entry for entry in reversed(rows) if same_character(entry.plan, plan)), None)

    def add(self, plan, at=None):
        """Notes an import; returns its kind (Import.kind)."""
        at, last = at or _now(), self.entries[-1] if self.entries else None
        known = next((entry for entry in self.entries if _content(entry.plan) == _content(plan)), None)
        if known:
            self.entries.remove(known)
        self.entries.append(Entry(plan, known.at if known else at, max(at, known.seen) if known else at))
        kind = ("first" if last is None else "same" if known is last
                else "progress" if same_character(last.plan, plan) else "other")
        self._trim()
        return kind

    def _trim(self):
        """The last imports of the last characters. An older state of the same character counts as that character."""
        kept, groups = [], []
        for entry in reversed(self.entries):
            group = next((group for group in groups if same_character(entry.plan, group[-1].plan)), None)
            if group is None:
                if len(groups) == CHARACTERS:
                    continue
                groups.append(group := [])
            if len(group) < KEEP:
                group.append(entry)
                kept.append(entry)
        self.entries = kept[::-1]

    def save(self):
        if self.trouble == "locked":
            return
        rows = [{"at": entry.at.isoformat(), "seen": entry.seen.isoformat(), "plan": entry.plan}
                for entry in self.entries]
        temporary = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_bytes(json.dumps({"version": 1, "imports": rows}, ensure_ascii=False).encode("utf-8"))
            replace_file(temporary, self.path)
        except OSError:
            logging.exception("Der Verlauf von Mein Charakter konnte nicht gespeichert werden.")
        finally:
            temporary.unlink(missing_ok=True)


def note_import(folder, plan, old=None, old_at=None):
    """Called for every plan that becomes the player's character (BlueprintProgress.save_character). `old` is the one
    before it, for the first time after an update that brought the history. An item changed by hand keeps the plan's id
    and is no import. Never raises: the character is worth more than its history."""
    try:
        history = History(folder)
        if old and not history.entries:
            history.add(old, old_at)
        known = history.entry(plan)
        kind = "same" if known and _content(known.plan) != _content(plan) else history.add(plan)
        history.save()
        return kind
    except (OSError, TypeError, ValueError, KeyError):
        logging.exception("Der Verlauf von Mein Charakter ist nicht nutzbar.")
        return "first"


def forget_history(folder):
    folder = Path(folder)
    for path in (folder / HISTORY_FILE, *folder.glob(f"{Path(HISTORY_FILE).stem}.defekt-*")):
        path.unlink(missing_ok=True)


class CharacterStore:
    """The one stock of the player's character, for the Hideout page. `progress` is the Blueprint planner's own."""

    def __init__(self, progress):
        self.progress = progress

    @property
    def folder(self):
        return self.progress.character_path.parent

    @property
    def trouble(self):
        """Why there is no character though there is a file: "locked", "broken" or ""."""
        return self.progress.character_trouble

    def plan(self):
        return self.progress.character()

    def import_code(self, text):
        """Takes the text the player copied. ContentError when it is no code (import_problem tells what to do),
        NoCharacter when it holds no gear, OSError when it cannot be saved. The old character stays then."""
        from poe2_build_import_interface import import_text

        return self.take(import_text(text)[0])

    def take(self, plan):
        """An imported plan, also one from a file (import_plans), becomes the player's character."""
        if not any(isinstance(row, Mapping) and row.get("base") for row in _mapping(plan.get("gear")).values()):
            raise NoCharacter(NO_GEAR[0])
        kind = self.progress.save_character(plan)
        return Import(plan, kind)

    def sheet(self, language, *, guide=None):
        plan = self.plan()
        if plan is None:
            return None
        history = History(self.folder)
        entry = history.entry(plan)
        at = entry.seen if entry else self._written()
        return Sheet(plan, language, at=at, before=history.before(plan), guide=guide)

    def _written(self):
        try:
            return datetime.fromtimestamp(self.progress.character_path.stat().st_mtime, timezone.utc)
        except OSError:
            return None

    def forget(self):
        self.progress.forget_character()


# What the character is made of ---------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Value:
    key: str
    label: str
    value: float
    text: str
    complete: bool  # False: a source of it is not understood, show it as unfinished
    source: str  # "pob": Path of Building's own result, "runbook": the Rechenkern's


@dataclass(frozen=True)
class Resist(Value):
    cap: int = 75
    missing: int = 0  # up to the cap
    over: int = 0  # above it
    immune: bool = False  # Chaos Inoculation: chaos damage does nothing


@dataclass(frozen=True)
class Change:
    kind: str  # "resist", "value", "level", "item", "skill" or "gone" (a skill that is not used any more)
    key: str
    label: str
    before: str = ""
    after: str = ""
    better: bool | None = None  # None: neither, such as another item
    complete: bool = True
    icon: str = ""  # of the item or gem
    was: float = 0  # the numbers behind before and after, for a bar
    now: float = 0

    @property
    def text(self):
        return f"{self.before} → {self.after}" if self.before and self.after else self.after or self.before


@dataclass(frozen=True)
class ModRow:
    """A modifier of an item with its tier; 1 is the best. `share` fills the bar: 1 at the best tier there is, less for a
    filler."""
    text: str
    english: str
    side: str = ""
    family: str = ""  # its id in the workbench
    tier: int | None = None
    tiers: int = 0
    reach: int = 1  # the best tier an item for the character's level can have
    weight: int = 1  # 0 to 3: how much this character wants it
    kind: str = "explicit"
    suits: bool | None = True  # whether it serves the skills in use, None when that is not certain
    filler: bool = False  # such as mana for a build that does not live on it (FILLER)
    fractured: bool = False  # it cannot be crafted away

    @property
    def share(self):
        return self._less((self.tiers - self.tier + 1) / self.tiers) if self.tier and self.tiers else 0

    def _less(self, part):
        return max(min(part, .05), part - FILLER_LOSS) if self.filler else part

    @property
    def quality(self):
        """0 to 1 against what the character could wear."""
        if not self.tier:
            return UNKNOWN_QUALITY
        steps = self.tiers - self.reach + 1
        return self._less(min(1, (self.tiers - self.tier + 1) / steps,
                              TIER_QUALITY.get(max(1, self.tier - self.reach + 1), .25)))

    @property
    def helps(self):
        return self.weight >= HELPS

    @property
    def weak(self):
        """Whether it may go for something better without a word. One that cannot be ranked, or that perhaps serves the
        build, holds its place."""
        return bool(self.tier) and (self.suits is False or bool(self.suits) and not self.helps)


@dataclass(frozen=True)
class Rating:
    slot: str
    label: str
    state: str  # "good", "ok", "weak", "unique", "empty" or "open" (cannot be judged)
    item: object | None = None  # the poe2_blueprint_data.Item, None for an empty slot
    score: float = 0
    mods: tuple = ()  # ModRow: the rolled modifiers
    others: tuple = ()  # the Mods of its base, runes and enchantments
    reasons: tuple = ()  # plain sentences, the most telling first
    free: tuple | None = None  # (prefixes, suffixes) without a modifier, None when that is not certain
    closed: bool = False  # corrupted, mirrored or sanctified: nothing can be crafted
    room: int = RARE_ROOM  # how many modifiers an item of its rarity holds

    @property
    def count(self):
        """How many modifiers it has: its room less what is free, else its lines."""
        return max(0, self.room - sum(self.free)) if self.free else min(self.room, len(self.mods))

    @property
    def reason(self):
        return self.reasons[0] if self.reasons else ""


@dataclass(frozen=True)
class Cheap:
    """A small thing that costs next to nothing, one line for all places it is open at."""
    kind: str  # "points", "socket", "anoint", "quality", "slot", "flask" or "addsocket"
    title: str
    detail: str  # everything about it, such as all its places
    places: tuple = ()  # the slots
    count: int = 1
    currency: str = ""  # English name of the currency it takes, for its picture
    short: str = ""  # at most two places by name, else how many items


@dataclass(frozen=True)
class Wish:
    text: str  # "Kältewiderstand ab 27 %"
    english: str  # the line with its lowest value
    family: str = ""
    new: bool = True  # the own item does not have it
    higher: bool = False  # it has it, but lower
    loose: bool = False  # one of these may be missing (Upgrade.loose)


@dataclass(frozen=True)
class Upgrade:
    slot: str
    label: str
    state: str  # the Rating's
    own: object | None
    title: str  # what to look for: "Fokus mit Kälte- und Blitzwiderstand"
    detail: str = ""  # what it brings or what is wrong with the own one: "61 % Kälte fehlen, hier passen bis 40 % rein"
    reasons: tuple = ()
    wishes: tuple = ()
    gear: Mapping | None = None  # what to look for, as a plan's gear record
    craft: tuple | None = None  # (base, level, family ids) for CraftingWindow.take_goal
    level: int | None = None  # the character's: nothing above it can be worn
    goal: object | None = None  # the guide's item, None without a guide
    exact: bool = False  # the search is for this very base, such as a flask
    net: Mapping = field(default_factory=dict)  # {resistance: what it gives more (or less) than the own item}
    lost: Mapping = field(default_factory=dict)  # {resistance: how much the character may miss of it afterwards}
    swap: str = ""  # the weak modifier in the title whose place the new one takes, "" where one is free or unclear

    @property
    def loose(self):
        """The own modifiers of which the new item may miss one: all of them together no other item has."""
        return tuple(wish for wish in self.wishes if wish.loose)


@dataclass(frozen=True)
class Taste:
    """What this character is made of; it decides which modifiers count."""
    pool: str  # "life", "es" or "hybrid"
    inoculated: bool = False
    attacks: bool | None = None  # None: the skills do not tell
    minions: bool | None = False
    defences: frozenset = frozenset()  # of the armour it wears: "armour", "evasion", "energyShield"
    tags: frozenset | None = None  # "fire", "projectile", "melee", … of the skills in use, None when they are unknown
    mana: bool = False  # whether the build lives on its mana

    def suits(self, category, english):
        """Whether a modifier serves the skills in use: True, False, or None when nobody can say. What damage a skill
        deals can change by its supports and passives, so another element is a "perhaps"; levels go by its tags alone."""
        if match := SKILL_LEVELS.search(english):
            found = [self._level_word(word) for word in match[1].casefold().split() if word != "gem"]
            return False if False in found else None if None in found else True
        if ALLIED.search(english):
            if re.search(r"\bcompanions?\b", english, re.I):
                return None if self.tags is None else self.minions if "companion" in self.tags else False
            return self.minions
        damage = DAMAGE.search(english)
        if damage and not re.search(r"reduction|taken|applies|resist", english, re.I):
            if re.search(r"\battacks?\b", english, re.I) or CLASSES.get(category) == "weapon":
                return self.attacks
            if re.search(r"as extra", english, re.I):
                return True
            words = set(ELEMENTS) if damage[1].casefold() == "elemental" else {damage[1].casefold()}
            return True if self.tags is not None and words & self.tags else None
        if re.search(r"\bspells?\b|cast speed", english, re.I):
            return None if self.attacks is None else not self.attacks
        if re.search(r"\bprojectiles?\b|\barrows?\b|\bbolts?\b", english, re.I):
            return None if self.tags is None else "projectile" in self.tags
        if re.search(r"\battacks?\b|accuracy", english, re.I):
            return self.attacks
        return True

    def _level_word(self, word):
        if word == "spell":
            return None if self.attacks is None else not self.attacks
        if word == "attack":
            return self.attacks
        if word == "minion":
            return self.minions
        return None if self.tags is None else word in self.tags

    def weight(self, category, english):
        """0 to 3, from what buyers of the item class look for."""
        kind, worth = theme(english), interest(category, english)
        if not worth:
            return 0
        if ALLIED.search(english):  # a build with minions wants what makes them stronger on every item
            suits = self.suits(category, english)
            if suits is not None:
                return max(worth, HELPS) if suits else 0 if kind == "minion" or not re.search("allies", english, re.I) \
                    else min(worth, 1)
        if self.filler(english):
            return min(worth, 1)
        if kind == "resistance":
            return 0 if self.inoculated and re.search(r"chaos resistance", english, re.I) else worth
        if kind == "life":
            return 0 if self.inoculated else 1 if self.pool == "es" else worth
        if kind == "energy_shield":
            return 1 if self.pool == "life" and "energyShield" not in self.defences else \
                min(worth, 2) if self.pool == "life" else worth
        if kind == "defence":
            return min(worth, 2) if self.pool == "es" else worth
        if self.suits(category, english) is False:
            return 0 if kind == "minion" or SKILL_LEVELS.search(english) else min(worth, 1)
        return worth

    def filler(self, english):
        """Whether a line only fills a place, such as mana for a build that does not live on it."""
        return bool(FILLER.search(english)) and not NO_FILLER.search(english) \
            and not (self.mana and "light radius" not in english.casefold())


class Sheet:
    """Everything the page shows of one character; worked out on first use."""

    def __init__(self, plan, language, *, at=None, before=None, guide=None):
        self.plan, self.language, self.imported, self.before, self.guide = plan, language, at, before, guide
        self.character = Character(plan, language)
        self.weapon_set = 2 if _mapping(plan.get("blueprintPlan")).get("weaponSet") == 2 else 1

    def _say(self, de, en, hybrid=None):
        return say(self.language, de, en, hybrid)

    def label(self, slot):
        """A place by name; a hand carries its number only where the weapon sets differ in it."""
        name = _slot_label(slot, self.language)
        if slot not in CROSSED:
            return name
        same = in_both_sets(self.items, slot) if slot in self.items else \
            not self.two_sets and CROSSED[slot] not in self.items
        return name.rsplit(" ", 1)[0] if same else name

    @cached_property
    def two_sets(self):
        """Whether two weapon sets are worn. What is locked for both stands in the code only once, in either set."""
        return any(slot in self.items and not in_both_sets(self.items, slot) for slot in ("main2", "off2"))

    def hand(self, slot):
        """The place that holds the item of a hand, which may be the one of the other weapon set."""
        other = CROSSED.get(slot)
        if other is None or slot in self.items:
            return slot
        return other if in_both_sets(self.items, other) or other in self._empty else slot

    def _percent(self, value):
        return f"{number_text(round(value), self.language)}{'%' if self.language == 'en' else ' %'}"

    @property
    def title(self):
        return self.character.ascendancy or self.character.class_name

    @property
    def art(self):
        """The name of its picture (poe2_blueprint_art.picture)."""
        return self.character.art

    @property
    def level(self):
        return self.character.level

    @cached_property
    def skills(self):
        """Its skills, the main one first; the ones of gear and passives come after the gems."""
        sources = {row.get("id"): row.get("pobSource") or "" for row in self.plan.get("gems") or ()
                   if isinstance(row, Mapping)}
        return tuple(sorted((skill for skill in self.character.skills
                             if skill.enabled and sources.get(skill.id) not in NO_SKILLS),
                            key=lambda skill: (bool(sources.get(skill.id)), not skill.main, -len(skill.supports))))

    @property
    def gems_missing(self):
        """The code brought no gems (older poe.ninja codes): poe2_build_interchange.planner_gems can add them."""
        return not self.plan.get("gems")

    @cached_property
    def items(self):
        """Everything worn. The very same item in both weapon sets is one item."""
        found = all_items(self.character)
        for slot in ("main2", "off2"):
            if slot in found and CROSSED[slot] in found and same_item(found[slot], found[CROSSED[slot]]):
                del found[slot]
        return found

    # Values ----------------------------------------------------------------------------------------------------------

    @cached_property
    def _pob(self):
        return _mapping(_mapping(self.plan.get("pobStats")).get("values"))

    @cached_property
    def _reading(self):
        """The Rechenkern's result for the weapon set in use, with what the other one shares with it."""
        gear, shared = _mapping(self.plan.get("gear")), {}
        for slot in (f"main{self.weapon_set}", f"off{self.weapon_set}"):
            if slot not in gear and in_both_sets(self.items, CROSSED[slot]):
                shared[slot] = gear[CROSSED[slot]]
        character = Character({**self.plan, "gear": {**gear, **shared}}, self.language) if shared else self.character
        return character.reading(self.weapon_set)

    @cached_property
    def inoculated(self):
        return CHAOS_INOCULATION in _passives(self.plan)

    @cached_property
    def _open_lines(self):
        """(line, stats or None) of everything the Rechenkern could not use; an anointed passive counts as its lines."""
        found = []
        for row in self._reading["open"]:
            line = str(row.get("reason") or "")
            lines = _anointed(line) if line.startswith("Allocates ") else (line,)
            found.extend((each.casefold(), row.get("stats")) for each in lines)
        return found

    def _known(self, key):
        """Whether nothing that may change the value is left open."""
        if self.plan.get("unresolvedGamePassives") or key not in self._reading["values"]:
            return False
        if key in ELEMENTS and not self._penalty_known:
            return False
        if any(CATALYST.search(str(item.gear.get("sourceText") or "")) for item in self.items.values()):
            return False  # its quality is not in the lines of the code
        words = TOUCHES[key]
        return not any(line in ("class", "level", "penalty", "treecatalogue", "patch") or re.search(words, line)
                       for line, _stats in self._open_lines)

    @cached_property
    def _penalty_known(self):
        """In the maps the whole penalty counts. Before them only the code can say how far the campaign is."""
        return (self.level or 0) >= MAPS_LEVEL or _mapping(self.plan.get("pobStats")).get("penalty") is not None

    def value(self, key, source=None):
        """A Value, None for one nobody knows."""
        source = source or ("pob" if self._pob else "runbook")
        if source == "pob":
            amount, complete = self._pob.get(POB_KEYS[key]), True
        else:
            amount, complete = self._reading["values"].get(key), self._known(key)
        if not isinstance(amount, (int, float)) or isinstance(amount, bool):
            return None
        label = self._say(*STAT_LABELS[key], STAT_LABELS[key][1])
        return Value(key, label, amount, number_text(int(amount), self.language), complete, source)

    @cached_property
    def values(self):
        """What the character has of life, energy shield and the like; what it has none of stays out."""
        rows = (self.value(key) for key in STATS)
        return tuple(row for row in rows if row and row.value > (10 if row.key == "evasion" else 0)
                     and not (row.key == "life" and self.inoculated))

    def resist(self, key, source=None):
        row = self.value(key, source)
        if row is None:
            return None
        cap = int(_mapping(self._reading["resists"].get(key)).get("cap") or 75)
        raw = row.value + self._pob.get(POB_KEYS[key] + "OverCap", 0) if row.source == "pob" else \
            max(row.value, _mapping(self._reading["resists"].get(key)).get("raw") or row.value)
        complete = row.complete and (key not in ELEMENTS or self._penalty_known)
        if row.source == "pob" and raw > row.value or row.value > cap:
            cap = int(row.value)  # Path of Building cuts at the cap: it knows it exactly
        elif row.value < cap and any("maximum" in line and re.search(TOUCHES[key], line)
                                     for line, _stats in self._open_lines):
            complete = False  # the cap itself may be another one
        shown = int(min(raw, cap))
        immune = key == "chaos" and self.inoculated
        return Resist(key, row.label, shown, self._percent(shown), complete or immune, row.source, cap,
                      0 if immune else max(0, cap - shown), 0 if immune else max(0, int(raw) - cap), immune)

    @cached_property
    def resists(self):
        return tuple(row for key in RESISTANCES if (row := self.resist(key)))

    @cached_property
    def taste(self):
        life, shield = (row.value if (row := self.value(key)) else 0 for key in ("life", "energyShield"))
        pool = "es" if self.inoculated or shield > 1.5 * life else "hybrid" if shield >= .35 * life else "life"
        records = [_mapping(catalogue()["skills"].get(skill.id)) for skill in self.skills]
        lead = records[0] if records else {}
        weapon = lead.get("weapon") or ""
        # What a skill triggers stands beside its supports. A skill the catalogue does not know leaves all of it open.
        records += [row for skill in self.skills for gem in skill.supports
                    if (row := _mapping(catalogue()["skills"].get(gem.id)))]
        tags = None if not records or not all(row.get("tags") for row in records) else frozenset(
            tag.strip().casefold() for row in records for tag in row["tags"].split(","))
        attacks = None
        if weapon and "Shield" not in weapon or "Unarmed" in weapon:
            attacks = True
        elif lead and (re.search(r"\bSpell\b", lead.get("tags") or "")
                       or {"Elemental", "Occult"} & set(lead.get("groups") or ())):
            attacks = False
        worn = Counter()
        for slot in ("helm", "body", "gloves", "boots"):
            if slot in self.items:
                worn.update(_defences(base_name(self.items[slot])))
        return Taste(pool, self.inoculated, attacks, self._minions(tags, lead),
                     frozenset(key for key, count in worn.items() if count >= 2), tags, self._lives_on_mana)

    def _minions(self, tags, lead):
        """Whether minions carry the build. Its passives tell: a wolf beside the own hits is no such build, and not every
        skill that summons has the tag."""
        if sum(bool(ALLIED.search(line)) for line in self._passive_lines) >= ALLIED_PASSIVES:
            return True
        leads = {tag.strip().casefold() for tag in (lead.get("tags") or "").split(",")}
        if tags is None or leads & SUMMONS or tags & SUMMONS and len(_passives(self.plan)) < SMALL_TREE:
            return None
        return False

    @cached_property
    def _passive_lines(self):
        from poe2_blueprint_calc import calc_data

        nodes = calc_data()["releaseTree"]["nodes"]
        return [line for node in _passives(self.plan) for line in _mapping(nodes.get(node)).get("stats") or ()]

    @cached_property
    def _lines_worn(self):
        """Every line of its passives and its items; an anointed passive counts as its own lines."""
        lines = list(self._passive_lines)
        for item in self.items.values():
            for mod in item.mods:
                lines += _anointed(mod.english) if mod.english.startswith("Allocates ") else mod.english.split("\n")
        return tuple(lines)

    @cached_property
    def _lives_on_mana(self):
        shield = sum(int(match[1] or 100) for line in self._lines_worn if (match := MANA_FIRST.search(line)))
        if shield >= MANA_SHIELD or any(MANA_LINES.search(line) for line in self._lines_worn):
            return True
        known = catalogue()
        gems = [_mapping(known[kind].get(gem.id)) for skill in self.skills for gem in (skill, *skill.supports)
                for kind in ("skills", "supports")]
        return any(MANA_GEMS.search(_mapping(row.get("description")).get("en") or "") for row in gems)

    # What changed ----------------------------------------------------------------------------------------------------

    @cached_property
    def older(self):
        return Sheet(self.before.plan, self.language) if self.before else None

    @cached_property
    def changes(self):
        """What became better or worse since the import before, the most telling first; () for the first import."""
        old = self.older
        if old is None:
            return ()
        # Path of Building's values only against its own: the Rechenkern may leave out what the other knows.
        source = "pob" if self._pob and old._pob else "runbook"
        found = []
        for key in RESISTANCES:
            now, was = self.resist(key, source), old.resist(key, source)
            if now and was and not now.immune and not was.immune and now.value != was.value:
                found.append(Change("resist", key, now.label, was.text, now.text, now.value > was.value,
                                    now.complete and was.complete, was=was.value, now=now.value))
        for key in STATS:
            now, was = self.value(key, source), old.value(key, source)
            if not now or not was or key == "life" and (self.inoculated or old.inoculated):
                continue
            if abs(now.value - was.value) > max(1, UNCHANGED * max(now.value, was.value)):
                found.append(Change("value", key, now.label, was.text, now.text, now.value > was.value,
                                    now.complete and was.complete, was=was.value, now=now.value))
        found.sort(key=self._telling, reverse=True)
        if self.level and old.level and self.level > old.level:
            found.append(Change("level", "level", "Level", str(old.level), str(self.level), True))
        return (*found, *self._new_items(old), *self._new_skills(old))

    def _telling(self, change):
        """How much a changed value says: resistances below their cap and the own pool first."""
        if change.kind == "resist":
            return 3 if change.key in ELEMENTS else 1.5 if not self.inoculated else 0
        wanted = {"es": ("energyShield",), "life": ("life",), "hybrid": ("life", "energyShield")}[self.taste.pool]
        return 4 if change.key in wanted else 2 if change.key in self.taste.defences else 1

    def _new_items(self, old):
        def key(item):
            return item.name, item.base, tuple(sorted(mod.english for mod in item.mods if mod.kind != "rune"))

        known = {key(item) for item in old.items.values()}
        for slot, item in self.items.items():
            if key(item) not in known:
                was = old.items.get(old.hand(slot)) if not group_of(slot) else None
                yield Change("item", slot, self.label(slot), was.name if was else "", item.name, None, True, item.icon)

    def _new_skills(self, old):
        if self.gems_missing or old.gems_missing:
            return
        before, now = ({skill.id: skill for skill in sheet.skills} for sheet in (old, self))
        for ident, skill in now.items():
            if ident not in before:
                yield Change("skill", ident, self._say("Neue Fertigkeit", "New skill", "Neuer Skill"), "", skill.name,
                             None, True, skill.gem.icon)
        for ident, skill in before.items():
            if ident not in now:
                yield Change("gone", ident, self._say("Nicht mehr genutzt", "No longer used"), "", skill.name, None,
                             True, skill.gem.icon)

    # The places ------------------------------------------------------------------------------------------------------

    @cached_property
    def _bench(self):
        import poe2_crafting_engine as engine

        return engine.bench()

    @cached_property
    def places(self):
        """{slot: Rating}: everything worn, then the gear places that are empty."""
        found = {slot: self._rate(slot, item) for slot, item in self.items.items()}
        for slot in self._empty:
            reason = self._say("Hier trägst du nichts.", "You wear nothing here.")
            if base := self._best_flask(self._flask_kind(slot)) if group_of(slot) == "flask" else "":
                name = self._base_shown(slot, base)
                reason = self._say(f"Für dein Level gibt es {name}.", f"{name} is available at your level.")
            found[slot] = Rating(slot, self.label(slot), "empty", reasons=(reason,))
        return found

    @cached_property
    def _spared(self):
        """What the character's passives or items make useless or want empty: "hands", "charms", "Life Flask", …"""
        return frozenset(what for pattern, what in NOT_NEEDED
                         if any(pattern.search(line) for line in self._lines_worn))

    @staticmethod
    def _flask_kind(slot):
        return "Mana Flask" if slot == "flask2" else "Life Flask"

    @cached_property
    def _empty(self):
        """The places something could go to for certain."""
        wanted = ["helm", "amulet", "body", "main1", "gloves", "belt", "boots", "ring1", "ring2"]
        # A hand is empty for certain only when neither weapon set has something in it.
        weapon, number = next(((self.items[f"main{number}"], number) for number in (1, 2)
                               if f"main{number}" in self.items), (None, 1))
        offhand = "off1" in self.items or "off2" in self.items
        if weapon and not offhand and (not two_handed(weapon) or item_class(weapon) == "Bow"):
            wanted.insert(4, f"off{number}")
        if weapon or offhand or "hands" in self._spared:
            wanted.remove("main1")
        kinds = {item_class(item) for item in self.items.values()}
        # Not every code brings flasks and charms. Where one is there, the others are missing for certain.
        carried = bool(kinds & {"Life Flask", "Mana Flask", "Charm"})
        if carried:
            wanted += [slot for slot in ("flask1", "flask2") if (kind := self._flask_kind(slot)) not in kinds
                       and kind not in self._spared]
        belt = self.items.get("belt")
        if carried and belt and belt.rarity != "unique" and "charms" not in self._spared:
            room = next((int(match[1]) for mod in belt.mods if (match := re.match(r"Has (\d+) Charm Slot", mod.english))),
                        0)
            wanted += [f"charm{index}" for index in range(1, room + 1)
                       if index > sum(group_of(slot) == "charm" for slot in self.items)]
        # A flask may sit in either place.
        return [slot for slot in wanted if slot not in self.items]

    def _rate(self, slot, item):
        closed = bool(CLOSED.search(str(item.gear.get("sourceText") or "")))
        others = tuple(mod for mod in item.mods if mod.kind not in ("explicit", "desecrated"))
        room = ROOM.get(item.rarity, JEWEL_ROOM if group_of(slot) == "jewel" else RARE_ROOM)
        about = {"slot": slot, "label": self.label(slot), "item": item, "others": others, "closed": closed,
                 "room": room}
        if item.rarity in ("unique", "relic"):
            rows = tuple(ModRow(mod.text, mod.english) for mod in item.wanted)
            return Rating(state="unique", mods=rows, reasons=(self._say(
                "Einzigartiges Item: Es zählt, was es kann, nicht seine Stufen.",
                "Unique item: what it does counts, not its tiers.",
                "Unique: Es zählt, was es kann, nicht seine Tiers."),), **about)
        if group_of(slot) in ("flask", "charm"):
            return self._rate_flask(about)
        rows, free = self._rows(item)
        if closed:
            free = None
        if not rows:
            return Rating(state="weak", free=free, reasons=(self._say("Noch ohne Mods.", "No modifiers yet."),), **about)
        unknown = sum(row.tier is None for row in rows)
        if unknown * 2 > len(rows):
            return Rating(state="open", mods=rows, free=free, reasons=(self._unread(),), **about)
        # Every item is measured against what a rare one of its kind holds.
        whole = JEWEL_ROOM if group_of(slot) == "jewel" else RARE_ROOM
        score = min(1, sum(WORTH[row.weight] * row.quality for row in rows) / (whole * .9))
        reasons, helping = [], [row for row in rows if row.helps]
        strong = [row for row in helping if row.quality >= STRONG]
        good, sure = len(strong), all(row.suits for row in strong)
        if item.rarity == "magic":
            reasons.append(self._say(f"Magische Items tragen höchstens {room} Mods, seltene bis zu {whole}.",
                                     f"Magic items hold at most {room} modifiers, rare ones up to {whole}.",
                                     f"Magic Items tragen höchstens {room} Mods, Rares bis zu {whole}."))
        elif good:
            reasons.append(self._say(
                (f"{good} starke Mods" if good > 1 else "Nur ein starker Mod")
                + (", die zu dir passen" if sure and good > 1 else ", der zu dir passt" if sure else "")
                + f". Platz ist für {room}.",
                (f"{good} strong modifiers" if good > 1 else "Only one strong modifier")
                + ("" if not sure else " that suit you" if good > 1 else " that suits you")
                + f". There is room for {room}."))
        else:
            reasons.append(self._say("Kein starker Mod, der zu dir passt.", "No strong modifier that suits you."))
        old_base = self._old_base(item)
        if old_base:
            score *= OLD_BASE_COST
            reasons.append(self._say(f"Die Basis ist schon ab Level {old_base} zu haben, höhere geben mehr.",
                                     f"The base is available from level {old_base}, higher ones give more.",
                                     f"Die Base ist schon ab Level {old_base} zu haben, höhere geben mehr."))
        low = [row for row in helping if row.quality < .5 and self._to_raise(row)]
        if low:
            worst = min(low, key=lambda row: row.quality)
            reasons.append(self._say(f"„{worst.text}“ ist nur Stufe {worst.tier} von {worst.tiers}.",
                                     f"“{worst.text}” is only tier {worst.tier} of {worst.tiers}.",
                                     f"„{worst.text}“ ist nur Tier {worst.tier} von {worst.tiers}."))
        if free and sum(free):
            reasons.append(self._free_text(free))
        if CATALYST.search(str(item.gear.get("sourceText") or "")):
            reasons.append(self._say("Die Werte stehen hier ohne den Katalysator.",
                                     "The values are shown without the catalyst.",
                                     "Die Werte stehen hier ohne den Catalyst."))
        # Half an item of strong modifiers is never weak, and one with room for something better is not done yet.
        state = "good" if score >= GOOD and sum(row.filler for row in rows) < FILLERS else \
            "ok" if score >= OK or 2 * good >= whole else "weak"
        return Rating(state=state, score=score, mods=rows, free=free, reasons=tuple(reasons), **about)

    def _unread(self):
        return self._say("Die Mods lassen sich nicht einordnen.", "The modifiers cannot be ranked.")

    def _free_text(self, free):
        parts = [f"{count} {name}" for count, name in zip(free, (
            self._say("Präfix" if free[0] == 1 else "Präfixe", "prefix" if free[0] == 1 else "prefixes",
                      "Prefix" if free[0] == 1 else "Prefixe"),
            self._say("Suffix" if free[1] == 1 else "Suffixe", "suffix" if free[1] == 1 else "suffixes"))) if count]
        both = self._say(" und ", " and ").join(parts)
        return self._say(f"{both} noch frei.", f"{both} still open.")

    def _rate_flask(self, about):
        """A flask by its base, a charm by being there: which one is right depends on what the player meets."""
        item = about["item"]
        better = self._better_flask(item)
        rows = tuple(ModRow(mod.text, mod.english) for mod in item.wanted)
        if better is None:
            kind = item_class(item)
            return Rating(state="good" if group_of(about["slot"]) == "flask" and kind and kind not in self._spared
                          else "open", mods=rows, **about)
        name, steps = better
        return Rating(state="ok" if steps == 1 else "weak", mods=rows, reasons=(self._say(
            f"Für dein Level gibt es schon {name}.", f"{name} is available at your level."),), **about)

    def _better_flask(self, item):
        """(name, how many steps better) of the best flask of its kind for the character's level, None when worn."""
        kind = item_class(item)
        if kind not in ("Life Flask", "Mana Flask") or not self.level or item.rarity == "unique" \
                or kind in self._spared:
            return None
        names = self._flask_bases(kind)
        if base_name(item) not in names or names[-1] == base_name(item):
            return None
        return self._base_shown(item.slot, names[-1]), len(names) - 1 - names.index(base_name(item))

    def _flask_bases(self, kind):
        """The bases of a kind of flask the character can use, the best last."""
        from poe2_build_items import _gear_data

        rows = sorted((row.get("reqLevel") or 1, name) for name, row in _gear_data()["bases"].items()
                      if row.get("type") == kind and row.get("release", "released") == "released"
                      and (row.get("reqLevel") or 1) <= (self.level or 1) and _recovers(row))
        return [name for _level, name in rows]

    def _best_flask(self, kind):
        return next(reversed(self._flask_bases(kind)), "") if self.level else ""

    def _base_shown(self, slot, base):
        """A base by the name the reader knows."""
        from poe2_blueprint_data import read_item

        shown = read_item(slot, {"base": base}, self.language)
        return shown.name if shown else base

    def _base(self, item):
        """The item's base in the workbench, "" for one it does not know."""
        from poe2_crafting_import import _base_key

        name = base_name(item)
        return name if name in self._bench.bases else _base_key(self._bench, name, "rare") or ""

    def _old_base(self, item):
        """The base's level when it is far below what the character can wear, 0 otherwise. Jewellery has no such steps."""
        base = _mapping(self._bench.bases.get(self._base(item)))
        level = base.get("dropLevel") or base.get("reqLevel") or 1
        if group_of(item.slot) or item.slot in JEWELLERY or item_class(item) in ("Quiver", "Jewel") or not self.level:
            return 0
        return level if level < OLD_BASE * min(self.level, 80) else 0

    def _reach(self, family):
        """The best tier an item the character can wear may hold: a modifier asks for 80 percent of its level."""
        level = self.level or 100
        return min((tier["t"] for tier in family["tiers"] if math.floor(tier["ilvl"] * .8) <= level),
                   default=max(tier["t"] for tier in family["tiers"]))

    def _rows(self, item):
        """(the ModRows of an item, (free prefixes, free suffixes) or None)."""
        base, category = self._base(item), _category(item)
        lines = [(mod.text, mod.english, mod.kind) for mod in item.wanted]
        found, free = _by_ids(self._bench, base, item.gear, [line[1] for line in lines])
        coded = found is not None
        if not coded:
            found, free = _by_text(self._bench, base, item), None
        rows, left, shared = [], list(lines), Counter(_shape(line) for row in found for line in row[2]["lines"])
        shown, text = Counter(_shape(line[1]) for line in lines), str(item.gear.get("sourceText") or "")
        idents, fixed = _fractured(text)

        def firm(english):
            return any(_shape(line) == _shape(english) and (shown[_shape(english)] == 1 or _can_roll(line, english))
                       for line in fixed)
        for ident, family, tier, count, fraction in found:
            texts = []
            for line in tier["lines"]:
                # Two modifiers may give the same line: each takes one that is still there, best one its tier can roll.
                same = [entry for entry in (*left, *lines) if _shape(entry[1]) == _shape(line)]
                match = next((entry for entry in same if entry in left and _can_roll(line, entry[1])),
                             same[0] if same else None)
                if match and match in left:
                    left.remove(match)
                if match and shared[_shape(line)] > shown[_shape(line)] and fraction is not None:
                    # Path of Building may add equal lines of two modifiers up; each shows its own part here.
                    part = _rolled_line(line, fraction)
                    match = self._shown(part), part, match[2]
                if match:
                    texts.append(match)
            if not texts:
                continue
            english = "\n".join(entry[1] for entry in texts)
            weight = max(self.taste.weight(category, entry[1]) for entry in texts)
            suits = [self.taste.suits(category, entry[1]) for entry in texts]
            rows.append(ModRow("\n".join(entry[0] for entry in texts), english, family["side"], ident, tier["t"], count,
                               self._reach(family), weight, texts[0][2],
                               True if True in suits else None if None in suits else False,
                               all(self.taste.filler(entry[1]) for entry in texts),
                               tier["id"] in idents or not coded and any(firm(entry[1]) for entry in texts)))
        sides = _sides(text) if left else {}
        rows += [ModRow(text, english, sides.get(_shape(english), ""), weight=self.taste.weight(category, english),
                        kind=kind, suits=self.taste.suits(category, english), fractured=firm(english))
                 for text, english, kind in left]
        rows.sort(key=lambda row: (-row.weight, -row.quality))
        return tuple(rows), free if free is not None and not left else None

    def _shown(self, line):
        from poe2_build_items import _display_line

        return _display_line(line, "de") if self.language == "de" else line

    # Almost free -----------------------------------------------------------------------------------------------------

    @cached_property
    def cheap(self):
        """What is certain and costs next to nothing, one line per kind, the most useful first. Nothing goes into an
        item that is to be replaced; quality, an anointment and another socket only into one worth keeping, and not
        before the maps, where gear lasts a few levels."""
        found = [*self._points(), *self._sockets()]
        if (self.level or 0) >= MAPS_LEVEL:
            found += [*self._anoint(), *self._quality()]
        found += [*self._open_slots(), *self._flasks()]
        if (self.level or 0) >= MAPS_LEVEL:
            found += self._more_sockets()
        return tuple(found)

    @cached_property
    def _going(self):
        """The places an item is to be replaced at: with a guide every one it wants something else at, not only the first
        three. Before the maps only these three count, else no item of the way there would ever get a rune."""
        rows = self._from_guide() if self.guide and (self.level or 0) >= MAPS_LEVEL else self.next
        return {row.slot for row in rows}

    def _kept(self, slot):
        """Whether an item is worth a currency of its own."""
        return slot not in self._going and self.places[slot].state in ("good", "ok", "unique") \
            and self._better_flask(self.items[slot]) is None

    def _short(self, places):
        """What stands on a line for its places: two by name, else how many items."""
        if len(places) <= 2:
            return ", ".join(map(self.label, places))
        return self._say(f"{len(places)} Items", f"{len(places)} items")

    def flaws(self, slot):
        """What is left to do on the item of a place, in a few words each."""
        found = []
        if slot in self._qualities:
            found.append(self._say("Qualität ", "Quality ", "Quality ") + self._percent(self._qualities[slot][0]))
        if count := self._socket_places[0].get(slot):
            found.append(self._say("1 Fassung leer" if count == 1 else f"{count} Fassungen leer",
                                   "1 empty socket" if count == 1 else f"{count} empty sockets",
                                   "1 Socket leer" if count == 1 else f"{count} Sockets leer"))
        if count := self._socket_places[1].get(slot):
            found.append(self._say("Platz für 1 Fassung" if count == 1 else f"Platz für {count} Fassungen",
                                   "Room for 1 socket" if count == 1 else f"Room for {count} sockets",
                                   "Platz für 1 Socket" if count == 1 else f"Platz für {count} Sockets"))
        if slot == "amulet" and self._bare_amulet:
            found.append(self._say("Keine Salbung", "No anointment", "Kein Anoint"))
        return tuple(found)

    def _points(self):
        """Passive points of the levels alone; the ones of quests come on top, so there are at least this many."""
        if not self.level or not re.match(r"[1-9]", str(self.plan.get("sourceTreeVersion") or "")):
            return
        tree = _mapping(self.plan.get("tree"))
        # A node the Runbook does not know was paid for as well.
        spent = len(tree.get("main") or ()) + max(len(tree.get("I") or ()), len(tree.get("II") or ())) \
            + len(self.plan.get("unresolvedGamePassives") or ())
        free = self.level - 1 - spent
        if free > 0 and spent:
            yield Cheap("points", self._say("Freier Passivpunkt" if free == 1 else f"{free} freie Passivpunkte",
                                            "Unspent passive point" if free == 1 else f"{free} unspent passive points"),
                        self._say("Mindestens, Punkte aus Quests kommen dazu.", "At least, quests give more."), (), free)

    def _open_slots(self):
        shown = {row.slot for row in self.next}  # there it has a search of its own
        gear = [slot for slot in self._empty if slot not in shown]
        if gear:
            names = ", ".join(self.label(slot) for slot in gear)
            title = self._say("Leerer Platz" if len(gear) == 1 else f"{len(gear)} leere Plätze",
                              "Empty slot" if len(gear) == 1 else f"{len(gear)} empty slots",
                              "Leerer Slot" if len(gear) == 1 else f"{len(gear)} leere Slots")
            yield Cheap("slot", title, names, tuple(gear), len(gear), short=self._short(gear) if len(gear) <= 2 else "")

    def _gear(self):
        """The worn gear with its text; what is on the other weapon set counts as well."""
        for slot, item in self.items.items():
            text = str(item.gear.get("sourceText") or "")
            if text:
                yield slot, item, text, bool(CLOSED.search(text)), _mapping(self._bench.bases.get(self._base(item)))

    @cached_property
    def _socket_places(self):
        """({slot: empty sockets}, {slot: sockets it could still get})."""
        empty, small = {}, {}
        for slot, item, text, closed, base in self._gear():
            sockets = SOCKETS.search(text)
            if not sockets or not base.get("socketLimit"):
                continue  # without its line the code does not say how many there are
            count = sockets[1].upper().count("S")
            runes = re.findall(r"^Rune:[ \t]*(.*?)[ \t]*$", text, re.M)
            if runes and len(runes) == count and not re.search(r"^(?:Mirrored|Sanctified)\s*$", text, re.M | re.I):
                if free := sum(rune.casefold() in ("", "none") for rune in runes):
                    empty[slot] = free
            if not closed and item.rarity not in ("unique", "relic") and count < (base.get("sockets") or 0):
                small[slot] = base["sockets"] - count
        return empty, small

    def _sockets(self):
        """A rune is lost with its item, so it goes only into one worth keeping. Before the maps every item is a weak one
        and runes are found on the way: there only what is to be replaced now stays out."""
        maps = (self.level or 0) >= MAPS_LEVEL
        empty = {slot: count for slot, count in self._socket_places[0].items()
                 if (self._kept(slot) if maps else slot not in self._going)}
        if empty:
            count = sum(empty.values())
            yield Cheap("socket", self._say("Leere Fassung" if count == 1 else f"{count} leere Fassungen",
                                            "Empty socket" if count == 1 else f"{count} empty sockets",
                                            "Leerer Socket" if count == 1 else f"{count} leere Sockets"),
                        self._names(empty), tuple(empty), count, short=self._short(tuple(empty)))

    def _more_sockets(self):
        small = {slot: count for slot, count in self._socket_places[1].items() if self._kept(slot)}
        if small:
            count = sum(small.values())
            title = self._say("Platz für eine Fassung", "Room for a socket", "Platz für einen Socket") if count == 1 else \
                self._say(f"Platz für {count} Fassungen", f"Room for {count} sockets", f"Platz für {count} Sockets")
            yield Cheap("addsocket", title, self._names(small), tuple(small), count, "Artificer's Orb",
                        self._short(tuple(small)))

    def _names(self, counts):
        return ", ".join(self.label(slot) + (f" ({count})" if count > 1 else "") for slot, count in counts.items())

    @cached_property
    def _qualities(self):
        """{slot: (its quality, the currency that raises it)} of what is below the full quality."""
        import poe2_crafting_engine as engine

        found = {}
        for slot, item, text, closed, base in self._gear():
            currency = engine.quality_currency(base) if base else None
            quality = QUALITY.search(text)
            if currency and quality and not closed and int(quality[1]) < FULL_QUALITY:
                found[slot] = int(quality[1]), currency
        return found

    def _quality(self):
        found = {slot: row for slot, row in self._qualities.items() if self._kept(slot)}
        if found:
            names = ", ".join(f"{self.label(slot)} {self._percent(value)}" for slot, (value, _) in found.items())
            title = self._say(f"Qualität unter {FULL_QUALITY} %", f"Quality below {FULL_QUALITY}%",
                              f"Quality unter {FULL_QUALITY} %")
            yield Cheap("quality", title, names, tuple(found), len(found), next(iter(found.values()))[1],
                        self._short(tuple(found)))

    @cached_property
    def _bare_amulet(self):
        amulet = self.items.get("amulet")
        text = str(amulet.gear.get("sourceText") or "") if amulet else ""
        return bool(text) and not CLOSED.search(text) and not re.search(r"\b(?:Allocates|Weist zu)\b", text)

    def _anoint(self):
        if self._bare_amulet and self._kept("amulet"):
            yield Cheap("anoint", self._say("Amulett ohne Salbung", "Amulet without an anointment",
                                            "Amulet ohne Anoint"),
                        self._say("Eine Salbung gibt einen Passivknoten dazu.", "An anointment adds a passive skill.",
                                  "Ein Anoint gibt einen Passive dazu."), ("amulet",))

    def _flasks(self):
        found = {slot: better[0] for slot, item in self.items.items() if (better := self._better_flask(item))}
        if found:
            yield Cheap("flask", self._say("Besseres Fläschchen" if len(found) == 1 else "Bessere Fläschchen",
                                           "Better flask" if len(found) == 1 else "Better flasks",
                                           "Bessere Flask" if len(found) == 1 else "Bessere Flasks"),
                        ", ".join(dict.fromkeys(found.values())), tuple(found), len(found),
                        short=self._short(tuple(found)))

    # What to do next -------------------------------------------------------------------------------------------------

    @cached_property
    def next(self):
        """Up to three items. With a guide its own wishes for the phase, else only what holds for every character."""
        return tuple((self._from_guide() if self.guide else self._from_rules())[:NEXT])

    def upgrade(self, slot):
        """The Upgrade for a chosen place ("Besseren suchen"), None when there is nothing to look for."""
        if self.guide and (found := next((row for row in self._from_guide() if row.slot == slot), None)):
            return found
        rating = self.places.get(slot)
        if rating is None:
            return None
        if found := next((row for row in self.next if row.slot == slot), None):
            return found
        return self._flask_search(slot) if group_of(slot) in ("flask", "charm") else self._wanted(rating)

    def _flask_search(self, slot):
        """The best flask for the level where there is a better one, any charm for an empty place."""
        from poe2_build_items import _gear_data

        item, charm = self.items.get(slot), group_of(slot) == "charm"
        if charm:
            base = "" if item else next((name for name, row in _gear_data()["bases"].items() if row.get("type") == "Charm"
                                         and row.get("release", "released") == "released"), "")
        elif item is not None and self._better_flask(item) is None:
            base = ""
        else:
            base = self._best_flask(item_class(item) if item else self._flask_kind(slot))
        if not base:
            return None
        return Upgrade(slot, self.label(slot), self.places[slot].state, item,
                       _kind_name("Charm", self.language) if charm else self._base_shown(slot, base),
                       gear=_goal_gear(base, ()), level=self.level, exact=not charm)

    @cached_property
    def match(self):
        """The comparison with the guide's phase (poe2_blueprint_match.Match), None without a guide."""
        return compare(self.guide[0].phases[self.guide[1]], self.character) if self.guide else None

    def _from_guide(self):
        data, index = self.guide
        found = []
        for place in self.match.upgrades:
            if place.early:
                continue  # the character cannot wear it yet
            slot = self.hand(place.own_slot) if place.own else place.own_slot
            if any(row.slot == slot for row in found):
                continue  # one item for both weapon sets, wanted differently in each: the more useful one counts
            rating = self.places.get(slot)
            wishes = tuple(Wish(f"{line.need_text} {line.label}".strip(), "", "", line.have is None, line.have is not None)
                           for line in place.important if not line.met)[:WISHES]
            found.append(Upgrade(slot, self.label(slot),
                                 rating.state if rating else "empty", place.own, *self._guide_words(place), place.why(),
                                 wishes, place.goal.gear, data.bench(index, place.slot), self.level, place.goal))
        return found

    def _guide_words(self, place):
        """(title, detail) of a place the guide wants something else at."""
        goal, own, language = place.goal, place.own, self.language
        kind = _kind_name(item_class(goal), language) or self.label(place.own_slot)
        by_guide = self._say(f"Im Guide: {goal.name}", f"In the guide: {goal.name}")
        if goal.rarity == "unique":
            return goal.name, self._say(f"{kind} aus deinem Guide", f"{kind} from your guide")
        lines = [line for line in place.important if not line.met and line.key != "base"]
        named = [(line, name) for line in lines if (name := wish_name(_key_line(line.key), language))]
        if place.other_kind:
            old = _kind_name(item_class(own), language)
            return self._say(f"{kind} statt {old}", f"{kind} instead of {old}"), by_guide
        if not named:
            return kind, by_guide if place.own is None or not place.gain else place.gain
        line, name = named[0]
        title = self._phrase(kind, [name], []) if line.have is None else self._phrase(kind, [], [name])
        if line.need is not None:
            return title, self._say(f"{line.need_text} statt {line.have_text}", f"{line.need_text} instead of "
                                    f"{line.have_text}") if line.have is not None else \
                self._say(f"{line.need_text} im Guide", f"{line.need_text} in the guide")
        if line.have is not None and line.usual and line.have_text:
            return title, self._say(f"Du hast {line.have_text}, üblich sind {line.usual}",
                                    f"You have {line.have_text}, {line.usual} is usual")
        return title, self._say("Dem Guide hier wichtig", "Important to the guide here")

    @cached_property
    def _short_of(self):
        """{resistance: how much is missing}, the largest gap first: the elements, and chaos once they are at their cap.
        Where an element is not certain nothing is said about chaos either."""
        rows = {row.key: row for row in self.resists}
        elements = [rows[key] for key in ELEMENTS if key in rows]
        found = [row for row in elements if row.missing and row.complete]
        if not found and len(elements) == len(ELEMENTS) and all(row.complete for row in elements) and "chaos" in rows \
                and rows["chaos"].complete and rows["chaos"].missing:
            found = [rows["chaos"]]
        return {row.key: row.missing for row in sorted(found, key=lambda row: -row.missing)}

    @cached_property
    def _margin(self):
        """{resistance: how far it is above its cap, negative below it}; one that is not certain is not in here."""
        return {row.key: row.over - row.missing for row in self.resists if row.complete and not row.immune}

    def _missing(self, margin):
        """_short_of with other margins, such as those the items before have left."""
        short = {key: -margin[key] for key in ELEMENTS if margin.get(key, 0) < 0} or \
            {key: -margin[key] for key in self._short_of if key == "chaos" and margin[key] < 0}
        return dict(sorted(short.items(), key=lambda row: -row[1]))

    def _to_raise(self, row):
        """Whether more of a modifier helps: a resistance only while it is missing."""
        keys = _resists(row.english.split("\n"))
        return not keys or any(key in self._short_of for key in keys)

    def _item_resists(self, rating):
        """{resistance: what an item gives of it}, with its catalyst. Its base and its runes count: they go with it."""
        lines = [line for row in (*rating.mods, *rating.others) for line in row.english.split("\n")]
        text = str(rating.item.gear.get("sourceText") or "") if rating.item else ""
        if quality := CATALYST.search(text):
            lines = [self._catalysed(line, text, int(quality[1])) for line in lines]
        return _resists(lines)

    def _catalysed(self, line, text, quality):
        """A line of an item with the quality of its catalyst, where it raises this resistance. A catalyst the Runbook
        does not know counts for every one: rather a little too much asked of the next item than too little."""
        import poe2_crafting_engine as engine

        name = CATALYST_NAME.search(text)
        kind = engine.catalyst(self._bench.currencies.get(f"{name[1]} Catalyst")) if name else None
        keys = _resists([line])
        return engine.enhance([line], quality)[0] if keys and (kind is None or kind[0] in keys) else line

    def _from_rules(self):
        """One after the other: what an item brings is no longer missing for the next one, and what it takes of the
        surplus above a cap is no longer there to spare. What it adds to a surplus is not to spare for the next one
        either (_wanted): the player may buy only that one."""
        found, margin = [], dict(self._margin)
        while len(found) < NEXT:
            rows = self._ranked(margin, {row.slot for row in found})
            if not rows:
                break
            found.append(rows[0])
            margin = {key: rest + rows[0].net.get(key, 0) for key, rest in margin.items()}
        return found

    def _ranked(self, margin, taken):
        """The places worth a change, by what the change brings in the end: what the own item gives is taken off."""
        found, short = [], self._missing(margin)
        for slot, rating in self.places.items():
            if rating.state in ("unique", "open") or group_of(slot) in ("flask", "charm", "jewel") \
                    or slot in taken:
                continue
            if slot in ("main2", "off2"):  # a second weapon is no place of its own here, one for both sets counts fully
                if not in_both_sets(self.items, slot):
                    continue
                weight = SLOT_WEIGHT[CROSSED[slot]]
            else:
                weight = SLOT_WEIGHT.get(slot, 1)
            upgrade = self._wanted(rating, margin)
            if upgrade is None or upgrade.gear is None:
                continue
            fixes = sum(min(missing, max(0, upgrade.net.get(key, 0)), 30) * (1 if key in ELEMENTS else CHAOS_WORTH)
                        for key, missing in short.items()) \
                - sum(lost * (1 if key in ELEMENTS else CHAOS_WORTH) for key, lost in upgrade.lost.items())
            if not any(wish.new or wish.higher for wish in upgrade.wishes) or rating.state == "good" and fixes <= 0:
                continue
            worth = weight * (1 - rating.score) * (GOOD_WORTH if rating.state == "good" else 1) \
                + fixes / 6
            if worth > 0:
                found.append((worth * (WEAK_FIRST if rating.state in ("weak", "empty") else 1), upgrade))
        found.sort(key=lambda row: -row[0])
        return [upgrade for _worth, upgrade in found]

    def _wanted(self, rating, margin=None):
        """What to look for at a place: the modifiers that suit the character, at least as high as its own, then a missing
        resistance and the own pool. Something new only goes where a prefix or suffix is free or taken by a weak modifier
        (ModRow.weak): what serves the build is never given up without a word (trade_off says it). Its weapon only gets
        better modifiers of its own kind: which skill it serves is not ours to say. A search that could only find
        something worse has no `gear`."""
        db = self._bench
        if rating.state in ("unique", "open"):
            return None
        margin = self._margin if margin is None else margin
        short = self._missing(margin)
        # Every row has a search of its own: what the items before it would bring is not there to spare yet.
        spared = {key: min(rest, self._margin.get(key, rest)) for key, rest in margin.items()}
        base = self._base(rating.item) if rating.item else self._plain_base(rating.slot, short)
        if not base:
            return None
        kind = self._kind(rating)
        category = _category(rating.item) if rating.item else ""
        weapon = rating.slot.startswith(("main", "off"))
        shield = rating.slot.startswith("off") and category.startswith("armour.")
        families = {ident: family for ident in db.profiles.get(db.bases[base].get("profile"), ())
                    if (family := db.family(ident)) and family["source"] == "Base"
                    and any((tier.get("weight") or 0) > 0 for tier in family["tiers"])}
        helping = sorted((row for row in rating.mods if row.helps and row.suits),
                         key=lambda row: (-row.weight, row.quality))
        # What no orb rolls, such as the minion modifiers of a Genesis Tree belt, is asked for as it is. A resistance
        # among them is any resistance (keep).
        special = {row.family: db.family(row.family) for row in helping if row.family and row.family not in families
                   and row.family in db.profiles.get(db.bases[base].get("profile"), ())
                   and not _resists(row.english.split("\n"))}
        families.update(special)
        asked = [row for row in helping if row.family in families]
        # What holds its place although no search can ask for it; one of unknown side may be in the way on both.
        held = Counter(row.side for row in rating.mods if not row.weak and row not in asked)
        places = _side_room(rating.slot)
        # What serves the build stays in the search, however long it gets; a strong item has no search then.
        limit = WISHES if rating.state == "good" else max(WISHES, min(2 * places, len(asked) + 1))
        own = self._item_resists(rating)
        if self.inoculated:
            own.pop("chaos", None)
        # What a new item has to bring of each resistance so that none gets worse; the surplus above a cap is to spare.
        left = {key: rest for key, amount in own.items() if (rest := amount - max(0, spared.get(key, 0))) > 0}
        beside = _resists([line for mod in rating.others for line in mod.english.split("\n")])
        chosen = {}  # family: (its lines with the lowest values, new, higher)
        room = Counter()
        known = {row.family for row in rating.mods}

        def take(ident, lines, new, higher=False):
            side = families[ident]["side"]
            groups = {families[each]["group"] for each in chosen}
            taken = room[side] + (0 if ident in known else held[side] + held[""])
            if ident in chosen or families[ident]["group"] in groups or taken >= places or len(chosen) == limit:
                return
            chosen[ident] = lines, new, higher
            room[side] += 1
            for key, amount in _resists(lines).items():
                if key in left and (rest := left.pop(key) - amount) > 0:
                    left[key] = rest

        def keep(least):
            """The resistances of the own base, its runes and small modifiers that nothing asked for brings yet."""
            for key, amount in sorted(left.items(), key=lambda row: -row[1]):
                ident = self._resist_family(families, key)
                if key not in left or amount < least or not ident:
                    continue
                lines = self._enough(families[ident], amount)
                if key in short:
                    lines = max(lines, self._usual(families[ident]), key=lambda each: _least(each[0]) or 0)
                take(ident, lines, False, key in short and (_least(lines[0]) or 0) > own[key])

        spare = set()  # what the character is above its cap without
        for row in asked:
            family, mine = families[row.family], row.english.split("\n")
            keys = _resists(mine)
            if keys and not any(key in left or key in short for key in keys):
                spare.add(row.family)
            elif keys and len(mine) == 1 and all(margin.get(key, -1) >= 0 for key in keys):
                take(row.family, self._enough(family, max(left[key] for key in keys if key in left), row), False)
            else:
                more = row.quality < .8 and row.family not in special \
                    and (not keys or any(key in short for key in keys))
                rank = max(row.reach, row.tier - 1) if more else row.tier
                lines = _at_least(_lines(family, rank), mine)
                if len(keys) == len(mine) == 1:  # with what its base and runes give of the same resistance
                    key, amount = next(iter(keys.items()))
                    both = self._enough(family, min(left.get(key, 0), amount + beside[key]), row)
                    if (_least(both[0]) or 0) >= amount + beside[key]:
                        lines = max(lines, both, key=lambda each: _least(each[0]) or 0)
                take(row.family, lines, False, rank < row.tier)
        keep(SMALL_LOSS)
        for line in self._missing_lines(rating.slot, short) if not weapon or shield else ():
            ident = next((ident for ident, family in families.items() if ident not in known
                          and len(family["tiers"][0]["lines"]) == 1
                          and _shape(family["tiers"][0]["lines"][0]) == _shape(line)), None)
            if ident:
                take(ident, self._usual(families[ident]), True)
        keep(0)
        searched = bool(chosen)
        if chosen and not any(new or higher for _asked, new, higher in chosen.values()):
            # Nothing to gain by name: then only an item with everything the own one has is no worse.
            chosen.clear()
            room.clear()
            for row in asked:
                take(row.family, _at_least(_lines(families[row.family], row.tier), row.english.split("\n")), False)
            searched = bool(chosen) and all(row.family in chosen for row in helping)
        elif rating.state == "good":  # a strong item goes only for one that keeps what makes it strong
            searched = searched and all(row.family in chosen or row.family in spare for row in helping)
        base = self._newer_base(base) if rating.item and self._old_base(rating.item) else base
        craft = base, self._craft_level(base), tuple(chosen)
        loose = self._loose(base, asked, chosen) if rating.state != "good" else ()
        if loose is None:
            searched, loose = False, ()
        for row in loose:
            if row.weight < 3 and not chosen[row.family][2]:  # from the tier below the own one on
                family = families[row.family]
                rank = min(row.tier + 1, max(tier["t"] for tier in family["tiers"]))
                chosen[row.family] = _lines(family, rank), False, False
        loose = {row.family for row in loose}
        wishes = tuple(self._wish(ident, *what, ident in loose) for ident, what in chosen.items())
        brought = _resists([line for wish in wishes for line in wish.english.split("\n")])
        net = {key: brought[key] - own[key] for key in RESISTANCES if key in own or key in brought}
        lost = {key: math.ceil(gone) for key in own if (gone := -net[key] - max(0, spared.get(key, 0))) > 0}
        gains = any(wish.new or wish.higher for wish in wishes)
        if not searched or lost and not gains:
            # What it needs is the player's choice: the workbench takes its base, a search has nothing to ask.
            return Upgrade(rating.slot, rating.label, rating.state, rating.item, kind, craft=craft, level=self.level)
        title, swap, crafted = self._title(kind, wishes, rating, families)
        asked = self._summed(wishes)
        return Upgrade(rating.slot, rating.label, rating.state, rating.item, title,
                       self._effect(rating, wishes, families, net, lost), rating.reasons, asked,
                       _goal_gear(db.bases[base].get("name10") or base, asked), craft if crafted else None, self.level,
                       net=net, lost=lost, swap=swap)

    @staticmethod
    def _loose(base, asked, chosen):
        """The own modifiers (ModRow) of which the new item may miss one, as no second item has all of a long list. What
        is new is a must, and so are resistances and mostly what the class is bought for. A search has at most WISHES
        musts: None where that cannot be. Modifiers with the same stat, such as rarity as prefix and suffix, are one:
        the trade site only knows their sum."""
        stats = {ident: _trade_stats(base, "\n".join(lines)) or frozenset((ident,))
                 for ident, (lines, _new, _higher) in chosen.items()}
        rows, groups = {row.family: row for row in asked}, []
        for stat in dict.fromkeys(stats.values()):
            # A sum that a hybrid or a must has a part in is a must as well.
            idents = [ident for ident, each in stats.items() if each & stat]
            shapes = {_shape("\n".join(chosen[ident][0])) for ident in idents}
            if len(shapes) == 1 and _one_filter(base, "\n".join(chosen[idents[0]][0])) and all(
                    stats[ident] == stat and ident in rows and not _resists(rows[ident].english.split("\n"))
                    for ident in idents):
                groups.append([rows[ident] for ident in idents])
        gains = {stats[ident] for ident, (_lines, new, higher) in chosen.items() if new or higher}
        count = len(set(stats.values()))

        def higher(group):
            return any(chosen[row.family][2] for row in group)

        def heavy(group):
            return any(row.weight >= 3 for row in group)

        if count <= WISHES:
            plain = [group for group in groups if not heavy(group) and not higher(group)]
            fits = len(plain) >= LOOSE and any(new for _lines, new, _higher in chosen.values())
            return [row for group in plain for row in group] if fits else []
        if len(gains) == 1:
            groups = [group for group in groups if stats[group[0].family] not in gains]  # the only gain stays a must
        loose = [group for group in groups if not heavy(group)]
        for group in sorted(filter(heavy, groups), key=lambda group: (higher(group), min(row.quality for row in group))):
            if len(loose) >= 2 and count - len(loose) <= WISHES:
                break
            loose.append(group)
        return [row for group in loose for row in group] if len(loose) >= 2 and count - len(loose) <= WISHES else None

    def _summed(self, wishes):
        """The wishes as the trade site counts them: equal lines of two modifiers are one, with the sum of their values."""
        found = {}
        for wish in wishes:
            same = found.setdefault(_shape(wish.english), [])
            same.append(wish)
        return tuple(same[0] if len(same) == 1 else self._wish(
            same[0].family, _sum_lines([wish.english.split("\n") for wish in same]), any(wish.new for wish in same),
            any(wish.higher for wish in same), all(wish.loose for wish in same)) for same in found.values())

    @cached_property
    def _spare_attributes(self):
        """{attribute: how much of it the character can spare}, 0 where something builds on it or nobody can say."""
        from poe2_build_items import _gear_data

        known, spare = catalogue()["skills"], {}
        gems = {word for skill in self.skills for word in _mapping(known.get(skill.id)).get("attributeRequirements") or ()}
        for name, short in ATTRIBUTES.items():
            has = self._pob.get(short) if self._pob else self._reading["values"].get(name)
            builds = any(re.search(name, line, re.I) and not PLAIN_ATTRIBUTE.search(line) for line in self._lines_worn)
            # What a gem asks for grows with its level and is not in the data.
            if not isinstance(has, (int, float)) or builds or short.casefold() in gems:
                spare[name] = 0
                continue
            asks = [_mapping(_mapping(_gear_data()["bases"].get(base_name(item))).get("requires")).get(short.casefold())
                    for item in self.items.values()]
            spare[name] = max(0, has - max((ask for ask in asks if ask), default=0))
        return spare

    def _price(self, row):
        """How much it hurts to give a modifier up: rarity least, then attributes, what makes minions stronger most. None
        for one that has to stay."""
        english = row.english
        if not row.tier or _resists(english.split("\n")):
            return None
        if ALLIED.search(english):
            return 3
        if not self._names_of(english):
            return None
        kind = theme(english)
        if kind == "attributes":
            names = [name for name in ATTRIBUTES if re.search(rf"{name}|all attributes", english, re.I)]
            amount = _least(english) or 0
            flat = re.match(r"\+\d+ to ", english)
            return 1 if flat and all(self._spare_attributes[name] >= amount for name in names) else None
        return 0 if kind == "rarity" else 2

    @cached_property
    def _exchange(self):
        """(slot, ModRow): the cheapest modifier to give up for the resistance the build misses most. None as soon as one
        place could take it without that, or where that is not certain."""
        key = next(iter(self._short_of), "")
        if not key or self.guide:
            return None
        found = []
        for slot, rating in self.places.items():
            if rating.state == "unique" or group_of(slot) in ("flask", "charm", "jewel") or slot.startswith("main"):
                continue
            if rating.item is None:
                return None  # whatever comes here can bring it
            profile = _mapping(self._bench.bases.get(self._base(rating.item))).get("profile")
            families = {ident: family for ident in self._bench.profiles.get(profile, ())
                        if (family := self._bench.family(ident)) and family["source"] == "Base"}
            ident = self._resist_family(families, key)
            if not ident:
                continue
            rows = [row for row in rating.mods if row.side == families[ident]["side"] and not row.weak]
            if len(rows) < _side_room(slot) or any(key in _resists(row.english.split("\n")) for row in rows):
                return None  # there is room for it, or it has some that can grow
            found += [((price, row.fractured, row.weight, row.quality), slot, row) for row in rows
                      if (price := self._price(row)) is not None]
        return min(found, key=lambda row: row[0])[1:] if found else None

    def trade_off(self, slot):
        """(words, tooltip) of the missing resistance as an open exchange at the one place it costs least: "Chaos nur statt
        Rarity". () everywhere else. It is no recommendation and in no search."""
        if self._exchange is None or self._exchange[0] != slot:
            return ()
        english, key = self._exchange[1].english, next(iter(self._short_of))
        other = self._say("Kreaturen-Mod", "a minion modifier", "Minion-Mod") if ALLIED.search(english) \
            else self._names_of(english)[0].removeprefix("=")
        name = self._say(*ELEMENT_WORDS[key])
        missing = f"{self._percent(self._short_of[key])} {name}"
        return (self._say(f"{name} nur statt {other}", f"{name.capitalize()} only instead of {other}"),
                self._say(f"{missing} fehlen, und kein Item hat dafür Platz. Hier kostet der Tausch am wenigsten.",
                          f"{missing} missing, and no item has room for it. The exchange costs least here."))

    def recommends(self, slot):
        """Whether the item of a place is worth changing: the card says so exactly where "next" would. What is good stays
        unless it is among those three; with a guide only what the guide wants counts."""
        if any(row.slot == slot for row in self.next):
            return True
        if self.guide:
            return any(row.slot == slot for row in self._from_guide())
        rating = self.places.get(slot)
        if rating is None or rating.state in ("good", "unique", "open") or group_of(slot) in ("flask", "charm"):
            return False
        upgrade = self.upgrade(slot)
        return bool(upgrade and upgrade.gear and any(wish.new or wish.higher for wish in upgrade.wishes))

    def _resist_family(self, families, key):
        """The modifier that gives this one resistance alone, "" where the item class has none."""
        shape = _shape(f"+30% to {NAMES[key][1]}")
        return next((ident for ident, family in families.items() if len(family["tiers"][0]["lines"]) == 1
                     and _shape(family["tiers"][0]["lines"][0]) == shape), "")

    def _usual(self, family):
        """The lines of what a search asks of a new modifier (WITHIN)."""
        return _lines(family, min(max(tier["t"] for tier in family["tiers"]), self._reach(family) + WITHIN))

    def _enough(self, family, needed, row=None):
        """The lines of a resistance with as much of it as the caps need, at most what the character can wear or has."""
        reach = min(self._reach(family), row.tier) if row else self._reach(family)
        for tier in sorted(family["tiers"], key=lambda tier: -tier["t"]):
            if tier["t"] >= reach and _most(tier["lines"][0]) >= needed:
                return _at_least(_lines(family, tier["t"]), [str(math.ceil(needed))])
        lines = _lines(family, reach)
        return _at_least(lines, row.english.split("\n")) if row else lines

    def _kind(self, rating):
        """What lies at a place, by its class: "Fokus"; rings and the like by the place itself."""
        if rating.item is not None:
            return _kind_name(item_class(rating.item), self.language) or rating.label
        return "Ring" if rating.slot.startswith("ring") else rating.label

    def _plain_base(self, slot, short):
        """A base to begin with where nothing is worn, "" where the kind of item is the player's own choice (weapons and
        armour). The search asks for every ring, amulet or belt."""
        level = self.level or 1
        if slot == "amulet":
            found = "Stellar Amulet" if level >= 25 else "Crimson Amulet"
        elif slot == "belt":
            found = "Rawhide Belt"
        elif group_of(slot) == "ring" or slot.startswith("ring"):
            found = next((RING_BASES[key] for key in short if key in RING_BASES), "")
            if (_mapping(self._bench.bases.get(found)).get("reqLevel") or 0) > level or not found:
                found = "Iron Ring"
        else:
            return ""
        return found if found in self._bench.bases else ""

    def _newer_base(self, base):
        """The highest base with the same modifiers the character can wear; the ones of Verisium are made, not found."""
        rows = self._bench.bases
        kin = [(row.get("reqLevel") or row.get("dropLevel") or 1, name) for name, row in rows.items()
               if row.get("profile") == rows[base].get("profile") and row.get("type") == rows[base].get("type")
               and row.get("release", "released") == "released" and not row.get("hidden")
               and not name.startswith(("Runeforged ", "Runemastered "))]
        return max(((level, name) for level, name in kin if level <= (self.level or 100)), default=(0, base))[1]

    def _craft_level(self, base):
        level = min(82, max(1, math.floor((self.level or 82) / .8)))
        return max(level, self._bench.bases[base].get("dropLevel") or 1)

    def _missing_lines(self, slot, short):
        """The lines of what helps every character here."""
        if slot == "boots":
            yield "30% increased Movement Speed"
        for key in tuple(short)[:2]:
            yield f"+30% to {NAMES[key][1]}"
        pool = self.taste.pool
        if pool in ("es", "hybrid"):
            yield "50% increased Energy Shield"
            yield "+50 to maximum Energy Shield"
        if pool in ("life", "hybrid"):
            yield "+50 to maximum Life"

    def _wish(self, ident, lines, new, higher, loose=False):
        lead = self._say("ab ", "from ")
        shown = " / ".join(self._shown(line) for line in lines)
        return Wish(lead + shown if shown[0] in "+0123456789" else shown, "\n".join(lines), ident, new, higher,
                    loose)

    def _phrase(self, kind, new, higher):
        """"Fokus mit Kälte- und Blitzwiderstand", "Ring mit Kältewiderstand und mehr Leben": two names at most."""
        lead, more, both = self._say("mit", "with"), self._say("mehr", "more"), self._say("und", "and")
        names = [(name, False) for name in dict.fromkeys(new)][:2]
        names += [(name, not name.startswith("=")) for name in dict.fromkeys(higher) if name not in new]
        # A name of two parts, such as armour and evasion, stands alone.
        names = names[:1 if any(f" {both} " in name for name, _more in names[:2]) else 2]
        pair = False
        if len(names) == 2:
            (first, raised), (second, also) = names
            for tail in ("widerstand", " Resistance", " resistance"):
                if first.endswith(tail) and second.endswith(tail) and " " not in first.removesuffix(tail):
                    first, also = first.removesuffix(tail) + ("-" if tail == "widerstand" else ""), raised
                    pair = True
            names = [(first, raised), (second, also and not raised)]
        words = [(f"{more} " if raised else "") + name.removeprefix("=") for name, raised in names]
        title = f"{kind} {lead} {f' {both} '.join(words)}" if words else kind
        # One name says enough where two do not fit; a pair of resistances shares its word and stays short.
        return f"{kind} {lead} {words[0]}" if len(title) > TITLE_WIDTH and not pair else title

    def _names_of(self, english):
        """The short names of a modifier's lines."""
        return [name for line in english.split("\n") if (name := wish_name(line, self.language))]

    def _title(self, kind, wishes, rating, families):
        """(title, the weak modifier in it that makes room, whether the own item can be crafted into it). A new modifier
        whose name the own item has by another one, such as the energy shield beside its mana, brings "mehr" of it.
        Fractured modifiers stay for good: then it is "Neuer Gürtel mit …"."""
        named = [(wish, names[0]) for wish in wishes if (names := self._names_of(wish.english))]
        has = self._named_already(rating)
        new = {name: wish for wish, name in named if wish.new and name not in has}
        going = [self._makes_room(rating, families[wish.family]["side"]) for wish in wishes if wish.new]
        crafted = not any(row and row.fractured for row in going)
        if not crafted:
            kind = self._new_kind(rating.slot, kind)
        if len(new) == 1:  # "Gürtel mit Leben statt Mana"
            name, wish = next(iter(new.items()))
            gone = self._makes_room(rating, families[wish.family]["side"])
            old = next(iter(self._names_of(gone.english)), "").removeprefix("=") if gone else ""
            title = self._phrase(kind, [name], []) + self._say(" statt ", " instead of ") + old
            if old and len(title) <= TITLE_WIDTH:
                return title, old, crafted
        return self._phrase(kind, list(new), [name for wish, name in named if wish.higher]
                            + [name for wish, name in named if wish.new and name in has]), "", crafted

    def _new_kind(self, slot, kind):
        """"Neuer Gürtel", "Neue Stiefel", "Neues Amulett"."""
        ending = "e" if slot in ("body", "gloves", "boots") else "es" if slot == "amulet" else "er"
        lead = self._say(f"Neu{ending}", "New")
        return f"{lead} {kind.lower() if self.language == 'en' else kind}"

    @staticmethod
    def _makes_room(rating, side):
        """The weakest modifier of a side that is full, None where a place is free or nobody can say."""
        here = [row for row in rating.mods if row.side == side]
        full = rating.free[side == "suffix"] == 0 if rating.free else len(here) >= _side_room(rating.slot)
        return min((row for row in here if row.weak), key=lambda row: (row.weight, row.quality), default=None) \
            if full and rating.room >= 2 * _side_room(rating.slot) else None

    def _named_already(self, rating):
        return {name for row in rating.mods for name in self._names_of(row.english)}

    def _effect(self, rating, wishes, families, net, lost):
        """What the change brings against the first thing the title names, else what the own item has of it; then what it
        costs."""
        gain = self._gain_text(rating, wishes, families, net, lost)
        if not lost:
            return gain
        names = [f"{self._percent(amount)} {self._say(*ELEMENT_WORDS[key])}"
                 for key, amount in sorted(lost.items(), key=lambda row: -row[1])[:2]]
        cost = self._say("Kostet bis zu ", "Costs up to ") + self._say(" und ", " and ").join(names)
        return f"{gain}. {cost}" if gain else cost

    def _gain_text(self, rating, wishes, families, net, lost):
        short, new = self._short_of, [wish for wish in wishes if wish.new]
        mine = {row.family for row in rating.mods}
        resists = {key: wish for wish in (*new, *(wish for wish in wishes if wish.higher and wish.family not in mine))
                   for key in short if wish.english.casefold().endswith(f"{key} resistance")}
        if resists:
            if not lost and all(net.get(key, 0) >= missing for key, missing in short.items()):
                if "chaos" in short:
                    return self._say("Dann ist auch Chaos voll", "Then chaos is at its cap as well")
                if all(key in self._margin for key in ELEMENTS):
                    return self._say("Dann sind alle drei Elemente voll", "Then all three elements are at their cap")
            key, wish = next(iter(resists.items()))
            most = self._percent(_most(next(tier for tier in families[wish.family]["tiers"]
                                            if tier["t"] == self._reach(families[wish.family]))["lines"][0]))
            name, missing = self._say(*ELEMENT_WORDS[key]), self._percent(short[key])
            return self._say(f"{missing} {name} fehlen, hier passen bis {most} rein",
                             f"{missing} {name} missing, up to {most} fits here")
        if rating.item is None:
            return self._say("Der Platz ist noch leer", "The slot is still empty")
        has = self._named_already(rating)
        fresh = [names[0] if (names := self._names_of(wish.english)) else "" for wish in new]
        if missing := [name for name in fresh if name not in has]:
            name = missing[0].removeprefix("=")
            return self._say(f"Jetzt ohne {name}", "None of it on yours yet") if name else ""
        row = next((row for wish in wishes if wish.higher for row in rating.mods if row.family == wish.family), None)
        if row:
            return self._say(f"Jetzt Stufe {row.tier} von {row.tiers}", f"Yours is tier {row.tier} of {row.tiers}",
                             f"Jetzt Tier {row.tier} von {row.tiers}")
        if not fresh:
            return ""
        # More of what it has: the room left says why, not how good the item is already ("2 starke Mods, die …").
        strong = sum(row.helps and row.quality >= STRONG for row in rating.mods)
        if rating.item.rarity == "magic" or not strong:
            return re.split(r"(?<=[.:])\s", rating.reason, maxsplit=1)[0].rstrip(".")
        fits = all(self._side_free(rating, _mapping(families.get(wish.family)).get("side")) for wish in new)
        if not rating.closed and fits and (left := rating.room - rating.count):
            return self._say(f"Noch Platz für {left} {'Mod' if left == 1 else 'Mods'}",
                             f"Room for {left} more {'modifier' if left == 1 else 'modifiers'}")
        return self._say(f"Erst {strong} von {rating.room} Mods stark",
                         f"Only {strong} of {rating.room} modifiers strong") if strong < rating.room else ""

    @staticmethod
    def _side_free(rating, side):
        """Whether a modifier of this side still fits: a free suffix is no room for more energy shield."""
        if rating.free:
            return rating.free[side == "suffix"] > 0 if side else sum(rating.free) > 0
        # Without the item's own word a modifier of unknown side may take the place.
        return sum(not side or row.side in ("", side) for row in rating.mods) < rating.room // (2 if side else 1)


# Items ----------------------------------------------------------------------------------------------------------------

def _slot_label(slot, language):
    from poe2_build_loadout import slot_label

    return slot_label(slot, language)


def _kind_name(kind, language):
    """The class of an item as one says it: "Fokus"."""
    from poe2_build_loadout import slot_label

    if kind in ("Life Flask", "Mana Flask"):
        return slot_label("lifeFlask" if kind == "Life Flask" else "manaFlask", language)
    return (GERMAN_ITEM_TYPES.get(kind, "") if language == "de" else kind.replace("TrapTool", "Trap")) if kind else ""


@lru_cache(maxsize=1024)
def wish_name(english, language):
    """A modifier in a few words as they follow "mit mehr" (WISH_NAMES): "Kältewiderstand", "physischem Schaden". "=" at
    the start keeps "mehr" away, "" stands for one without a short name."""
    from poe2_blueprint_match import RESISTANCE, VALUE

    index = {"de": 0, "en": 1}.get(language, 2)
    if match := SKILL_LEVELS.search(english) or re.search(r"level of all()\b", english, re.I):
        words = LEVEL_WORDS.get(match[1].casefold().removesuffix(" gem"))
        lead = ("Stufen für ", "levels for ", "Levels für ")[index]
        return lead + words[index] if words else ""
    shown = None
    if match := RESISTANCE.fullmatch(VALUE.sub("+#%", english, count=1).casefold()):
        if match[1] in RESISTANCES:
            name = NAMES[match[1]]
            shown = (name[0], name[1].casefold(), name[1])
    elif re.search(r"as extra", english, re.I) and (match := DAMAGE.search(english)):
        words = ELEMENT_WORDS.get(match[1].casefold())
        shown = words and (f"Extra-{words[0]}schaden", f"extra {words[1]} damage", f"Extra {words[2]} Damage")
    elif match := re.search(r"maximum (fire|cold|lightning|chaos) resistance", english, re.I):
        words = ELEMENT_WORDS[match[1].casefold()]
        shown = (f"maximalem {words[0]}widerstand", f"maximum {words[1]} resistance", f"Maximum {words[2]} Resistance")
    elif (match := re.search(r"\b(fire|cold|lightning|chaos) (?:\w+ )??damage", english, re.I)) \
            and not re.search(r"\bspell damage", english, re.I):
        words = ELEMENT_WORDS[match[1].casefold()]
        shown = (f"{words[0]}schaden", f"{words[1]} damage", f"{words[2]} Damage")
    shown = shown or next((names for pattern, names in WISH_NAMES if pattern.search(english)), None)
    if not shown:
        return ""
    whose = next((words for pattern, words in (
        (r"\ballies\b", (" für Verbündete", " for allies", " für Allies")),
        (r"\bminions? have\b|\bminions? deal\b", (" für Kreaturen", " for minions", " für Minions")))
        if re.search(pattern, english, re.I)), ("", "", ""))
    return shown[index] + whose[index]


def _key_line(key):
    """The English line behind the key of a poe2_blueprint_match.Line."""
    if key in RESISTANCES:
        return f"+#% to {NAMES[key][1]}"
    if key in ("life", "mana"):
        return f"+# to maximum {key}"
    return f"+# to {NAMES[key][1]}" if key in NAMES else key


def _category(item):
    from poe2_item_actions import _trade_category

    return _trade_category(base_name(item)) or ""


def _shape(line):
    from poe2_crafting_import import _skeleton

    return _skeleton(line)


def _side_room(slot):
    """How many prefixes, and how many suffixes, a rare item holds."""
    return (JEWEL_ROOM if group_of(slot) == "jewel" else RARE_ROOM) // 2


def _sides(text):
    """{shape of a line: "prefix" or "suffix"} where Path of Building writes it at the line, "" when it says both."""
    found = {}
    for line in text.splitlines():
        flags = {flag.strip() for match in FLAG.finditer(line) for flag in match[1].split(",")} & {"prefix", "suffix"}
        if len(flags) == 1:
            shape, side = _shape(FLAG.sub("", line).strip()), flags.pop()
            found[shape] = side if found.get(shape, side) == side else ""
    return found


def _fractured(text):
    """What is marked as fractured: (the ids of the modifiers, the lines). An item copied in the game has no ids, and Path
    of Building has none for a modifier it does not know."""
    rows = [match for line in text.splitlines() if (match := AFFIX.match(line.strip()))]
    return ({match[3] for match in rows if "{fractured}" in match[2]},
            [FLAG.sub("", line).strip() for line in text.splitlines() if "fractured" in FLAG.findall(line)
             and not AFFIX.match(line.strip())])


def _can_roll(line, rolled):
    """Whether a tier's line can have the values of a rolled one."""
    import poe2_crafting_engine as engine

    low, high = (NUMBER.findall(engine.RANGE.sub(lambda match: match[index], line)) for index in (1, 2))
    return all(min(float(a), float(b)) <= float(value) <= max(float(a), float(b))
               for a, b, value in zip(low, high, NUMBER.findall(rolled)))


def _defences(base):
    """The defences a base gives: "armour", "evasion", "energyShield"."""
    from poe2_build_items import _gear_data

    lines = _mapping(_gear_data()["bases"].get(base)).get("stats") or ()
    return {key for key, word in (("armour", "Armour"), ("evasion", "Evasion"), ("energyShield", "Energy Shield"))
            if any(re.match(rf"{word}\b.*: [1-9]", line) for line in lines)}


def _recovers(row):
    return any(re.match(r"(?:Life|Mana) Recovered: \d", line) for line in row.get("stats") or ())


@lru_cache(maxsize=1)
def _notables():
    from poe2_blueprint_calc import calc_data

    return {row["name"]: tuple(row.get("stats") or ()) for row in calc_data()["releaseTree"]["nodes"].values()
            if row.get("name") and (row.get("type") or row.get("kind")) == "notable"}


def _anointed(line):
    """The lines of the passive an amulet allocates, the line itself for one the tree does not know."""
    return _notables().get(line.removeprefix("Allocates ").strip()) or (line,)


@lru_cache(maxsize=64)
def _tier_index(profile):
    """{the client's id of a modifier: (family id, family, tier)} of a base's profile. Path of Building uses the same."""
    import poe2_crafting_engine as engine

    db, found = engine.bench(), {}
    rows = [(ident, family) for ident in (*db.profiles.get(profile, ()), *db.legacy.get(profile, ()))
            if (family := db.family(ident))]
    # An essence gives some tiers of a regular modifier: the regular one names all of them.
    for ident, family in sorted(rows, key=lambda row: row[1]["source"] != "Base"):
        for tier in family["tiers"]:
            found.setdefault(tier["id"], (ident, family, tier))
    return found


def _by_ids(db, base, gear, lines):
    """([(family id, family, tier, how many tiers, how far it rolled)], free places) from the modifier ids Path of
    Building writes into an item, (None, None) without them or when one of them is unknown."""
    text = str(gear.get("sourceText") or "")
    if not base or not re.search(r"^Crafted: true\s*$", text, re.M):
        return None, None
    index, found, free = _tier_index(db.bases[base].get("profile")), [], [0, 0]
    rows = [match for line in text.splitlines() if (match := AFFIX.match(line.strip()))]
    for match in rows:
        if match[3] == "None":
            free[match[1] == "Suffix"] += 1
        elif match[3] in index:
            ident, family, tier = index[match[3]]
            roll = re.search(r"\{range:(0(?:\.\d+)?|1(?:\.0+)?)\}", match[2])
            found.append((ident, family, tier, len(family["tiers"]), roll[1] if roll else None))
        else:
            return None, None
    if not found and lines:
        return None, None
    return found, tuple(free) if rows else None


def _by_text(db, base, item):
    """The same from the lines alone, as for an item copied in the game."""
    from poe2_crafting_import import ImportProblem, read_item

    if not base or not item.wanted:
        return []
    level = ITEM_LEVEL.search(str(item.gear.get("sourceText") or ""))
    lines = [f"Rarity: {'Magic' if item.rarity == 'magic' else 'Rare'}",
             *(("Item",) if item.rarity != "magic" else ()), db.bases[base].get("name10") or base,
             f"Item Level: {level[1] if level else 100}",
             *(mod.english + (" (desecrated)" if mod.kind == "desecrated" else "") for mod in item.wanted)]
    try:
        read = read_item("\n".join(lines), db)
    except (ImportProblem, KeyError, TypeError, ValueError):
        return []
    found = []
    for row in read.item["mods"]:
        family = db.family(row.get("group") or "")
        tier = next((tier for tier in (family or {}).get("tiers", ()) if tier["id"] == row["tier"]), None)
        if tier:
            found.append((row["group"], family, tier, len(family["tiers"]), None))
    return found


def _rolled_line(line, fraction):
    from poe2_build_items import _interpolate

    return _interpolate(line.replace("—", "-"), [f"range:{fraction}"])


def _lowest(line):
    """A tier's line with its lowest values."""
    import poe2_crafting_engine as engine

    def low(match):
        values = [text.replace("−", "-") for text in match.groups()[:2]]
        return min(values, key=lambda text: abs(float(text)))
    return engine.RANGE.sub(low, line)


def _lines(family, rank):
    """The lines of a modifier's tier with their lowest values."""
    return [_lowest(line) for line in next(tier for tier in family["tiers"] if tier["t"] == rank)["lines"]]


def _most(line):
    return max(float(number) for number in NUMBER.findall(line))


def _at_least(lines, own):
    """Lines with their values raised to the ones of the own lines of the same kind, or of a bare number."""
    found = []
    for line in lines:
        mine = next((each for each in own if NUMBER.fullmatch(each) or _shape(each) == _shape(line)), "")
        values = iter(NUMBER.findall(mine))
        found.append(NUMBER.sub(lambda match: max(match[0], next(values, match[0]), key=float), line))
    return found


def _resists(lines):
    """Counter {resistance: how much of it the lines give}."""
    from poe2_blueprint_match import _amounts

    found = Counter()
    for line in lines:
        for key, amount in _amounts(line, line, "en"):
            if key in RESISTANCES:
                found[key] += amount.value or 0
    return found


def _goal_gear(base, wishes):
    lines = [line for wish in wishes for line in wish.english.split("\n")]
    text = "\n".join(["Rarity: Rare", "Upgrade", base, "Implicits: 0", *lines])
    return {"sourceName": "Upgrade", "base": base, "sourceText": text, "rarity": "rare"}


def _sum_lines(many):
    """The lines of equal modifiers as one, with the sum of their values."""
    found = []
    for lines in zip(*many):
        values = iter([sum(map(Decimal, each)) for each in zip(*map(NUMBER.findall, lines))])
        found.append(NUMBER.sub(lambda _match: f"{next(values):f}", lines[0]))
    return found


@lru_cache(maxsize=512)
def _trade_filters(base, line):
    """The filters the trade site has for a modifier."""
    from poe2_item_actions import market_trade_filters, trade_item

    try:
        return tuple(row for row in market_trade_filters(trade_item(_goal_gear(base, (Wish(line, line),))))
                     if row.id.partition(".")[0] == "explicit")
    except (AttributeError, KeyError, TypeError, ValueError):
        return ()


def _trade_stats(base, line):
    return frozenset(ident for row in _trade_filters(base, line) for ident in (row.id, *row.alternatives))


def _one_filter(base, line):
    """Whether the trade site asks for a modifier with exactly one filter. All attributes, for one, have several, which
    cannot be counted together with others."""
    rows = _trade_filters(base, line)
    return "\n" not in line and len(rows) == 1 and not rows[0].alternatives


def search_link(upgrade, league, app=None):
    """The trade site's search for an Upgrade, only for the player's click: every item of the class (armour with the same
    defences) with the wished modifiers, wearable at the character's level. "" when it cannot be searched."""
    from poe2_blueprint_data import trade_link
    from poe2_item_actions import (market_archetype, market_search_payload, market_trade_filters, market_trade_url,
                                   trade_item)
    from poe2_trade_site import trade_site_url

    if upgrade.goal is not None:
        return trade_link(upgrade.goal, league, app)
    if upgrade.gear is None:
        return ""
    try:
        listing = trade_item(upgrade.gear)
        rows = [row for row in market_trade_filters(listing) if row.id.partition(".")[0] == "explicit"]
        if not rows and upgrade.wishes:
            return ""
        bounds = {row.id: (_least(row.text), None) for row in rows}
        payload = market_search_payload(listing, set(bounds), status="securable", bounds=bounds, rarity="nonunique",
                                        base=upgrade.gear["base"] if upgrade.exact else market_archetype(listing) or "",
                                        required_level=(None, upgrade.level) if upgrade.level else None)
        shapes = {_shape(line) for wish in upgrade.loose for line in wish.english.split("\n")}
        idents = {row.id for row in rows if _shape(row.text) in shapes}
        must = payload["query"]["stats"][0]["filters"]
        loose = [row for row in must if row["id"] in idents]
        if len(loose) >= 2:
            must[:] = [row for row in must if row not in loose]
            payload["query"]["stats"].append({"type": "count", "value": {"min": len(loose) - 1}, "filters": loose})
        return trade_site_url(market_trade_url(league, payload), app)
    except (AttributeError, KeyError, TypeError, ValueError):
        logging.info("Keine Suche für %s", upgrade.slot, exc_info=True)
        return ""


def _least(text):
    """The value a line is searched with: its number, the middle of "Adds 5 to 8"."""
    numbers = [float(number) for number in re.findall(r"\d+(?:\.\d+)?", text)]
    if not numbers:
        return None
    value = sum(numbers) / len(numbers)
    return int(value) if value.is_integer() else round(value, 2)
