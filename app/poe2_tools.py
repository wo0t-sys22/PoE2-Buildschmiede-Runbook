"""The Runbook's tools in one table (Fabi, 22.12.2026: a tab "Tools" "wo nochmal alle Tools zu finden sind").

The start page's tab "Tools", its own page and the search all read it. WINDOWS open a large window, MORE_TOOLS are the
others: pages of the Runbook and what stands beside the game. A new window joins every place with one line in WINDOWS.

What belongs in it: a window that does something useful on a plain click, without an item or a picture of the game, and
that raises itself when it is open already. A window of one entry (a price's history, a guide's tree) does not. The
name is the one its own title bar says. The item filter is FilterBlade's own page (poe2_browser_page; Fabi, 27.12.2026).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from poe2_hideout_view import currency_art
from poe2_hotkeys import ITEM_CHECK_ACTION, ITEM_FILTER_ACTION, RUNESHAPE_ACTION, display_hotkey, price_key, reading_key
from poe2_language import display_label
from poe2_overlay_lookup import TOOL_WORDS, lookup_entries, make
from poe2_ssf import ssf_mode


@dataclass(frozen=True)
class Tool:
    key: str
    names: tuple[str, str, str]  # German, Hybrid, English, as everywhere in the Runbook
    hints: tuple[str, str, str]  # one sentence for the tooltip, without a full stop: the key may follow it
    art: str  # a picture of the Runbook ("topics/…") or a currency's English name; every tool has its own
    open: Callable  # open(guide)
    feature: str = ""  # the feature of the experience levels it needs (poe2_experience), "" for all of them
    action: int = 0  # its hotkey in game (poe2_hotkeys), named in the tooltip
    when: Callable | None = None  # when(guide): a further condition, such as Windows or a developer switch
    aliases: tuple[str, ...] = ()  # further words the search finds it by
    entry: str = ""  # its search entry in the category "tools": it takes the level from there and gets no second one
    paged: bool = False  # it opens as a page of the Runbook: a middle click opens it in a new tab (desktop)
    zoom: float = 0  # how far its picture is enlarged to fill the whole disc (poe2_round_art.disc_icon)
    ssf: tuple = ()  # (names, hints) in SSF mode, where the price check knows no price (poe2_ssf)

    @property
    def picture(self):
        return self.art if "/" in self.art else currency_art(self.art)

    def name(self, language):
        return display_label(self.names, language)


def _open_runeshape(guide):
    # The prices stand beside the book in game: the note says how to get them. Where the Runbook reads nothing (no native
    # backend) the overview lists what the book can give.
    reader = guide.app._runeshape_reader()
    if reads_game(guide):
        reader.show_hint("book_value")
    else:
        reader.show_overview()


def _open_stash_value(guide):
    guide.app._runeshape_reader().show_hint("stash_value")


def reads_game(guide):
    """Whether the Runbook reads the game's picture (Windows, Linux)."""
    return bool(getattr(guide.app.native, "runeshape_reading", False))


def _entry_page(target):
    """Opens the search entry of a tool, as its result row does."""
    def open_entry(guide):
        entries = lookup_entries(guide.app.language, (), {}, (), guide.guide_mode, website={})
        guide._pick_lookup(next(entry for entry in entries if entry.category == "tools" and entry.target == target))
    return open_entry


