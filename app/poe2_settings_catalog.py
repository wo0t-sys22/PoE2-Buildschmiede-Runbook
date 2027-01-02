"""Where every option of the Runbook lives (Fabi's draft of 24.12.2026, L337: "Ja, so bauen").

Eight tiles (TILES) on the start page, behind each its topics (PAGES), a handful of rows on each: Fabi found long pages
far too much at once (20.12.2026), and a player new to PoE 2 shall see little and still find everything (22.12.2026).
Each option names its group, the words the search finds it by, the preferences it stores and where it stood in the
options before the rebuild. Plain data without Tk: the dialog (poe2_settings_dialog) builds its rows from here, the
tests check the search and that no option got lost.
"""

from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

from poe2_earlier_runs import EARLIER_RUNS, STAYS
from poe2_hotkeys import (BUBBLE_ACTION, HIDEOUT_ACTION, HUD_HOTKEYS, ITEM_CHECK_ACTION, ITEM_FILTER_ACTION,
                          OWN_BOOK_KEY, RUNESHAPE_ACTION, SEARCH_FOCUS_ACTION)
from poe2_hud_stream import TRADE_PREF
from poe2_key_search import HOTKEY_NAMES, hotkey_query, unfinished_hotkey_query
from poe2_language import ui_text
from poe2_overlay_base import GUIDE_SECTIONS, HUD_QUICK, HUD_TABS, SEARCH_BAR_SECTIONS
from poe2_overlay_lookup import asks_for_game_keys

# The start page's tiles (Fabi, 24.12.2026: "Ja, so bauen" to the draft over the full width). Each opens its topics.
TILES = {
    "price": (("Preis-Check", "Price check"), "currency"),
    "campaign": (("Kampagne", "Campaign"), "quest"),
    "endgame": (("Endgame", "Endgame"), "endgame"),
    "build": (("Dein Build", "Your build"), "build"),
    "look": (("Aussehen", "Appearance"), "ritual"),
    "no_hud": (("Ohne HUD", "No HUD"), "eye_off"),
    "keys": (("Tasten", "Keys"), "keyboard"),
    "start": (("Start & Stream", "Start & stream"), "home"),
}


class Page(NamedTuple):
    """A topic: one page of rows. `lead` says in a sentence what it holds (shown while the mouse is on its button)."""
    tile: str
    icon: str
    name: tuple
    lead: tuple
    options: tuple
    key: str = ""

    @property
    def path(self):
        """"Aussehen › Größe"; a tile with a single topic names itself once."""
        tile = TILES[self.tile][0]
        return tile if self.name == tile else tuple(f"{first} › {name}" for first, name in zip(tile, self.name))


_PAGES = (
    Page("price", "currency", ("Das Wichtigste", "The essentials"),
         ("Wie der Preis-Check aussieht und welche Taste ihn öffnet.",
          "What the price check looks like and which key opens it."),
         ("price_view", f"key:{ITEM_CHECK_ACTION}", OWN_BOOK_KEY, f"key:{RUNESHAPE_ACTION}", "all_mods",
          "ssf_mode"), "handeln"),
    Page("price", "lookup", ("Suche und Preise", "Search and prices"),
         ("Wie gesucht wird und wie Preise erscheinen.", "How it searches and how prices show."),
         ("price_style", "price_first", "exact_searches", "trade_site", "close_on_leave"), "suche"),
    Page("price", "keyboard", ("Weitere Tasten", "More keys"),
         ("Runenbuch, Markt und Itemfilter.", "Runeshape book, market and item filter."),
         ("runeshape_names", "key:14", f"key:{ITEM_FILTER_ACTION}"), "preistasten"),
    Page("campaign", "quest", ("Ansicht", "View"),
         ("Wie das Runbook ein Gebiet zeigt.", "How Runbook shows an area."), ("mode",), "kampagne"),
    Page("campaign", "detailed", ("Gebietsabschnitte", "Area sections"),
         ("Gilt für alle Ansichten. Intelligent und Intelligent (Modern) zeigen den aktuellen Schritt, solange "
          "Orientierung oder Aufgaben eingeblendet sind.",
          "Applies to every view. Intelligent and Intelligent (Modern) show the current step while Layout or "
          "Quests are visible."),
         (*(f"section:{name}" for name in GUIDE_SECTIONS), "section_presets"), "abschnitte"),
    Page("campaign", "checklist", ("Checkliste", "Checklist"),
         ("Aufgaben abhaken und die Checkliste neu beginnen.", "Tick off tasks and start the checklist over."),
         ("checklist", "checklist_detail", "checklist_fold", "checklist_hide", "checklist_run",
          "checklist_runs"), "checkliste"),
    Page("campaign", "boss", ("Bosse und Level", "Bosses and level"),
         ("Boss-Guide, Level, XP-Ausbeute und Speedrun-Timer.", "Boss guide, level, XP efficiency and speedrun timer."),
         ("auto_boss", "key:7", "level", "timer", "timer_view", "key:5", "key:6"), "bosse"),
    Page("campaign", "book", ("Tipps und Buch", "Tips and book"),
         ("Hinweise, Kampagnenbuch und Zweitcharakter.", "Tips, campaign book and second character."),
         ("context_tips", "campaign_book", "late_acts", "second_character"), "hinweise"),
    Page("endgame", "endgame", TILES["endgame"][0],
         ("Atlas, Maps und der Brunnen der Seelen.", "Atlas, maps and the Well of Souls."),
         ("map_visibility", "map_tips", "hideout_start", "well", "hidden_tips", "key:15", f"key:{HIDEOUT_ACTION}"),
         "endgame"),
    Page("build", "build", TILES["build"][0],
         ("Deinen Build auswählen, einfügen und schließen.", "Choose, paste and close your build."),
         ("build_open", "build_import", "tab:build", "key:16", "build_help"), "builds"),
    Page("look", "modifier", ("Größe", "Size"), ("Wie groß das Runbook ist.", "How large Runbook is."),
         ("zoom", "text_size", "width", "height", "transparency", "screen"), "groesse"),
    Page("look", "ritual", ("Design", "Design"), ("Farben und Schrift.", "Colours and typeface."),
         ("theme", "font", "card_background", "card_accents", "vivid"), "design"),
    Page("look", "eye", ("Lesbarkeit", "Readability"),
         ("Farben unterscheiden und Hintergründe decken.", "Tell colours apart and make backgrounds opaque."),
         ("red_green", "solid_background", "menu_background", "see_through"), "lesbarkeit"),
    Page("look", "detailed", ("Anordnung", "Layout"),
         ("Wo das Runbook im Spiel sitzt.", "Where Runbook sits in the game."),
         ("layout", "bar_edge", "page_height", "icon_labels"), "anordnung"),
    Page("look", "settings", ("Reiter und Knöpfe", "Tabs and buttons"),
         ("Was oben und unten in der Spielansicht steht.", "What stands at the top and bottom of the in-game view."),
         (*(f"tab:{key}" for key in HUD_TABS if key != "build"), "favorites", "quick",
          *(f"quick:{key}" for key in HUD_QUICK)), "reiter"),
    Page("look", "lookup", ("Suchleisten", "Search bars"),
         ("Auf welchen Seiten oben eine Suche steht.", "Which pages have a search at the top."),
         tuple(f"search_bar:{key}" for key in SEARCH_BAR_SECTIONS), "suchleisten"),
    Page("look", "eye_off", ("Im Spiel", "In game"),
         ("Wann das Runbook einklappt, verschwindet oder Klicks durchlässt.",
          "When Runbook collapses, hides or lets clicks through."),
         ("key:1", "collapse_hubs", "hide_hubs", "overlays_follow_game", "mouse_passthrough"), "im_spiel"),
    Page("no_hud", "eye_off", TILES["no_hud"][0],
         ("Das HUD verstecken und nur mit Tasten arbeiten.", "Hide the HUD and work with keys only."),
         ("price_only",), "ohne_hud"),
    Page("keys", "currency", ("Funktionen", "Features"),
         ("Die Tasten der Funktionen. Feld anklicken und Taste drücken, Rücktaste = aus.",
          "The keys of the features. Click a field and press the key, Backspace = off."), (), "tasten"),
    Page("keys", "eye_off", ("HUD ein und aus", "HUD on and off"),
         ("Das HUD zeigen, verschieben und beenden.", "Show, move and close the HUD."),
         ("hotkeys_follow_game", "key:9", f"key:{BUBBLE_ACTION}", "key:2", "key:12", "key:4", "key:3"), "hud_tasten"),
    Page("keys", "external", ("Schnell öffnen", "Open quickly"),
         ("Seiten des Runbooks mit einer Taste öffnen.", "Open pages of Runbook with a key."),
         ("key:8", "key:10", f"key:{SEARCH_FOCUS_ACTION}", "key:17", "key:11", "key:18", "game_keys"), "oeffnen"),
    Page("start", "home", ("Allgemein", "General"),
         ("Funktionsumfang, Sprache und die Verbindung zum Spiel.",
          "Feature profile, language and the connection to the game."),
         ("language", "experience", "client_log", "game_settings"), "start"),
    Page("start", "refresh", ("Beim Start", "At startup"),
         ("Ob beim Start die Einrichtung und das Tutorial erscheinen.",
          "Whether setup and the tutorial appear when Runbook starts."),
         ("welcome", "tutorial", "open_now", "app_menu"), "beim_start"),
    Page("start", "external", ("Website und Stream", "Website and stream"),
         ("Inhalte von buildschmiede.de, Clips und OBS.", "Content from buildschmiede.de, clips and OBS."),
         ("obs", "stream_trade", "website", "tooltips", "website_status", "clips", "clips_staging"), "streamen"),
)
PAGES = {page.key: page for page in _PAGES}
# The pages by the names other parts of the Runbook show: "Optionen › Aussehen › Größe", the HUD's search.
SETTINGS_TABS = {key: page.path for key, page in PAGES.items()}
_PLACES = {ident: page.key for page in _PAGES for ident in page.options}
# The start page with the tiles: no topic, the place the options open on without a request.
HOME = "home"
# Page keys before the rebuilds: callers such as the HUD search's "Optionen › Design" keep landing on the right page.
OLD_PAGES = {"general": "start", "price": "handeln", "hud": "anordnung", "design": "design", "hotkeys": "tasten",
             "campaign": "kampagne", "website": "streamen", "leveln": "kampagne", "aussehen": "groesse",
             "level": "bosse"}
