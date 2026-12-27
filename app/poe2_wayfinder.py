"""Short Runbook routes based on the Buildschmiede website's Wegweiser."""

from typing import NamedTuple
from urllib.parse import urlencode


_WEBSITE = "https://buildschmiede.de"
Labels = tuple[str, str, str]
WAYFINDER_TITLE: Labels = ("Buildschmiede-Wegweiser", "Buildschmiede-Wegweiser", "Buildschmiede Site Guide")


class WayfinderTool(NamedTuple):
    title: Labels
    icon: str
    art: str
    path: str
    description: Labels


class WayfinderQuestion(NamedTuple):
    label: Labels
    title: Labels
    intro: Labels
    icon: str
    art: str
    tools: tuple[WayfinderTool, ...]


def _label(de, en):
    return de, de, en


_START_ART = "assets/items/lesser-life-flask.webp"
_BUILD_ART = "topics/book-of-specialisation.webp"
_DEFENSE_ART = "assets/items/303898e8bd7fe47843f0.webp"
_GEAR_ART = "assets/items/b5e32d1616a36c7f1d40.webp"
_CRAFT_ART = "assets/items/e2f189d0e424fd6bc51b.webp"
_ATLAS_ART = "topics/waystones.webp"
_RUNBOOK_ART = "topics/runbook-brand.png"

# Paths and route order come from tours.json and tour-routes.json in the website export.
_TOOLS = {
    "basics": (_label("Erste Schritte im Spiel", "First steps in the game"), "quest", _START_ART, "/grundlagen/"),
    "builds": (_label("Build-Guides", "Build Guides"), "build", _BUILD_ART, "/build-klassen/"),
    "planner": (("Web-Planer", "Web-Planer", "Web planner"), "build",
                "topics/planner-passive.webp", "/buildplaner/"),
    "ascent": (("Aszendenzpunkte", "Ascendancy-Punkte", "Ascendancy Points"), "build",
               _BUILD_ART, "/grundlagen/aufstiegspunkte/"),
    "lexicon": (_label("Lexikon", "Glossary"), "lookup", "topics/lexicon-passive.webp", "/lexikon/"),
    "affixes": (("Affix-Datenbank", "Affix Database", "Affix Database"), "modifier",
                "topics/gear-sceptre.webp", "/grundlagen/affixe-modifikatoren/"),
    "regex": (_label("Regex", "Regex"), "lookup", "topics/strongbox.webp", "/regex/"),
    "craft": (("Crafting-Helfer", "Crafting Helper", "Crafting Helper"), "tools",
              _CRAFT_ART, "/grundlagen/crafting-basis-itemlevel-affixe/"),
    "atlas": (_label("Atlas und Marktpreise", "Atlas and Market Prices"), "atlas_progression",
              _ATLAS_ART, "/endgame-atlas/"),
    "tablet": (("Tafel-Farming", "Tablet-Farming", "Tablet Farming"), "atlas_tablets",
               "atlas/tablet-generic.webp", "/endgame-atlas/tablet-farming/"),
    "companion": (_label("Buildschmiede Runbook", "Buildschmiede Runbook"), "quest",
                  _RUNBOOK_ART, "/companion-hilfe/"),
}


def _tool(tool_id, description):
    return WayfinderTool(*_TOOLS[tool_id], description)