# In the order of use: what every item asks for first, what a player opens once per build or league last.
WINDOWS = (
    Tool("price-check", ("Preis-Check", "Price Check", "Price Check"),
         ("Zeigt, was ein Item wert ist und was sich daraus craften lässt",
          "Zeigt, was ein Item wert ist und was sich daraus craften lässt",
          "Shows what an item is worth and what you can craft from it"),
         "Divine Orb", lambda guide: guide._open_market_item_check(), "campaign_tools", ITEM_CHECK_ACTION,
         aliases=("Item prüfen", "Check item", "Item-Check", "Item check", "Preis-Check", "Price check", "Preischeck"),
         ssf=(("Item-Check", "Item Check", "Item Check"),
              ("Zeigt, was sich aus einem Item craften lässt", "Zeigt, was sich aus einem Item craften lässt",
               "Shows what you can craft from an item"))),
    Tool("market", ("Markt", "Markt", "Market"),
         ("Zeigt alle Preise mit Verlauf nebeneinander und rechnet sie um",
          "Zeigt alle Preise mit Verlauf nebeneinander und rechnet sie um",
          "Shows all prices with their history side by side and converts them"),
         "Exalted Orb", lambda guide: guide.app.open_market_window(), "campaign_tools",
         aliases=("Markt-Fenster", "Market window", "Währungsrechner", "Currency converter")),
    Tool("lexicon", ("Lexikon", "Lexikon", "Lexicon"),
         ("Zeigt alle Einträge des Lexikons mit Liste und Artikel nebeneinander",
          "Zeigt alle Einträge des Lexikons mit Liste und Artikel nebeneinander",
          "Shows the whole lexicon with its list and the article side by side"),
         "Expedition Logbook", lambda guide: guide.app.open_lexicon_window(), "campaign_tools",
         aliases=("Lexikon-Fenster", "Lexicon window", "Großes Lexikon", "Large lexicon", "Nachschlagewerk")),
    Tool("regex-window", ("Regex-Tool", "Regex-Tool", "Regex Tool"),
         ("Baut die Suche für Händler, Truhe und Wegsteine als Satz und zeigt an Beispielen, was sie findet",
          "Baut die Suche für Händler, Stash und Waystones als Satz und zeigt an Beispielen, was sie findet",
          "Builds the search for vendors, stash and waystones as a sentence and shows on examples what it finds"),
         "Scroll of Wisdom", lambda guide: guide.app.open_regex_window(), "campaign_tools",
         aliases=("Regex-Fenster", "Regex window", "Großes Regex-Tool", "Large regex tool")),
    Tool("crafting", ("Crafting-Werkbank", "Crafting-Werkbank", "Crafting workbench"),
         ("Führt Schritt für Schritt zum Wunsch-Item, mit Chancen und Kosten",
          "Führt Schritt für Schritt zum Wunsch-Item, mit Chancen und Kosten",
          "Leads to the item you want step by step, with chances and costs"),
         "assets/items/e2f189d0e424fd6bc51b.webp", lambda guide: guide.app.open_crafting_window(),
         entry="crafting-helper"),
    Tool("item-finder", ("Item-Finder", "Item-Finder", "Item Finder"),
         ("Sucht gute Items für einen Slot: Item anklicken, Mods anpassen, Angebote öffnen",
          "Sucht gute Items für einen Slot: Item anklicken, Mods anpassen, Angebote öffnen",
          "Finds good items for a slot: click the item, adjust the mods, open the listings"),
         "assets/items/bb10ceb119ad5aa2547e.webp", lambda guide: guide.app.open_item_finder(), "campaign_tools",
         aliases=("Item finden", "Items suchen", "Ausrüstung suchen", "Find items", "Gear finder", "Gearfinder", "Weighted Sum",
                  "Snipe Mode", "Snipen", "Trade-Suche", "Trade search")),
    Tool("anoints", ("Einflößungen", "Anointments", "Anointments"),
         ("Zeigt das Rezept für jede Einflößung und was deine Emotionen hergeben",
          "Zeigt das Rezept für jedes Anointment und was deine Emotions hergeben",
          "Shows the recipe of every anointment and what your emotions are enough for"),
         "Potent Liquid Melancholy", lambda guide: guide.app.open_anoint_window(), "campaign_tools",
         aliases=("Salbung", "Salbungen", "Öle", "Anoint", "Instilling", "Einflößung", "Liquid Emotions",
                  "Flüssige Emotionen", "Emotionen", "Oils", "Amulett")),
    Tool("atlas-planner", ("Atlas-Planer", "Atlas-Planer", "Atlas planner"),
         ("Plant dein Farmziel: Kartenapparat, Atlasbaum und Ligabäume",
          "Plant dein Farmziel: Map Device, Atlas Tree und Liga-Trees",
          "Plans your farm goal: Map Device, Atlas tree and league trees"),
         "topics/atlas-tree-button.png", lambda guide: guide.app.open_atlas_planner(guide.endgame), "atlas",
         aliases=("Atlasbaum", "Atlas Tree", "Atlas planen", "Farmziel", "Farm goal")),
    Tool("item-filter", ("Itemfilter (FilterBlade)", "Itemfilter (FilterBlade)", "Item filter (FilterBlade)"),
         ("Öffnet FilterBlade, dort passt du deinen Filter an", "Öffnet FilterBlade, dort passt du deinen Filter an",
          "Opens FilterBlade, where you adjust your filter"),
         "topics/filterblade.png", lambda guide: guide.app.open_item_filter(), "campaign_tools", ITEM_FILTER_ACTION,
         aliases=("Itemfilter", "Item filter", "FilterBlade", "NeverSink", "Lootfilter", "Loot-Filter",
                  "Loot filter", "Beutefilter", "Gegenstandsfilter", "Filterregeln", "Filter rules", "Browser")),
    Tool("blueprint", ("Blueprint-Planer", "Blueprint-Planer", "Blueprint planner"),
         ("Plant den ganzen Build: Passivbaum, Gemmen und Ausrüstung",
          "Plant den ganzen Build: Passive Tree, Gems und Ausrüstung",
          "Plans the whole build: passive tree, gems and gear"),
         "topics/blueprint-schmiedeplan.png", lambda guide: guide.app.open_build_import_interface(), "experimental",
         aliases=("Blueprint", "Build-Planer", "Build planner", "Passivbaum", "Passive Tree")),
)
# Beside the game first, then the pages of the Runbook.
MORE_TOOLS = (
    Tool("runeshape", ("Runenbuch-Preise", "Runenbuch-Preise", "Runeshape prices"),
         ("Schreibt im Spiel den Preis neben jede Belohnung im Runenbuch",
          "Schreibt im Spiel den Preis neben jede Belohnung im Runenbuch",
          "Writes the price beside every reward of the Runeshape book in game"),
         "Farrul's Rune of the Hunt", _open_runeshape, "campaign_tools", RUNESHAPE_ACTION,
         aliases=("Runenbuch", "Runeshape book", "Runeshape", "Expedition Preise", "Expedition prices",
                  "Ritual Preise", "Ritual prices")),
    Tool("stash-value", ("Truhenwert", "Stash-Wert", "Stash value"),
         ("Rechnet zusammen, was dein offenes Truhenfach wert ist",
          "Rechnet zusammen, was dein offener Stash-Tab wert ist",
          "Adds up what your open stash tab is worth"),
         "topics/strongbox.webp", _open_stash_value, "campaign_tools", RUNESHAPE_ACTION,
         lambda guide: reads_game(guide),
         aliases=("Truhenwert", "Stash-Wert", "Stash value", "Lagerwert", "Stash-Tab", "Stash tab", "Truhenfach")),
    Tool("regex", ("Regex", "Regex", "Regex"),
         ("Baut den Suchtext für Händler, Truhe und Wegsteine", "Baut den Suchtext für Händler, Stash und Waystones",
          "Builds the search text for vendors, stash and waystones"),
         "Uhtred's Saga", _entry_page("regex"), entry="regex", paged=True),
    Tool("affixes", ("Affixe", "Affixe", "Affixes"),
         ("Öffnet im Lexikon alle Affixe, mit Stufen und Rollgewicht",
          "Öffnet im Lexikon alle Affixe, mit Tiers und Rollgewicht",
          "Opens every affix in the lexicon, with tiers and weights"),
         "atlas/mod-badge.png", _entry_page("affixes"), entry="affixes", zoom=1.16),
    Tool("pob-converter", ("PoB2-Konverter", "PoB2-Konverter", "PoB2 converter"),
         ("Macht aus einem Build einen Code für Path of Building 2",
          "Macht aus einem Build einen Code für Path of Building 2",
          "Turns a build into a code for Path of Building 2"),
         "Orb of Transmutation", _entry_page("pob-converter"), entry="pob-converter", paged=True),
    Tool("respec", ("Umskillen", "Respec", "Respec"),
         ("Rechnet aus, was das Umverteilen deiner Punkte kostet", "Rechnet aus, was dein Respec kostet",
          "Works out what your respec costs"),
         "topics/book-of-specialisation.webp", _entry_page("respec"), entry="respec", paged=True),
    Tool("web-planner", ("Web-Planer ↗", "Web-Planer ↗", "Web planner ↗"),
         ("Öffnet den Build-Planer auf buildschmiede.de", "Öffnet den Build-Planer auf buildschmiede.de",
          "Opens the build planner on buildschmiede.de"),
         "topics/planner-passive.webp", _entry_page("build-planner-web"), entry="build-planner-web"),
    Tool("notes", ("Notizen", "Notizen", "Notes"),
         ("Deine eigenen Notizen", "Deine eigenen Notizen", "Your own notes"),
         "Albino Rhoa Feather", lambda guide: guide.toggle_notes(search_result=True), paged=True),
)
TOOLS = {tool.key: tool for tool in (*WINDOWS, *MORE_TOOLS)}
ENTRY_TOOLS = {tool.entry: tool for tool in TOOLS.values() if tool.entry}