OLD_PAGE_NAMES = {"general": "Allgemein", "price": "Preis-Check", "hud": "Spielansicht", "design": "Design",
                  "hotkeys": "Tastenkürzel", "campaign": "Spiel", "website": "Website & Clips", "leveln": "Leveln",
                  "aussehen": "Aussehen", "level": "Level & Speedrun"}

# What belongs together, (German, English): names the search knows beside the pages.
G = {
    "build_tab": ("Sichtbarkeit", "Visibility"),
    "build_open": ("Dein Build", "Your build"),
    "build_import": ("Build einfügen", "Paste a build"),
    "build_help": ("Kurz erklärt", "In short"),
    "build_more": ("Mehr zum Build", "More for your build"),
    "campaign": ("Kampagne", "Campaign"),
    "sections": ("Gebietsabschnitte", "Area sections"),
    "checklist": ("Checkliste", "Checklist"),
    "bosses": ("Bosse", "Bosses"),
    "level": ("Level & Speedrun", "Level & speedrun"),
    "atlas": ("Atlas & Maps", "Atlas & maps"),
    "well": ("Brunnen der Seelen", "Well of Souls"),
    "runbook_key": ("Runbook-Taste", "Runbook key"),
    "price": ("Preis-Check", "Price check"),
    "filter": ("Itemfilter", "Item filter"),
    "no_hud": ("Ohne HUD spielen", "Play without the HUD"),
    "website": ("Inhalte von buildschmiede.de", "Content from buildschmiede.de"),
    "clips": ("Boss-Clips", "Boss clips"),
    "obs": ("Stream (OBS)", "Stream (OBS)"),
    "design": ("Design", "Design"),
    "size": ("Größe", "Size"),
    "colors": ("Farben", "Colours"),
    "place": ("Wo das Runbook sitzt", "Where Runbook sits"),
    "controls": ("Bedienelemente", "Controls"),
    "tabs": ("Reiter der Spielansicht", "In-game tabs"),
    "search_bars": ("Suchleiste pro Seite", "Search bar by page"),
    "collapse": ("Einklappen", "Collapse"),
    "keys": ("Runbook", "Runbook"),
    "profile": ("Funktionsumfang & Sprache", "Feature profile & language"),
    "startup": ("Beim Start", "Startup"),
    "game": ("Verbindung zum Spiel", "Connection to the game"),
}


def section_name(name, language):
    """A part of the area guide as the guide itself heads it: in German "Orientierung", which Hybrid calls "Layout"."""
    if name != "Quest":
        return ui_text(name, language)
    return {"de": "Aufgaben und Aufgabenbelohnungen", "hybrid": "Quests und Questbelohnungen",
            "en": "Quests and quest rewards"}[language]


class Option(NamedTuple):
    """One row of the options, on the page that lists it (Page.options). kind: switch, segments, choice, slider, key,
    button, buttons, layout, price_view, mode, status, clips, level, goto, obs, screen, build_open, build_import,
    build_help. `prefs` are the stored keys, `old` the old place (page key, German group), `needs` what must hold for
    the row to show at all. What greys a row out while another option takes its effect: poe2_settings_rules."""
    id: str
    page: str
    group: str
    label: tuple
    kind: str
    tip: tuple = ()
    words: str = ""
    prefs: tuple = ()
    old: tuple = ()
    needs: tuple = ()
    action: int | None = None


def _o(ident, group, label, kind, **fields):
    return Option(ident, _PLACES[ident], group, label, kind, **fields)


_KEY_GROUPS = {
    1: "collapse",  # in place of the HUD that watched for open panels by itself
    7: "bosses", 5: "level", 6: "level", 16: "build_more", 15: "atlas", HIDEOUT_ACTION: "atlas",
    RUNESHAPE_ACTION: "runbook_key", ITEM_CHECK_ACTION: "runbook_key", 14: "price", ITEM_FILTER_ACTION: "filter",
}
# What the Runbook key does, in one sentence under its name (Fabi, 27.12.2026: "eine Taste für alle Funktionen", then
# the functions), and what the two keys do where the price check has its own (poe2_hotkeys.OWN_BOOK_KEY).
RUNBOOK_KEY_HELP = ("Eine Taste für alles: Preis-Check, Runenbuch, Brunnen der Seelen, Ritual und Truhe.",
                    "One key for all: price check, Runeshape book, Well of Souls, Ritual and stash tab.")
# Both in one row: shorter, so it keeps to a line beside the two fields.
BOTH_KEYS_HELP = ("Beide für alles: Preis-Check, Runenbuch, Brunnen, Ritual, Truhe.",
                  "Both do it all: price check, Runeshape book, Well of Souls, Ritual, stash.")
SECOND_KEY_TIP = ("Die zweite Taste macht dasselbe, × nimmt sie weg.", "The second key does the same, × takes it away.")
SECOND_KEY_HELP = ("Macht dasselbe wie die Runbook-Taste.", "Does the same as the Runbook key.")
ITEM_KEY_HELP = ("Zeigt nur den Preis vom Item unter der Maus.", "Only shows the price of the item under the mouse.")
BOOK_KEY_HELP = ("Liest, was offen ist: Runenbuch, Brunnen der Seelen, Ritual oder Truhe.",
                 "Reads what is open: Runeshape book, Well of Souls, Ritual or stash tab.")
