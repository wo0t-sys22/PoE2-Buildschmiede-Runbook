"""What a player new to PoE 2 finds in the HUD's search (Fabi, 22.12.2026, L304, draft C of
Doku/Entwurf-Einsteiger-Modus: "wenig sehen, aber doch alles finden"): the things to do with the words people type for
them, and the pages of the options. Plain data without Tk; the pages are in poe2_beginner_view."""

from typing import NamedTuple

from poe2_experience import EXTRAS
from poe2_key_search import HOTKEY_NAMES, hotkey_query
from poe2_overlay_lookup import AFFIX_TIPS, CATEGORIES, SHORTCUT_TOPICS, asks_for_game_keys
from poe2_settings_catalog import G, OPTIONS, PAGES, TILES as OPTION_TILES, fold


class Action(NamedTuple):
    names: tuple  # German, Hybrid, English, as everywhere in the Runbook
    note: tuple = ("", "", "")
    glyph: str = ""
    words: str = ""  # what else it is found by, in both languages; words before a bar count like its names
    art: str = ""  # a picture of the Runbook or the English name of a currency, "" for the sign


ACTIONS = {
    "area": Action(("Wo muss ich hin?", "Wo muss ich hin?", "Where do I go?"),
                   ("Dein nächster Schritt", "Dein nächster Schritt", "Your next step"), "quest",
                   "gebiet gebiete karte weg route aufgabe aufgaben quest ziel schritt kampagne akt wohin area zone way "
                   "route objective step campaign act"),
    "builds": Action(("Builds", "Builds", "Builds"),
                     ("Passend zu deiner Klasse", "Passend zu deiner Klasse", "Made for your class"), "build",
                     "build klasse klassen skillung guide guides leveln charakter welcher class classes character "
                     "levelling leveling"),
    "import": Action(("Eigenen Build einfügen", "Eigenen Build einfügen", "Add your own build"),
                     ("Link, Code oder Datei", "Link, Code oder Datei", "Link, code or file"), "import",
                     "build eigener eigenes own import importieren einfuegen laden hinzufuegen link code datei pob path of building "
                     "blueprint schmiedeplan paste load file"),
    "bosses": Action(("Bosse", "Bosse", "Bosses"),
                     ("So besiegst du sie", "So besiegst du sie", "How to beat them"), "boss",
                     "boss bossguide endgegner gegner kampf besiegen fight beat enemy guide"),
    "skills": Action(("Fertigkeiten", "Skills", "Skills"),
                     ("Alle Gemmen zum Nachschlagen", "Alle Gems zum Nachschlagen", "Every gem to look up"), "gem",
                     "skill fertigkeit gemme gemmen gem gems zauber angriff support spell attack"),
    "items": Action(("Gegenstände", "Items", "Items"),
                    ("Waffen, Rüstung und Einzigartige", "Waffen, Armour und Uniques", "Weapons, armour and uniques"),
                    "inventory", "item gegenstand ausruestung waffe waffen ruestung gear unique uniques einzigartig "
                    "weapon weapons armour armor equipment beute loot"),
    "endgame": Action(("Endgame", "Endgame", "Endgame"),
                      ("Atlas und Maps nach der Kampagne", "Atlas und Maps nach der Kampagne",
                       "The Atlas and maps after the campaign"), "endgame",
                      "atlas karten maps map wegstein wegsteine waystone waystones tafel tafeln tablet tablets endspiel "
                      "nach der kampagne after the campaign"),
    "tools": Action(("Tools", "Tools", "Tools"),
                    ("Regex, Umskillen und Notizen", "Regex, Respec und Notizen", "Regex, respec and notes"), "tools",
                    "tool werkzeug werkzeuge regex umskillen respec notizen notes notiz"),
    "help": Action(("Hilfe", "Hilfe", "Help"),
                   ("Antworten für den Einstieg", "Antworten für den Einstieg", "Answers for getting started"), "faq",
                   "faq frage fragen hilft anfang anfaenger einsteiger neu erste schritte question questions beginner "
                   "new first steps start tutorial"),
    "hotkeys": Action(SHORTCUT_TOPICS["game"][0],
                      ("Alle Tasten von PoE 2", "Alle Tasten von PoE 2", "All the keys of PoE 2"), "keyboard",
                      " ".join(HOTKEY_NAMES)),
    "options": Action(("Optionen", "Optionen", "Settings"),
                      ("Größe, Tasten und Sprache", "Größe, Tasten und Sprache", "Size, keys and language"), "settings",
                      "option einstellung einstellungen setting options preferences"),
    "price": Action(("Preis eines Gegenstands", "Preis eines Items", "Price of an item"),
                    ("Im Spiel mit der Maus darauf zeigen", "Im Spiel mit der Maus darauf zeigen",
                     "Point at it in the game"), "market",
                    "wert worth value | preise kosten kostet verkaufen handel item pruefen preischeck price prices check cost "
                    "sell trade"),
    "valuable": Action(AFFIX_TIPS["itemGuide"], glyph="inventory",
                       words="wert preis preise verkaufen behalten beute drop loot gut affix affixe mods price prices "
                             "worth value sell keep good",
                       art="assets/items/346b59931aa94b10a9a0.webp"),
    "features": Action(("Mehr Funktionen", "Mehr Funktionen", "More features"),
                       ("Für alle, die das Spiel schon kennen", "Für alle, die das Spiel schon kennen",
                        "For those who know the game"), "detailed",
                       "funktion funktionsumfang stufe umfang profil erfahrung freischalten feature level profile "
                       "experience unlock advanced"),
}
# The eight tiles of "Alles auf einen Blick", in rows of four.
TILES = ("builds", "bosses", "skills", "items", "endgame", "tools", "help", "options")
# The order of the search's own hits where several fit equally well.
SEARCHED = ("price", "valuable", "builds", "import", "area", "bosses", "skills", "items", "endgame", "tools", "help",
            "features", "hotkeys", "options")