def tool_band(window, parent, key, title, info=""):
    """The head of a tool's page: the grey band with the picture of its tile (Fabi, 22.12.2026), what the tool is for
    behind the round i."""
    tool = TOOLS[key]
    return window.section_heading_band(parent, title, "tools", info=info,
                                       art=(tool.picture, tool.zoom) if tool.zoom else tool.picture)


def available(tool, guide):
    """Whether the player's level and system have the tool."""
    if tool.entry:
        return guide.lookup_entry_available(make("tools", tool.entry, tool.entry))
    return (not tool.feature or guide.allows(tool.feature)) and (tool.when is None or bool(tool.when(guide)))


def findable(tool, guide):
    """Whether the search leads to the tool: it finds players new to PoE 2 more than their page of tools lists (Fabi,
    22.12.2026: "wenig sehen, aber doch alles finden")."""
    return available(tool, guide) or (not tool.entry and tool.feature in ("campaign_tools", "atlas")
                                      and getattr(guide, "beginner_view", False)
                                      and (tool.when is None or bool(tool.when(guide))))


def as_shown(tool, guide):
    """The tool under the name its window has now."""
    return replace(tool, names=tool.ssf[0], hints=tool.ssf[1]) if tool.ssf and ssf_mode(guide.app.prefs) else tool


