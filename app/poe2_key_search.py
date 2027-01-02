"""The names players type for the keys of the game: "Hotkeys", "Tastenbelegung", "in-game keybinds", "strg klick" ...

Fabi (31.12.2026): the list of the game's keys has to come up under every name, in every search. Plain data without Tk,
for the HUD's search (poe2_overlay_lookup), the one of beginners (poe2_beginner) and the options' (poe2_settings_catalog).
"""

import re
import unicodedata
from typing import NamedTuple

# What the list is found by while a word is still being typed or has a typo; hotkey_query knows whole words.
HOTKEY_NAMES = ("Hotkeys", "Ingame Hotkeys", "Tasten", "Tastenbelegung", "Tastenkürzel", "Tastaturkürzel",
                "Tastaturbelegung", "Tastenkombinationen", "Tastenbefehle", "Spieltasten", "Standardtasten",
                "Schnelltasten", "Funktionstasten", "Kurzbefehle", "Kürzel", "Kurzwahl", "Steuerung", "Spielsteuerung",
                "Spielbedienung", "Belegung", "Mausbelegung", "Mausklick", "Kommandos", "Shortcuts", "Keyboard shortcuts",
                "Keybinds", "Key bindings", "Keybindings", "Keymap", "Key commands", "Controls", "Cheat sheet")
# Compounds count as well: "Spieltasten", "Tastenbelegungen", "Runbooktasten".
_SURE = re.compile(r"(?:ingame|game|spiel|standard|default|poe2?|runbook|hud)*(?:hot ?keys?|short ?(?:cuts?|keys?)|"
                   r"key ?(?:bind(?:ing)?s?|map(?:ping)?s?|boards?|commands?|layouts?)|tasten|tastatur|kurzbefehle?|"
                   r"kurztasten?|kurzwahl)\w*|(?:schnell|funktions?|direkt)tasten?|"
                   r"(?:maus|spiel|standard)(?:belegung(?:en)?|steuerung)|controlschemes?")
# Words with other meanings too, "Taste for Blood": they ask for the keys alone or beside something a key does.
_LOOSE = re.compile(r"tasten?|keys?|binds?|bindings?|controls|steuerung|belegung(?:en)?|maus|mouse|(?:maus|mouse)?"
                    r"(?:klick(?:s|en|e|t)?|clicks?)|maustasten?|mousebuttons?|(?:links|rechts)klick|ku?e?rzel|befehle|"
                    r"kommandos|commands|cheatsheets?|spickzettel")
_CLICK = re.compile(r"(?:links|rechts|maus|mouse)?(?:klick(?:s|en|e|t)?|clicks?)")
_PAIRS = re.compile(r"\b(?:(?:hot|short|key) (?:keys?|cuts?|bind(?:ing)?s?|map(?:ping)?s?|boards?|commands?|layouts?)|"
                    r"control schemes?|cheat sheets?|mouse buttons?|space bar)\b")
_NAMED_KEY = re.compile(r"\b(umschalt|shift|strg|ctrl|alt|tab|enter|esc|pfeil)taste")  # "Umschalttaste"
_GAME = re.compile(r"\b(?:poe|path of exile) ?2?\b")
_OWN = re.compile(r"(?:runbook|buildschmiede|hud|overlay)s?|(?:runbook|hud)\w*tasten?")
# Who changes keys wants the options: the game's cannot be changed in the Runbook.
_CHANGE = frozenset("""andern aendern andere aendere change changing umbelegen belegen einstellen einstellung einstellungen
    settings optionen options anpassen edit rebind remap umstellen""".split())
_SAY_NOTHING = _CHANGE | frozenset("""ingame in game im spiel spiels spiele the of des der die das den dem und and or oder
    fur fuer for mit with von welche welcher welches welchen which what was wie how sind are is ist gibt es there my meine
    mein alle all liste list ubersicht uebersicht overview standard default nutzen use verwenden zeigen show anzeigen finde
    find wo where pc ich i do to zu zum zur on auf bei beim an kurzel kuerzel kombination kombinationen kombi kombis befehl
    ein eine einen einem einer a does machen macht mache man kann kannst konnen koennen you can should muss soll mir me
    offnen oeffnen offne oeffne offnet oeffnet open opens drucken druecken drucke druecke press aus bitte please funktion
    funktionen bedeutet mean means""".split())