# The names of the two keys, first where one does everything, then where each has its own part. The second one's is not
# "Runenbuch" (Fabi, 27.12.2026): it reads more than that, and the word is too close to Runbook.
RUNBOOK_KEY_NAMES = {ITEM_CHECK_ACTION: (("Runbook-Taste", "Runbook key"), ("Preis-Check", "Price check")),
                     RUNESHAPE_ACTION: (("Zweite Taste", "Second key"), ("Buch, Ritual, Truhe", "Book, Ritual, stash"))}
# "Ohne HUD": the keys that matter while the HUD is hidden and what each does then, checked in poll_hotkeys. They live
# on their own pages, here stands a second field of each.
NO_HUD_KEYS = {
    1: ("Holt das HUD dazu und blendet es wieder aus.", "Brings the HUD in and hides it again."),
    # What stands under these two follows how they are set (poe2_settings_dialog.key_note).
    ITEM_CHECK_ACTION: RUNBOOK_KEY_HELP, RUNESHAPE_ACTION: SECOND_KEY_HELP,
    SEARCH_FOCUS_ACTION: ("Holt das HUD mit der Suche dazu.", "Brings the HUD in with the search."),
    8: ("Öffnet dieses Fenster, auch bei verstecktem HUD.", "Opens this window, even while the HUD is hidden."),
    3: ("Schließt das Runbook ganz.", "Closes Runbook completely."),
}
# What the signs at the Ritual window's items mean (poe2_ritual_value_ui).
RITUAL_SIGNS = ("Im Ritual stehen die Preise direkt an den Items. „–“ heißt: kein Marktpreis. „?“: nicht sicher erkannt. "
                "„2–10“: Zwei Items sehen gleich aus, der Preis liegt dazwischen. „8?“: Eines von beiden hat keinen "
                "Marktpreis.",
                "In the Ritual the prices stand at the items. “–” means no market price. “?”: not recognised for sure. "
                "“2–10”: two items look the same, the price lies between. “8?”: one of the two has no market price.")
KEY_TIPS = {
    HIDEOUT_ACTION: ("/hideout bei geschlossenem Spielchat verwenden. Eingabe öffnet den Chat.",
                     "Use /hideout with the chat closed and Enter assigned to open it."),
    1: ("Blendet das Runbook aus und wieder ein, etwa vor dem Inventar oder einem Boss. Unter Windows gehen auch "
        "Controller-Knöpfe: Feld anklicken und zum Beispiel LB+A drücken (PlayStation: L1+Kreuz).",
        "Hides Runbook and shows it again, for example before the inventory or a boss. On Windows controller buttons "
        "work too: click the field and press for example LB+A (PlayStation: L1+Cross)."),
    ITEM_CHECK_ACTION: tuple(f"{first} {signs}" for first, signs in zip((
        "Liegt die Maus auf einem Item, öffnet sich der Preis-Check. Sonst liest die Taste, was offen ist. Für den Wert "
        "vom Truhenfach also neben die Items zeigen.",
        "With the mouse on an item the price check opens. Else the key reads what is open. For the value of a stash "
        "tab point beside its items."), RITUAL_SIGNS)),
}
# On "Dein Build" an empty field stands alone, not among other keys: the name says what belongs into it. The others are
# shorter than their names in poe2_hotkeys, which messages use.
KEY_LABELS = {16: ("Taste: Build öffnen", "Key: open build"),
              ITEM_CHECK_ACTION: RUNBOOK_KEY_NAMES[ITEM_CHECK_ACTION][0],
              RUNESHAPE_ACTION: RUNBOOK_KEY_NAMES[RUNESHAPE_ACTION][0],
              ITEM_FILTER_ACTION: ("Itemfilter", "Item filter"),
              HIDEOUT_ACTION: ("Zum Versteck reisen", "Travel to hideout")}
# The features' keys on "Tasten", in the order of their use; "Ohne HUD" shows NO_HUD_KEYS.
FEATURE_KEYS = (ITEM_CHECK_ACTION, RUNESHAPE_ACTION, ITEM_FILTER_ACTION, 14, 15, 16, HIDEOUT_ACTION, 1, 7, 5, 6)
KEY_WORDS = {
    ITEM_CHECK_ACTION: "item prüfen check item preis check preischeck runenbuch-preise runenbuch runeshape brunnen "
                       "well of souls ritual truhe truhenfach stash tab stash-tab preise lesen alles alle funktionen "
                       "everything helfer helper hotkey taste ändern",
    RUNESHAPE_ACTION: "zweite runbook taste runenbuch brunnen well of souls ritual truhe truhenfach stash-tab "
                      "helfer helper hotkey ändern",
    ITEM_FILTER_ACTION: "filter itemfilter lootfilter loot filterblade browser",
    7: "boss zeit timer", 5: "timer speedrun", 6: "timer speedrun", 16: "build guide",
    15: "atlas", HIDEOUT_ACTION: "versteck hideout reisen", 14: "markt preise",
    1: "hud anzeigen verbergen ausblenden einklappen inventar inventory boss kampf stört verdeckt stash truhe "
       "controller gamepad playstation xbox", 2: "verschieben bearbeiten", 21: "suche",
    BUBBLE_ACTION: "icon minimieren",
    12: "maus klicks durchlassen", 18: "zweitmonitor", 11: "kompakt ausführlich",
}


def _key_options():
    for action, (label, _default) in HUD_HOTKEYS.items():
        yield _o(f"key:{action}", _KEY_GROUPS.get(action, "keys"),
                 KEY_LABELS.get(action) or (label, ui_text(label, "en")), "key",
                 tip=KEY_TIPS.get(action, ()),
                 words="taste hotkey kürzel shortcut keybind " + KEY_WORDS.get(action, ""), prefs=("hotkeys",),
                 old=("hotkeys", "Hotkeys"), action=action,
                 needs=("hideout_key",) if action == HIDEOUT_ACTION else ())


_PANEL_CHOICES = "sichtbar einklappen ausblenden"
# One switch in two places: on "Dein Build" under its full name, among the tabs on "Reiter und Knöpfe" as its tab.
MIRRORED = {"tab:build": ("Reiter Builds", "Builds tab")}


def _tab_option(key):
    de, en, _feature = HUD_TABS[key]
    # Every level may switch every tab (Fabi, 22.12.2026); poe2_experience.hud_tab_on names the defaults.
    fields = {"words": "reiter tab einblenden ausblenden", "prefs": ("hidden_hud_tabs", "shown_hud_tabs"),
              "old": ("hud", "Reiter der Spielansicht")}
    if key != "build":
        return _o(f"tab:{key}", "tabs", (f"Reiter {de}", f"{en} tab"), "switch", **fields)
    fields["words"] += " build guide finden sehen spielansicht hud aussehen"
    return _o("tab:build", "build_tab", ("Builds im Spiel zeigen", "Show builds in game"), "switch",
              tip=("Zeigt im Spiel oben das Zeichen für deinen Build.", "Shows the sign for your build at the top in "
                   "game."), **fields)