# What the price of an item is called where the player plays without trade: the check stays, the price is none.
CHECK_ITEM = Action(("Gegenstand prüfen", "Item prüfen", "Check an item"), ACTIONS["price"].note, "lookup")

_MORE = " mehr funktion funktionen ausgeschaltet einschalten more feature features turned off turn on"
# The functions that start switched off (poe2_experience.EXTRAS).
SWITCHED = {
    "market": Action(CATEGORIES["market"],
                     ("Alle Preise in einer Liste", "Alle Preise in einer Liste", "All prices in one list"), "market",
                     "markt marktpreis preis preise waehrung waehrungen kurs kurse tauschen handel orb orbs market "
                     "price prices currency exchange trade" + _MORE),
    "crafting": Action(("Crafting-Werkbank", "Crafting-Werkbank", "Crafting workbench"),
                       ("Macht deine Ausrüstung besser", "Macht dein Gear besser", "Makes your gear better"), "tools",
                       "craften craft crafting helfer helper bench herstellen verbessern aufwerten affix affixe mods "
                       "modifier ausruestung gear upgrade improve" + _MORE, "assets/items/e2f189d0e424fd6bc51b.webp"),
    "endgame": Action(CATEGORIES["atlas"], ACTIONS["endgame"].note, "endgame"),  # the tab of the options
}
assert set(EXTRAS) <= set(SWITCHED)

# Words of a question that name nothing: "Was ist das wert?" looks for "wert".
_STOP = frozenset("""was ist sind das der die den dem ein eine einen eines einem mein meine meinen welcher welche welches
    passt wie wo wohin kann ich du mir mich muss hin finde suche zeig zeige bitte und oder zu zum zur im in am an auf fuer
    von mit es gibt what is are the a an my which fits me how where do does can i you go find show please and or to of for
    with on at""".split())


def search_words(query):
    """The words of a query that say what is meant; all of them where a whole question is made of the other ones."""
    words = fold(query).split()
    return [word for word in words if word not in _STOP] or (words if len(words) > 1 else [])


def _score(words, *haystacks, begins=2):
    """How well every word fits: 0 for a whole word of the first text, more for a beginning or a later text, None
    where a word fits nowhere. An ending more or less ("Build", "Builds") is the same word; begins: the letters a word
    needs to count as the beginning of a longer one."""
    total = 0
    for word in words:
        best = None
        for place, hay in enumerate(haystacks):
            rest = min((len(part) - len(word) for part in hay if part.startswith(word)), default=None)
            if rest is None or rest > 0 and len(word) < begins:
                continue
            found = 2 * place + (rest > 0 if len(word) < 4 else rest > 2)
            best = found if best is None else min(best, found)
        if best is None:
            return None
        total += best
    return total


def _ranked(query, table, order):
    words = search_words(query)
    if not words or max(map(len, words)) < 2:
        return []
    hits = []
    for place, key in enumerate(order):
        action = table[key]
        names, _, words_too = action.words.rpartition("|")
        score = _score(words, fold(" ".join((*action.names, names))).split(), fold(words_too).split())
        if score is not None:
            # Of two that fit alike the shorter name says it better: "Items" before "Preis eines Items".
            hits.append((score, len(action.names[1].split()), place, key))
    return [hit[-1] for hit in sorted(hits)]


def find_actions(query, limit=4):
    """The keys of ACTIONS a query means, the best first."""
    found = _ranked(query, ACTIONS, SEARCHED)
    asked = hotkey_query(query)
    if asks_for_game_keys(query) and not (asked and asked.change):  # to change them leads to the options
        found = ["hotkeys", *(key for key in found if key != "hotkeys")]
    return found[:limit]


def find_switched(query, names=EXTRAS):
    """The functions of SWITCHED a query means."""
    return _ranked(query, SWITCHED, names)


def find_option_pages(query, shows=lambda option: True, limit=2, loose=True):
    """[(page, names)] of the options a query means: a page by its own name (names is None), else by a group or a row
    on it, whose names come along. loose: what only a row's search words name counts where nothing else does. shows:
    whether this profile has a row."""
    words = search_words(query)
    if not words or max(map(len, words)) < 2:
        return []
    found = {}

    def offer(page, *hit):
        if hit[1] is not None and (page not in found or hit[:4] < found[page][:4]):
            found[page] = hit

    opened = set()
    for place, (page, row) in enumerate(PAGES.items()):
        # A tile's name leads to its first page.
        for names in (row.name, *(() if row.tile in opened else (OPTION_TILES[row.tile][0],))):
            text = fold(" ".join(names)).split()
            offer(page, 0, _score(words, text), len(text), place, None)
        opened.add(row.tile)
    for place, option in enumerate(OPTIONS):
        if not shows(option):
            continue
        for names in (G[option.group][:2], option.label):
            text = fold(names[0]).split()  # of two that fit alike the shorter says it better
            offer(option.page, 1, _score(words, [*text, *fold(names[1]).split()]), len(text), place, names)
        if loose:
            offer(option.page, 2, _score(words, fold(option.words).split(), begins=4), 0, place, option.label)
    hits = sorted(found.items(), key=lambda hit: hit[1][:4])
    return [(page, hit[4]) for page, hit in hits if hit[0] == hits[0][1][0]][:limit]