_SAME = {"umschalt": "shift", "umsch": "shift", "control": "ctrl", "escape": "esc", "return": "enter"}


class KeyQuery(NamedTuple):
    topic: tuple  # what the key does or is, "stash" of "hotkey stash"
    sure: bool  # False: a word with other meanings, whether keys are meant shows in what the topic finds among them
    own: bool = False  # the Runbook's own keys
    change: bool = False  # to set them


def _fold(text):
    text = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(re.findall(r"[^\W_]+", "".join(char for char in text if not unicodedata.combining(char))))


def _words(query):
    text = _NAMED_KEY.sub(r"\1 taste", _GAME.sub(" ", _fold(query)))
    return _PAIRS.sub(lambda pair: pair[0].replace(" ", ""), text).split()


# The single words of the names, for one that is not finished or has a typo.
KEY_WORDS = {word: bool(_SURE.fullmatch(word)) for name in (*HOTKEY_NAMES, "Hotkey", "Shortcut", "Keybind", "Taste",
                                                            "Tastenkuerzel", "Tastatur", "Tastenkombination", "Keyboard")
             for word in _words(name) if _SURE.fullmatch(word) or _LOOSE.fullmatch(word)}


def hotkey_query(query):
    """What a search for hotkeys asks for, None for any other search."""
    if re.search(r"[#!]\w", query):
        return None  # a filter of the Lexicon
    words = _words(query)
    rest = [word for word in words if not _OWN.fullmatch(word)]
    own, sure = len(rest) < len(words), any(map(_SURE.fullmatch, words))
    if not sure and not any(map(_LOOSE.fullmatch, words)):
        return None
    topic = [word for word in rest if word not in _SAY_NOTHING]
    pressed = [word for word in topic if word in ("strg", "ctrl", "control", "alt", "shift", "umschalt")]
    # "strg klick" names keys: there the click is one of the words to look for.
    topic = tuple(_SAME.get(word, "klick" if _CLICK.fullmatch(word) and word.startswith("klick") else word)
                  for word in topic if not _SURE.fullmatch(word)
                  and (not _LOOSE.fullmatch(word) or pressed and _CLICK.fullmatch(word)))
    if topic and not sure and (begun := unfinished_hotkey_query(query)):
        return begun  # "key bindi"
    return KeyQuery(topic, sure, own, not _CHANGE.isdisjoint(words))


def unfinished_hotkey_query(query, least=4):
    """The same while its last word is still being typed: "hotk", "poe2 hotke", "welche tast", "key bindi"."""
    if re.search(r"[#!]\w", query) or not (words := _words(query)):
        return None
    *before, last = words
    if before[-1:] == ["key"]:
        before, last = before[:-1], "key" + last
    begun = [sure for word, sure in KEY_WORDS.items() if len(last) >= least and word.startswith(last)]
    if not begun or any(word not in _SAY_NOTHING for word in before):
        return None
    return KeyQuery((), all(begun))


def question_topic(query):
    """The words of a search that say something: "stapel", "teile" of "wie teile ich einen Stapel?"."""
    if re.search(r"[#!]\w", query):
        return ()
    return tuple(_SAME.get(word, word) for word in _words(query) if word not in _SAY_NOTHING)


def _stem(word):
    """One form for "teile", "teilen", "teilt" and "wechsle", "wechseln", "items", "item"."""
    return re.sub(r"e([lr])$", r"\1", re.sub(r"(?:en|es|et|e|n|s|t)$", "", word)) if len(word) > 3 else word


def topic_fits(topic, words, whole=False):
    """Whether a key has every word of the topic among its own: whole or in another form, else also as a beginning or in
    a compound."""
    stems = set(map(_stem, words))

    def fits(word):
        return _stem(word) in stems or not whole and word != "link" and any(  # "link item" means no "Linksklick"
            word == other or len(word) > 2 and other.startswith(word) or len(word) > 3 and (
                word in other or len(other) > 3 and word.startswith(other) and len(word) - len(other) < 3)
            for other in words)

    return all(fits(word) or fits(re.sub(r"([aou])e", r"\1", word)) for word in topic)