OPTIONS = (
    # Builds -------------------------------------------------------------------------------------------------------
    _tab_option("build"),
    _o("build_open", "build_open", ("Dein Build", "Your build"), "build_open",
       tip=("Geschlossene Builds bleiben gespeichert. Du findest sie unter „Build auswählen“ wieder.",
            "Closed builds stay saved. You find them again under “Choose build”."),
       words="guide wählen auswählen öffnen wechseln schließen zumachen beenden weg x kreuz choose open change close "
             "skills passives"),
    _o("build_import", "build_import", ("Build einfügen", "Paste a build"), "build_import",
       tip=("Link oder Code: von buildschmiede.de, Path of Building 2 oder poe.ninja. Datei: von Mobalytics (ZIP), "
            "aus dem Spiel (.build), Path of Building 2 (XML) oder der Buildschmiede (JSON).",
            "Link or code: from buildschmiede.de, Path of Building 2 or poe.ninja. File: from Mobalytics (ZIP), the "
            "game (.build), Path of Building 2 (XML) or the Buildschmiede (JSON)."),
       words="importieren import einfügen link code kurzlink blueprint schmiedeplan pob pob2 path of building "
             "mobalytics poe.ninja datei laden json zip xml file load"),
    _o("build_help", "build_help", ("Builds kurz erklärt", "Builds in short"), "build_help",
       words="was ist hilfe erklärung wo steht anfänger neu guide what is help where"),
    # Kampagne, Gebietsabschnitte, Checkliste, Bosse, Level & Speedrun ---------------------------------------------
    _o("mode", "campaign", ("Standardansicht der Kampagne", "Default campaign view"), "mode",
       tip=("Intelligent zeigt das aktuelle Ziel. Intelligent (Modern) zeigt es groß mit dem Weg durch das Gebiet als "
            "Symbole. Kompakt und Ausführlich zeigen die Aufgaben des Gebiets als Liste.",
            "Intelligent shows the current objective. Intelligent (Modern) shows it large, with the way through the "
            "area as symbols. Compact and Detailed show the area's tasks as a list."),
       words="intelligent modern legacy neu bilder symbole fokus focus kompakt ausführlich compact detailed zeilen "
             "text kürzer weniger lang zu viel zu groß guide route", prefs=("mode",),
       old=("campaign", "Standardansicht der Kampagne")),
    _o("context_tips", "campaign", ("Situative Kampagnenhinweise", "Contextual campaign tips"), "switch",
       tip=("Ergänzt Intelligent und Intelligent (Modern) um passende Tipps zum Gebiet.",
            "Adds matching area tips to Intelligent and Intelligent (Modern)."),
       words="intelligent modern fokus focus tipps hints gebiet quest hinweise zu viel text",
       prefs=("campaign_context_tips",), old=("campaign", "Kampagnenanzeige")),
    _o("campaign_book", "campaign", ("Kampagnenbuch anzeigen", "Show campaign book"), "switch",
       tip=("Öffnet alle Kampagnengebiete unter dem Guide.", "Opens every campaign area below the guide."),
       words="kampagnenbuch campaign book gebiete liste", prefs=("campaign_book",),
       old=("campaign", "Kampagnenanzeige")),
    _o("late_acts", "campaign", ("Guides für Akt 5 und 6 anzeigen", "Show guides for Acts 5 and 6"),
       "switch", tip=("Aus: Du erlebst das Ende der Geschichte spoilerfrei.",
                      "Off: experience the end of the story spoiler-free."),
       words="spoiler ende geschichte story akt", prefs=("late_act_guides",), old=("campaign", "Kampagnenanzeige")),
    _o("second_character", "campaign", ("Zweitcharaktermodus", "Second character mode"), "switch",
       tip=("second_character",), words="zweiter charakter liga freigeschaltet account",
       prefs=("second_character",), old=("campaign", "Kampagnenanzeige")),
    *(_o(f"section:{name}", "sections",
         ("Quests und Questbelohnungen", "Quests and quest rewards") if name == "Quest"
         else (name, ui_text(name, "en")), "switch",
         words=f"abschnitt einblenden ausblenden spoiler {section_name(name, 'de')}", prefs=("hidden_sections",),
         old=("campaign", "Gebietsabschnitte"), needs=("campaign_tools",) if name == "Boss-Guide" else ())
      for name in GUIDE_SECTIONS),
    _o("section_presets", "sections", ("Abschnitte auf einen Blick", "Sections at a glance"), "buttons",
       words="nur tipps ohne spoiler alle einblenden", old=("campaign", "Gebietsabschnitte")),
    _o("checklist", "checklist", ("Checkliste aktivieren", "Enable checklist"), "switch",
       words="haken abhaken aufgaben", prefs=("checklist_enabled",), old=("campaign", "Checkliste"),
       needs=("campaign_tools",)),
    _o("checklist_detail", "checklist",
       ("Auch in den Kacheln von Intelligent", "In the cards of Intelligent too"), "switch",
       words="haken kacheln", prefs=("focus_detail_checklist",), old=("campaign", "Checkliste"),
       needs=("campaign_tools",)),
    _o("checklist_fold", "checklist",
       ("Erledigte Abschnitte einklappen", "Collapse completed sections"), "switch",
       words="fertig abgeschlossene automatisch einklappen ausblenden completed",
       prefs=("checklist_fold_completed",), old=("campaign", "Checkliste"),
       needs=("campaign_tools",)),
    _o("checklist_hide", "checklist",
       ("Erledigte Abschnitte ausblenden", "Hide completed sections"), "switch",
       words="fertig abgeschlossene automatisch einklappen ausblenden completed",
       prefs=("checklist_hide_completed",), old=("campaign", "Checkliste"),
       needs=("campaign_tools",)),
    _o("checklist_run", "checklist", ("Neue Run-Checkliste", "New run checklist"), "button",
       words="neu run charakter zweiter haken zurücksetzen reset", old=("campaign", "Checkliste")),
    _o("checklist_runs", "checklist", EARLIER_RUNS, "runs", tip=STAYS,
       words="alte checkliste durchlauf run wieder öffnen zurückholen wiederherstellen früher löschen haken old restore"),
    _o("auto_boss", "bosses",
       ("Boss-Guide automatisch öffnen", "Open the boss guide by itself"),
       "switch", tip=("Öffnet ihn in Gebieten, deren Boss das Runbook kennt.",
                      "Opens it in areas whose boss Runbook knows."),
       words="boss kampf automatisch öffnet stört bekannte gebiete", prefs=("auto_boss",),
       old=("campaign", "Gebietsabschnitte"), needs=("campaign_tools",)),
    _o("level", "level", ("Level und XP-Ausbeute anzeigen", "Show level and XP efficiency"), "level",
       words="erfahrung xp level manuell einstellen", prefs=("level_visible",), old=("campaign", "Levelanzeige")),
    _o("timer", "level", ("Speedrun-Timer anzeigen", "Show speedrun timer"), "switch",
       words="speedrun zeit timer stoppuhr", prefs=("timer",), old=("campaign", "Levelanzeige"),
       needs=("timers",)),
    _o("timer_view", "level", ("Fenster des Speedrun-Timers", "Speedrun timer window"), "segments",
       tip=("Ein Klick auf die laufende Zeit im HUD öffnet das Fenster. Es bleibt stehen, auch wenn du das HUD "
            "ausblendest. „Nur Zahlen“ zeigt groß die Zeit, ohne Aktzeiten. Fährst du mit der Maus darüber, kommen "
            "die Knöpfe.",
            "Click the running time in the HUD to open the window. It stays when you hide the HUD. “Digits only” shows "
            "just the time, without the acts. Point at it and the buttons appear."),
       words="speedrun timer kompakt compact klein minimal nur zahlen digits livesplit stream", prefs=("speedrun_compact",),
       needs=("timers",)),
    # Endgame ------------------------------------------------------------------------------------------------------
    _o("map_tips", "atlas", ("Map-Tipps im Versteck und in der Stadt", "Map tips in the hideout and town"),
       "switch", words="map tipps versteck stadt", prefs=("map_tip_frequency",),
       old=("campaign", "Gebietsabschnitte")),
    # A tester's wish (23.12.2026): one should be able to set what shows first; trade is no use to SSF.
    _o("hideout_start", "atlas", ("Startseite im Versteck", "Start page in the hideout"), "choice",
       tip=("Diese Seite siehst du zuerst, wenn du ins Versteck kommst. „Automatisch“ richtet sich danach, was du "
            "zuletzt gemacht hast. „Mein Charakter“ zeigt, was an deiner Ausrüstung fehlt. Im SSF-Modus steht dort "
            "„Fortschritt“ statt der Marktlage. „Meine Liste“ zeigt die offenen Punkte aus deinen Notizen.",
            "The page you see first when you enter the hideout. “Automatic” follows what you did last. “My character” "
            "shows what your gear is missing. In SSF mode “Progress” takes the place of the market. “My list” shows "
            "the open points of your notes."),
       words="hideout versteck startseite startmenü anfang zuerst markt preise ssf fortschritt nächste map build "
             "mein charakter my character ausrüstung path of building poe.ninja notizen liste todo to-do erinnerung",
       prefs=("hideout_start",)),
    _o("hidden_tips", "atlas", ("Ausgeblendete Tipps wieder zeigen", "Show hidden tips again"),
       "button", words="tipps zurück wieder weg verschwunden ausgeblendet auge", prefs=("hidden_tips",),
       old=("campaign", "Gebietsabschnitte")),
    _o("map_visibility", "atlas", ("In Endgame-Maps", "In Endgame maps"), "segments",
       tip=("Was das Runbook auf einer Map macht, solange das Endgame offen ist.",
            "What Runbook does on a map while the endgame view is open."),
       words="map einklappen verdeckt " + _PANEL_CHOICES, prefs=("endgame_map_visibility",),
       old=("campaign", "Automatische Sichtbarkeit")),
    _o("well", "well", ("Brunnen der Seelen", "Well of Souls"), "goto",
       tip=("Am Brunnen der Seelen liest die Runbook-Taste die drei Angebote, die Preise stehen im Helfer.",
            "At the Well of Souls the Runbook key reads the three offers, the helper shows their prices."),
       words="brunnen well seelen angebote lesen"),
    # Preis-Check --------------------------------------------------------------------------------------------------
    # First in its group, easy to find (Fabi, 24.12.2026). poe2_item_actions.ALL_MODIFIERS_PREF.
    _o("all_mods", "price",
       ("Alle Mods auswählen", "Select all modifiers"), "switch",
       tip=("Der Preis-Check wählt alle Mods des Items aus, Runen bleiben draußen. Die Suche startet erst, "
            "wenn du auf den Suchknopf zeigst oder klickst: So kannst du vorher Mods abwählen. "
            "Ohne diese Option wählt der Preis-Check die Mods, die den Preis machen, und sucht direkt.",
            "The price check selects every modifier of the item, runes stay out. The search starts once you "
            "point at the search button or click it, so you can take modifiers out first. "
            "Without this option the price check picks the modifiers that make the price and searches right away."),
       words="alle mods modifier auswählen anhaken ausgewählt suchen suche starten zeigen hotkey all select search",
       prefs=("item_check_all_mods",)),
    # Espiroth (Twitch, L188): playing without trade. The card is poe2_ssf_view, as behind the price check's switch.
    _o("ssf_mode", "price", ("SSF-Modus (ohne Handel)", "SSF mode (no trade)"), "switch",
       tip=("Statt Preisen zeigt der Preis-Check, was im eigenen Spiel hilft: gute Mods, freie Plätze, den nächsten "
            "Craft und Fundorte. Das Runbook fragt dann nichts bei GGGs Handel an. Ohne SSF-Modus steht dieselbe "
            "Karte im Preis-Check hinter „Crafting“.",
            "Instead of prices the price check shows what helps in your own game: good modifiers, free slots, the next "
            "craft and where things drop. The Runbook then asks GGG's trade nothing. Without SSF mode the same card "
            "stands in the price check behind “Crafting”."),
       words="ssf solo self found selbst gefunden ohne handel trade craften fundort hardcore",
       prefs=("item_check_ssf",), needs=("ssf_card",)),
    _o("price_view", "price", ("Preis-Check öffnet als", "Price check opens as"), "price_view",
       tip=("So sieht der Preis-Check aus, wenn er sich öffnet. Umstellen geht auch im Preis-Check selbst: "
            "oben neben der Liga auf „Ansicht“ klicken.",
            "How the price check looks when it opens. You can change it in the price check as well: click "
            "“View” at the top beside the league."),
       words="ansicht ansichten umstellen wechseln change switch fenster preisfenster groß klein maus rand verdikt verdict ausführlich detailed "
             "mini-hinweis mini notice zwei spalten two columns schnellblick quick look seitenleiste sidebar",
       prefs=("item_check_view",),
       old=("price", "Preis-Check-Ansicht")),
    # Variant C or the old range, both in whole numbers to list for (Fabi, 20.12.2026).
    _o("price_style", "price", ("Verkaufspreis", "Selling price"), "segments",
       tip=("„Schnell weg“ (grün) und „Mit Geduld“ (gelb) als zwei Kacheln nebeneinander oder als Spanne von–bis. "
            "Beide in ganzen Zahlen, die sich so einstellen lassen. Gilt im Verdikt, im Mini-Hinweis, im Schnellblick "
            "und in der Seitenleiste.", "“Sells fast” (green) and “With patience” (yellow) as two tiles side by side "
            "or as one range. Both in whole numbers you can list for. Counts in Verdict, mini notice, quick look and "
            "sidebar."),
       words="verkaufspreis spanne von bis schnell weg geduld zwei preise kacheln runden ganze zahlen einstellen "
             "verkaufen",
       prefs=("item_check_price_style",)),
    # poe2_price_modes.first_mode; feedback on the 2.3 beta, 24.12.2026.
    _o("price_first", "price", ("Preis-Check beginnt mit", "Price check starts with"), "segments",
       tip=("Welchen der beiden Reiter das Fenster zuerst zeigt. „Crafting“ gilt für Items, die du craften kannst. "
            "Der Preis wird dann erst gesucht, wenn du auf „Preis“ klickst.",
            "Which of the two tabs the window shows first. “Crafting” counts for items you can craft. The price is "
            "then only searched once you click “Price”."),
       words="reiter tab zuerst start preis crafting karte", prefs=("item_check_first",)),
    _o("close_on_leave", "price", ("Beim Klick daneben schließen", "Close when clicking outside"),
       "switch", tip=("Ein Klick neben das Fenster, etwa zurück ins Spiel, schließt es. Das gilt auch für "
                      "Runenbuch, Ritual, Brunnen der Seelen und Stash-Wert. Ohne diese Option schließen Escape und ×.",
                      "A click beside the window, for example back into the game, closes it. This also counts for the "
                      "rune book, Ritual, the Well of Souls and the stash value. Without this, Escape and × close it."),
       words="preisfenster offen bleibt schließt zu klick daneben runenbuch ritual brunnen well stash", prefs=("item_check_close_on_leave",),
       old=("price", "Fenster")),
    # Off unless switched on: players ran into GGG's trade lock, a third of the checks spent two searches (Fabi,
    # 21.12.2026). poe2_item_actions.EXACT_SEARCHES_PREF.
    _o("exact_searches", "price",
       ("Genauere Suchen (mehr Trade-Limit)", "More exact searches (more trade limit)"),
       "switch",
       tip=("Zeigt die erste Seite keine Angebote in Exalted oder Divine, sucht der Preis-Check ein zweites Mal "
            "nur nach diesen. Das findet günstige Angebote, die GGG weit hinten listet, kostet aber eine Suche mehr. "
            "Ohne diese Option kostet jeder Preis-Check eine Suche.",
            "When the first page shows no listings in Exalted or Divine, the price check searches a second time for "
            "those only. That finds cheap listings GGG lists far back, but costs one more search. Without this "
            "option every price check costs one search."),
       words="genauer genauere suche suchen zweite exalted divine trade limit sperre gesperrt rate limit preis",
       prefs=("item_check_exact_searches",)),
    # Abena_White (Twitch, 20.12.2026): German client, English trade site. Automatic follows the game client's
    # language (poe2_trade_site: the last copied item, else the game's config), not the Runbook's.
    _o("trade_site", "price", ("Handelsseite", "Trade site"), "segments",
       tip=("Sprache der Handelsseite, die „Trade ↗“ öffnet. Automatisch nimmt die Sprache deines Spiels.",
            "Language of the trade site “Trade ↗” opens. Automatic uses your game's language."),
       words="handelsseite trade seite website pathofexile sprache deutsch englisch de www browser link handel",
       prefs=("trade_site",)),
    # Ohne HUD -----------------------------------------------------------------------------------------------------
    _o("price_only", "no_hud", ("HUD verstecken", "Hide the HUD"), "switch",
       words="ohne hud no hud nohud nur preis-check preis preischeck ausblenden verstecken verbergen spielansicht "
             "price check only without", prefs=("price_check_only",), old=("price", "Fenster")),
    # Website und Stream -------------------------------------------------------------------------------------------
    _o("website", "website",
       ("Lexikon und Builds von buildschmiede.de laden", "Load glossary and builds from buildschmiede.de"),
       "switch", tip=("Neue Builds erscheinen nach dem nächsten Start. Preis-Check und Marktpreise laufen "
                      "auch ohne diese Option.", "New builds appear after the next start. The price check and market "
                      "prices work without this option too."),
       words="website lexikon builds online laden", prefs=("website_content",),
       old=("website", "Website-Inhalte"), needs=("campaign_tools",)),
    _o("tooltips", "website",
       ("Hervorgehobene Begriffe beim Überfahren erklären", "Explain highlighted terms on hover"), "switch",
       words="tooltip begriffe erklärung maus", prefs=("term_tooltips",), old=("website", "Website-Inhalte"),
       needs=("campaign_tools",)),
    _o("website_status", "website", ("Stand der Inhalte", "Content status"), "status",
       words="stand aktuell mitgeliefert", old=("website", "Website-Inhalte"), needs=("campaign_tools",)),
    _o("clips", "clips", ("Boss-Clips", "Boss clips"), "clips",
       words="clips liste laden videos boss herunterladen offline", old=("website", "Boss-Clips"), needs=("endgame",)),
    _o("clips_staging", "clips", ("Testumgebung verwenden", "Use staging website"), "switch",
       tip=("Lädt die Clips von der Testseite statt von buildschmiede.de. Nur für Tests.",
            "Loads the clips from the staging site instead of buildschmiede.de. For tests only."),
       words="test website staging", prefs=("boss_clips_staging",), old=("website", "Boss-Clips"),
       needs=("endgame", "experimental", "staging")),
    _o("obs", "obs", ("Browserquelle für OBS", "OBS browser source"), "obs",
       tip=("Diese Adresse in OBS als Browserquelle (1920 × 1080) über das Spiel legen. Preis-Check und Pop-ups "
            "erscheinen dann mit im Stream.", "Add this address as a browser source (1920 × 1080) over the game in "
            "OBS. The price check and pop-ups then show in the stream as well."),
       words="obs stream browserquelle port twitch", needs=("campaign_tools",)),
    _o("stream_trade", "obs", ("Handelsseite im Stream zeigen", "Show the trade site in the stream"), "switch",
       tip=("Die Handelsseite neben dem Preis-Check erscheint dann auch in der Browserquelle. Zuschauer sehen dort auch "
            "deinen Accountnamen und die Namen der Verkäufer, die Anmeldung aber nie.",
            "The trade site beside the price check then shows in the browser source as well. Viewers also see your "
            "account name and the sellers' names there, but never the login."),
       words="obs stream trade seite trade-seite handel handelsseite browser fenster twitch account", prefs=(TRADE_PREF,),
       needs=("campaign_tools", "trade_panel")),
    # Aussehen -----------------------------------------------------------------------------------------------------
    _o("theme", "design", ("Design", "Design"), "choice", words="farbe design thema theme dunkel",
       prefs=("theme", "beginner_theme"), old=("design", "Themes")),
    _o("font", "design", ("Schriftart", "Font"), "segments",
       tip=("Neutral verwendet die Kampagnenschrift. PoE2 verwendet die Serifenschrift.",
            "Neutral uses the campaign typeface. PoE2 uses the serif typeface."),
       words="schrift font", prefs=("font_style",), old=("design", "Schriftart")),
    _o("screen", "size", ("Bildschirm", "Screen"), "screen", words="auflösung dpi monitor",
       old=("design", "Anzeige")),
    _o("zoom", "size", ("Zoom", "Zoom"), "slider",
       tip=("Vergrößert alles zusammen: Schrift, Bilder und Abstände.",
            "Enlarges everything together: text, pictures and spacing."),
       words="groß klein zu groß zu klein schrift größe lesbar", prefs=("scale",), old=("design", "Anzeige")),
    _o("text_size", "size", ("Schriftgröße", "Text size"), "slider",
       tip=("Vergrößert nur die Schrift. Der Zoom bleibt, wie er ist.",
            "Enlarges the text only. The zoom stays as it is."),
       words="schrift groß klein zu groß zu klein größe lesbar lesen text font size", prefs=("text_size",)),
    _o("width", "size", ("Breite", "Width"), "slider", words="breit schmal zu groß größe fenster kanten ecken",
       prefs=("width", "top_bar_width"), old=("design", "Anzeige")),
    _o("height", "size", ("Maximale Höhe", "Maximum height"), "slider",
       tip=("Höher wird das Runbook nie. Längere Inhalte lassen sich darin scrollen.",
            "Runbook never grows taller. Longer content scrolls inside."),
       words="hoch höhe lang zu groß größe", prefs=("campaign_height_limit", "top_bar_height"),
       old=("design", "Anzeige")),
    _o("transparency", "size", ("Transparenz", "Transparency"), "slider",
       words="durchsichtig transparent sehen dahinter", prefs=("transparency",), old=("design", "Anzeige")),
    _o("card_background", "colors", ("Kachelhintergrund", "Card background"), "choice",
       words="durchsichtig kacheln hintergrund", prefs=("card_background", "beginner_card_background"),
       old=("design", "Anzeige"), needs=("not_beginner",)),
    _o("card_accents", "colors", ("Abschnittsfarben", "Section colors"), "choice",
       tip=("Jeder Bereich (Kampagne, Build, Nachschlagen, Endgame) bekommt seine eigene Farbe.",
            "Each area (campaign, build, lookup, endgame) gets its own colour."),
       words="farben bunt", prefs=("card_accents",), old=("design", "Anzeige"), needs=("not_beginner",)),
    _o("vivid", "colors", ("Kräftige Abschnittsfarben", "Vivid section colors"), "switch",
       words="farben bunt kräftig blass", prefs=("color_intensity",), old=("design", "Anzeige"),
       needs=("not_beginner",)),
    _o("red_green", "colors", ("Rot-Grün-Schwäche", "Red–green color vision aid"), "switch",
       tip=("Ersetzt Rot und Grün durch gut unterscheidbare Farben.",
            "Replaces red and green with colours that are easy to tell apart."),
       words="farbenblind farbschwäche", prefs=("red_green_aid",), old=("design", "Anzeige")),
    _o("menu_background", "colors", ("Menüleisten-Hintergrund", "Menu background"), "choice",
       words="menü leiste durchsichtig", prefs=("menu_background",), old=("design", "Anzeige"),
       needs=("not_beginner",)),
    _o("solid_background", "colors",
       ("Deckender HUD-Hintergrund", "Opaque HUD background"), "switch",
       tip=("Fenster und Kacheln werden ganz deckend, das Spiel scheint nicht durch.",
            "Window and cards become fully opaque, the game no longer shows through."),
       words="durchsichtig konzentrieren deckend", prefs=("hud_background",), old=("design", "Anzeige"),
       needs=("not_beginner",)),
    _o("see_through", "colors",
       ("Durchsichtiger Hintergrund (nach Neustart)", "See-through background (after restart)"), "switch",
       words="linux durchsichtig transparent", prefs=("linux_transparent",), old=("design", "Anzeige"),
       needs=("not_beginner", "experimental", "mirror")),
    _o("layout", "place", ("Anordnung der Spielansicht", "In-game view layout"), "layout",
       tip=("Klassisch: ein Fenster neben dem Spiel. Vertikale Symbolleisten: eine flache Leiste oben mittig, Seiten "
            "klappen darunter auf. Zweitmonitor: ein normales Fenster auf dem zweiten Bildschirm.",
            "Classic: one window beside the game. Vertical icon bars: a flat bar at the top centre, pages fold out "
            "below it. Second monitor: a normal window on your second screen."),
       words="zweiter monitor zweitmonitor position wo rand verdeckt inventar leiste vertikal klassisch ausrichtung "
             "oben mittig vertical hud layout", prefs=("hud_layout", "second_monitor_mode"),
       old=("hud", "Anordnung der Spielansicht")),
    _o("bar_edge", "place", ("Position der Symbolleisten", "Icon bar position"), "segments",
       words="symbole leiste position oben unten", prefs=("top_bar_edge",), old=("hud", "Anordnung der Spielansicht")),
    _o("page_height", "place", ("Höhe der Seiten", "Page height"), "segments",
       tip=("Kompakt: Seiten öffnen klein, mehr per „Ausklappen“. Ausgeklappt: gleich in voller Höhe.",
            "Compact: pages open small, more via “Expand”. Expanded: at full height right away."),
       words="seiten höhe kompakt ausgeklappt", prefs=("vertical_page_height",),
       old=("hud", "Anordnung der Spielansicht")),
    # A player (20.12.2026): the price check stayed over YouTube and Twitch. Off by default since Fabi's test the
    # same day (windows invisible but clickable after a click elsewhere). The Tk thread lays the windows since then
    # (WindowsOverlay._keep_overlays); on by default again only after Fabi's own test.
    _o("overlays_follow_game", "place",
       ("Overlays nur über PoE2 und Runbook", "Overlays only over PoE2 and Runbook"), "switch",
       tip=("Ist ein anderes Programm vorne, etwa der Browser, legt sich das Runbook nicht darüber. Aus: immer "
            "obenauf wie bisher.", "When another program is in front, such as the browser, Runbook does not lie "
            "over it. Off: always on top as before."),
       words="overlay vordergrund oben obenauf immer browser youtube twitch video anderes programm verdeckt "
             "topmost alt tab", prefs=("overlays_follow_game",)),
    _o("quick", "controls", ("Schnelleinstellungen anzeigen", "Show quick settings"), "switch",
       tip=("Zeigt im HUD eine kleine Leiste mit dem Zahnrad und den Knöpfen darunter.",
            "Shows a small bar in the HUD with the gear and the buttons below."),
       words="schnell symbole zahnrad", prefs=("hud_quick_visible",), old=("hud", "Schnelleinstellungen")),
    *(_o(f"quick:{key}", "controls", (f"Knopf „{de}“", f"“{en}” button"), "switch", words="schnell symbol knopf",
         prefs=("hidden_hud_quick",), old=("hud", "Schnelleinstellungen"))
      for key, (de, en, _feature) in HUD_QUICK.items()),
    _o("icon_labels", "controls",
       ("Beschriftungen unter Symbolen anzeigen", "Show labels below in-game icons"), "switch",
       words="symbole text beschriftung", prefs=("hud_icon_labels",), old=("hud", "Bedienung")),
    _o("favorites", "controls",
       ("Favoriten im Nachschlagen", "Favorites in Lookup"), "switch",
       words="favoriten sterne liste stars list", prefs=("favorites_enabled",), old=("hud", "Bedienung")),
    _o("mouse_passthrough", "controls",
       ("Klicks durchlassen, wenn gesperrt", "Let clicks through when locked"), "switch",
       words="maus klicks gesperrt durchlassen", prefs=("mouse_passthrough_when_locked",), old=("hud", "Bedienung")),
    *(_tab_option(key) for key in HUD_TABS if key != "build"),
    *(_o(f"search_bar:{key}", "search_bars",
         ("Suchleiste Nachschlagen (immer sichtbar)", "Lookup search bar (always visible)") if key == "lookup" else
         (f"Suchleiste {de}", f"{en} search bar"), "switch",
         words="suche einblenden ausblenden runbook search show hide suchleiste",
         prefs=("hidden_search_bars", "shown_vertical_search_bars"), old=("hud", "Suchleiste pro Seite"),
         needs=("not_beginner",) + ((feature,) if feature else ()))
      for key, (de, en, feature) in {**SEARCH_BAR_SECTIONS,
                                     "build": ("Builds", "Builds", "campaign_tools")}.items()),
    _o("collapse_hubs", "collapse",
       ("In Städten und Verstecken einklappen", "Collapse in towns and hideouts"),
       "switch", tip=("Ist die Einstellung aus, ändern Städte und Verstecke die Sichtbarkeit des Runbooks nicht "
                      "automatisch.", "With this off, entering towns or hideouts does not change Runbook’s "
                      "visibility."),
       words="stadt versteck einklappen verdeckt stört zu groß auto hide autohide auto collapse",
       prefs=("collapse_in_hubs",), old=("campaign", "Automatische Sichtbarkeit")),
    _o("hide_hubs", "collapse",
       ("Dort ganz ausblenden", "Hide it there completely"), "switch",
       words="spielansicht ausblenden stadt versteck", prefs=("hide_in_hubs",),
       old=("campaign", "Automatische Sichtbarkeit")),
    # Start --------------------------------------------------------------------------------------------------------
    _o("experience", "profile", ("Wie gut kennst du PoE 2?", "How well do you know PoE 2?"), "choice",
       tip=("Hier wählst du, wie viele Werkzeuge und Menüs das Runbook zeigt. Du kannst jederzeit wechseln.",
            "Choose how many tools and menus Runbook shows. You can switch at any time."),
       words="funktionsumfang werkzeuge menüs weniger mehr anfänger neu zu viel erfahrung profil",
       prefs=("experience_level",), old=("general", "Funktionsumfang")),
    _o("language", "profile", ("Sprache", "Language"), "segments",
       tip=("Wählt die Sprache der Menüs und Guide-Texte. In Hybrid bleiben Spielbegriffe auf Englisch.",
            "Choose the language for menus and guides. Hybrid keeps game terms in English."),
       words="sprache englisch deutsch begriffe hybrid", prefs=("language",), old=("general", "Sprache")),
    _o("welcome", "startup", ("Willkommen beim Start anzeigen", "Show welcome at startup"), "switch",
       tip=("Im Willkommensfenster kannst du das Runbook einrichten.", "Use the welcome screen to set up Runbook."),
       words="willkommen start einrichten", prefs=("show_welcome_on_start", "welcome_setup_completed"),
       old=("general", "Beim Start")),
    _o("tutorial", "startup", ("Tutorial beim Start anzeigen", "Show tutorial at startup"), "switch",
       tip=("Das Tutorial zeigt dir Tipps für den Einstieg und die Bedienung.",
            "See tips for getting started and how to use Runbook."),
       words="tutorial tipps einstieg", prefs=("show_tutorial_on_start",), old=("general", "Beim Start")),
    _o("app_menu", "startup", ("Im Anwendungsmenü anzeigen", "Show in application menu"), "switch",
       tip=("Startet diese AppImage aus dem Menü deines Desktops.",
            "Start this AppImage from the menu of your desktop."),
       words="appimage menü desktop", prefs=("appimage_menu_entry",), old=("general", "Beim Start"),
       needs=("appimage",)),
    _o("open_now", "startup", ("Jetzt öffnen", "Open now"), "buttons",
       words="willkommen tutorial neuerungen neu", old=("general", "Beim Start")),
    _o("client_log", "game", ("Gebietserkennung", "Area detection"), "status",
       tip=("Aus dieser Datei liest das Runbook, in welchem Gebiet du gerade bist. Nur ändern, wenn kein Gebiet "
            "erkannt wird.", "Runbook reads which area you are in from this file. Only change it when no area is "
            "detected."),
       words="client.txt log pfad zonenerkennung erkennung gebiet erkennt nicht client",
       prefs=("client_log_path",), old=("campaign", "Gebietserkennung"), needs=("not_beginner",)),
    _o("game_settings", "game", ("Empfohlene Spieleinstellungen", "Recommended game settings"), "button",
       words="spiel einstellungen empfohlen grafik", old=("campaign", "Seitenkopf")),
    # Keys ---------------------------------------------------------------------------------------------------------
    # Fabi (20.12.2026): a key such as H could not be typed elsewhere. On by default; off, the keys act everywhere.
    _o("hotkeys_follow_game", "keys",
       ("Tasten nur in PoE2 und Runbook", "Keys only in PoE2 and Runbook"), "switch",
       tip=("Andere Programme bekommen die Tasten, etwa zum Tippen. Nur das HUD zeigen geht überall. Aus: alle Tasten "
            "überall.", "Other programs get the keys, for typing say. Only showing the HUD works everywhere. Off: all "
            "keys do."),
       words="taste hotkey global überall andere programme browser tippen schreiben buchstabe blockiert geschluckt "
             "kürzel", prefs=("hotkeys_follow_game",)),
    *_key_options(),
    # In the card of the Runbook key, off as it comes (Fabi, 26.12.2026).
    _o(OWN_BOOK_KEY, "runbook_key", ("Preis-Check auf eigener Taste", "Price check on its own key"), "switch",
       tip=("Die andere Taste liest dann Runenbuch, Brunnen der Seelen, Ritual und Truhe.",
            "The other key then reads the Runeshape book, Well of Souls, Ritual and stash tab."),
       words="getrennt trennen zwei tasten zweite taste runenbuch auf eigener taste runeshape book own key item check "
             "hotkey", prefs=(OWN_BOOK_KEY,)),
    # On the page of the book's prices: the names in the book's column (Fabi, 20.12.2026: off by default,
    # "falls man öfter Probleme halt bei sich hat"). It holds from the next book on.
    _o("runeshape_names", "runbook_key", ("Runenbuch: Namen anzeigen", "Runeshape book: show names"), "switch",
       tip=("Schreibt neben jeden Preis den Namen der Buchzeile. Hilft, wenn die Preise neben den Zeilen verrutschen. "
            "Gilt ab dem nächsten Öffnen.", "Writes each book row's name beside its price. Helps when the prices slip "
            "beside the rows. Applies from the next time it opens."),
       words="runenbuch runeshape namen zeilen verrutscht breiter spalte preise buch", prefs=("runeshape_names",)),
    _o("game_keys", "keys", ("PoE-2-Tastenbelegung", "PoE 2 key bindings"), "button",
       words="spiel poe2 " + " ".join(HOTKEY_NAMES), old=("hotkeys", "Seitenkopf")),
)
BY_ID = {option.id: option for option in OPTIONS}