def available_windows(guide):
    return [as_shown(tool, guide) for tool in WINDOWS if available(tool, guide)]


def available_more_tools(guide):
    return [as_shown(tool, guide) for tool in MORE_TOOLS if available(tool, guide)]


def open_tool(tool, guide):
    if not guide.app.locked_mouse_passthrough and findable(tool, guide):
        tool.open(guide)


def tool_hint(tool, guide):
    """The tooltip: the tool's sentence, below it its key as it is set now."""
    english = guide.app.language == "en"
    hint = display_label(tool.hints, guide.app.language)
    key = {ITEM_CHECK_ACTION: price_key, RUNESHAPE_ACTION: reading_key}.get(
        tool.action, lambda app: app.keys.get(tool.action, ""))(guide.app) if tool.action else ""
    key = display_hotkey(key, english)
    return f"{hint}\n{key} {'in game' if english else 'im Spiel'}" if key else hint


def tool_entries(guide, language):
    """The tools without a search entry of their own (the notes stand in the Runbook's menu); what the player's level
    lacks is left out later (GuideWindow.lookup_entry_available)."""
    for tool in (as_shown(tool, guide) for tool in TOOLS.values()):
        if not tool.entry and tool.key != "notes":
            yield make("overlay-menu", tool.name(language), ("tool", tool.key), scopes=("tools",),
                       aliases=(*tool.names, *tool.aliases, *TOOL_WORDS), artwork=tool.picture)