WAYFINDER_QUESTIONS = {
    "start": WayfinderQuestion(
        _label("Erste Schritte", "First steps"),
        _label("Ich spiele zum ersten Mal. Wo fange ich an?", "This is my first character. Where do I start?"),
        ("Mach dich mit der Steuerung vertraut, folge den Aufgaben in Akt 1 und probiere eine Fertigkeit aus.",
         "Mach dich mit der Steuerung vertraut, folge den Aufgaben in Akt 1 und probiere einen Skill aus.",
         "Learn the controls, follow the quests in Act 1 and try a skill you enjoy."),
        "quest", _START_ART,
        (
            _tool("basics", _label("Steuerung und Aufgaben in Akt 1 kennenlernen",
                                   "Learn the controls and find out what to do in Act 1")),
            _tool("builds", _label("Einen Build für deinen Einstieg finden", "Find a build to start with")),
        ),
    ),
    "build": WayfinderQuestion(
        _label("Build stärken", "Improve my build"),
        _label("Wie mache ich meinen Charakter stärker?", "How do I make my character stronger?"),
        ("Wenn Kämpfe lange dauern, prüfe zuerst deine Hauptfertigkeit. Suche passende Unterstützungsgemmen und Ausrüstung für deine Stufe.",
         "Wenn Kämpfe lange dauern, prüfe zuerst deinen Hauptskill. Suche passende Support Gems und Ausrüstung für deine Stufe.",
         "If fights take a long time, check your main skill first. Look for useful support gems and gear for your level."),
        "build", _BUILD_ART,
        (
            _tool("builds", ("Fertigkeiten und Ausrüstung für deine Stufe finden",
                             "Skills und Ausrüstung für deine Stufe finden", "Find skills and gear for your level")),
            _tool("planner", _label("Den nächsten Ausrüstungswechsel planen", "Plan your next gear upgrade")),
            _tool("ascent", _label("Voraussetzungen für deine nächste Prüfung prüfen",
                                   "Check the requirements for your next trial")),
        ),
    ),
    "defense": WayfinderQuestion(
        _label("Überleben", "Survive fights"),
        _label("Ich sterbe oft. Was kann ich ändern?", "I keep dying. What can I change?"),
        ("Überleg, welchem Angriff du ausweichen kannst. Vergleiche bei einem Ausrüstungswechsel Leben, Energieschild und Widerstände.",
         "Überleg, welchem Angriff du ausweichen kannst. Vergleiche bei einem Ausrüstungswechsel Life, Energy Shield und Resistances.",
         "Work out which attack you can dodge. Compare life, energy shield and resistances when swapping gear."),
        "inventory", _DEFENSE_ART,
        (
            _tool("planner", _label("Getragene Ausrüstung mit einem Fund vergleichen",
                                    "Compare equipped gear with a drop")),
            _tool("affixes", ("Einen fehlenden Widerstand auf Stiefeln nachschlagen",
                              "Eine fehlende Resistance auf Boots nachschlagen",
                              "Look up a resistance you need on boots")),
        ),
    ),
    "gear": WayfinderQuestion(
        _label("Ausrüstung", "Equipment"),
        _label("Woran erkenne ich gute Ausrüstung?", "How can I tell if a drop is useful?"),
        ("Vergleiche den Fund mit dem Teil, das du trägst. Bei Stiefeln lohnt sich ein Blick auf das Lauftempo.",
         "Vergleiche den Fund mit dem Teil, das du trägst. Bei Boots lohnt sich ein Blick auf die Movement Speed.",
         "Compare the drop with the item you wear. For boots, check movement speed first."),
        "inventory", _GEAR_ART,
        (
            _tool("lexicon", ("Lauftempo nachschlagen", "Movement Speed nachschlagen", "Look up movement speed")),
            _tool("affixes", _label("Mögliche Werte prüfen", "Check possible rolls")),
            _tool("regex", ("Stiefel beim Händler finden", "Boots beim Händler finden", "Find boots at the vendor")),
        ),
    ),
    "craft": WayfinderQuestion(
        _label("Fund verbessern", "Upgrade a drop"),
        _label("Kann ich einen Fund noch verbessern?", "Can I improve an item I found?"),
        ("Prüfe, ob die gewünschte Eigenschaft auf deinem Gegenstand möglich ist. Vergleiche dann Kosten und Risiko.",
         "Prüfe, ob der gewünschte Mod auf deinem Item möglich ist. Vergleiche dann Kosten und Risiko.",
         "Check whether your item can roll the stat you need. Then compare cost and risk."),
        "tools", _CRAFT_ART,
        (
            _tool("affixes", _label("Die gewünschte Eigenschaft prüfen", "Check whether your item can roll the stat")),
            _tool("craft", _label("Mögliche Schritte und Kosten vergleichen", "Compare possible steps and costs")),
            _tool("planner", _label("Den Fund für deinen Build testen", "Try the drop in your build")),
        ),
    ),
    "atlas": WayfinderQuestion(
        _label("Nach der Kampagne", "After the campaign"),
        _label("Was kommt nach der Kampagne?", "What comes after the campaign?"),
        ("Orientiere dich zuerst im Atlas und öffne deine ersten Maps. Wähle dann eine Belohnung, die du farmen möchtest.",
         "Orientiere dich zuerst im Atlas und öffne deine ersten Maps. Wähle dann eine Belohnung, die du farmen möchtest.",
         "Get your bearings in the Atlas and open your first maps. Then pick a reward to farm."),
        "atlas_progression", _ATLAS_ART,
        (
            _tool("atlas", ("Mit Wegsteinstufen 1 bis 5 anfangen", "Mit Waystone-Stufen 1 bis 5 anfangen",
                            "Start with Waystone tiers 1 to 5")),
            _tool("tablet", ("Farmziel wählen und die passende Tafel finden", "Farmziel wählen und das passende Tablet finden",
                             "Choose a reward and find the right tablet")),
        ),
    ),
    "overlay": WayfinderQuestion(
        _label("Hilfe im Spiel", "In-game help"),
        _label("Wie finde ich beim Spielen schnell Hilfe?", "How can I get help while I play?"),
        _label("Im Reiter „Gebiet“ findest du den nächsten Schritt und Tipps zum Gebiets-Boss. Die Runbook-Hilfe erklärt dir Spielansicht und Zweitmonitor.",
               "Find your next step and area boss tips in the Area tab. Runbook Help explains the in-game view and second monitor."),
        "quest", _RUNBOOK_ART,
        (_tool("companion", _label("Spielansicht und Zweitmonitor kennenlernen", "Explore the HUD and second monitor")),),
    ),
}


def wayfinder_tool_url(tool, language):
    query = urlencode({"sprache": language})
    return f"{_WEBSITE}{tool.path}?{query}"


def wayfinder_tour_url(question_id, language):
    tool = WAYFINDER_QUESTIONS[question_id].tools[0]
    query = urlencode({"sprache": language, "bs_tour": "1", "bs_route": question_id})
    return f"{_WEBSITE}{tool.path}?{query}"