# Questions the search offers as chips: each leads to the options that help (the draft's questions; "Bilder fehlen"
# waits for the map pictures from the website).
QUESTIONS = (
    (("Build finden oder schließen", "Find or close a build"), ("tab:build", "build_open", "build_import"), "builds"),
    (("Runbook ist zu groß", "Runbook is too big"), ("zoom", "height", "width", "mode", "collapse_hubs"), None),
    (("Preisfenster bleibt offen", "Price window stays open"), ("close_on_leave", "price_view", "price_only"), None),
    (("Taste ändern", "Change a key"), (f"key:{ITEM_CHECK_ACTION}", f"key:{ITEM_FILTER_ACTION}", "key:1"), "tasten"),
    (("Keine Spoiler", "No spoilers"), ("late_acts", "section_presets"), None),
    (("Stört beim Boss", "In the way at bosses"), ("key:1", "auto_boss", "key:7"), None),
    (("Verdeckt das Inventar", "Covers the inventory"), ("key:1", "layout", "collapse_hubs"), None),
    (("Zu viel Text", "Too much text"), ("mode", "context_tips", "experience"), None),
    (("Gebiet wird nicht erkannt", "Area not detected"), ("client_log", "game_settings"), None),
    (("Durchsichtiger machen", "More see-through"),
     ("transparency", "card_background", "solid_background", "menu_background"), None),
    (("Ohne HUD spielen", "Play without the HUD"), ("price_only", "key:1"), "ohne_hud"),
)
_STOP = {"ist", "mir", "zu", "das", "die", "der", "ein", "eine", "und", "mehr", "soll", "wird", "wie", "ich", "is",
         "the", "to", "a", "an", "too", "it", "my"}


def fold(text):
    """Lower case without accents, ß as ss, umlauts as ae/oe/ue; only letters, digits, + and spaces stay."""
    text = str(text).casefold().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9+]+", " ", text).split())


def haystack(option, value=""):
    """Everything the search may find an option by, in both languages: label, tip, group, page, the old place and
    its own words; a key's current text such as Alt+R too."""
    group = G[option.group]
    parts = [*option.label, *(option.tip if len(option.tip) == 2 else ()), group[0], group[1],
             *PAGES[option.page].path, option.words]
    if option.old:
        parts += [OLD_PAGE_NAMES.get(option.old[0], ""), option.old[1]]
    if isinstance(value, str):
        parts.append(value)
    return fold(" ".join(parts))


def search(query, available, values=None, limit=7):
    """(question or None, option ids) for the search field. `available`: the ids that show for this profile,
    `values`: {id: shown value} so a key such as "alt+r" finds its field."""
    values = values or {}
    folded = fold(query)
    if len(folded) < 2:
        return None, []
    words = [word for word in folded.split() if len(word) > 2]
    question = next((item for item in QUESTIONS
                     if len(folded) >= 3 and any(folded in fold(text) for text in item[0])
                     or words and any(all(word in fold(text) for word in words) for text in item[0])), None)
    asked = hotkey_query(query) or unfinished_hotkey_query(query)
    if asked and asked.change and not (question or asked.topic or asked.own):
        question = next(item for item in QUESTIONS if item[0][0] == "Taste ändern")  # "Hotkeys umbelegen"
    tokens = [word for word in folded.split() if (len(word) > 1 and word not in _STOP) or "+" in word]
    complete, partial = [], []
    for option in OPTIONS:
        if option.id not in available:
            continue
        hay = haystack(option, values.get(option.id, ""))
        label = fold(" ".join(option.label))
        found = [token for token in tokens if token in hay]
        score = sum(3 if token in label else 1 for token in found)
        entry = (-score, OPTIONS.index(option), option.id)
        if tokens and len(found) == len(tokens):
            complete.append(entry)
        elif tokens and score >= len(tokens):
            partial.append(entry)
    # Options that have every word come first; only without them the draft's looser count decides.
    ids = [ident for ident in (question[1] if question else ()) if ident in available]
    ids += [ident for _, _, ident in sorted(complete or partial) if ident not in ids]
    if "game_keys" in available and (asked and not asked.topic and not asked.own or asks_for_game_keys(query, not ids)):
        # The keys of the game: first where only they are asked for, else after the options that fit.
        others = [ident for ident in ids if ident != "game_keys"]
        first = not others or asked and asked.sure and not (asked.topic or question)
        ids = ["game_keys", *others] if first else [*others[:limit - 1], "game_keys"]
    return question, ids[:limit]


def old_to_new():
    """(old page, old group, new place, label) for every option that had a place before."""
    for option in OPTIONS:
        if option.old:
            yield OLD_PAGE_NAMES[option.old[0]], option.old[1], PAGES[option.page].path[0], option.label[0]
