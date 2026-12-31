"""Labels and feature availability for the Companion's experience choices."""

# The campaign view of a new profile: the one line that moves everyone new to another view. "Intelligent (Modern)"
# becomes it once it replaces Intelligent in every respect (Fabi, 22.12.2026).
DEFAULT_GUIDE_MODE = "focus"
# The views that follow the current step; the others list an area's tasks.
FOCUS_MODES = ("focus", "modern")

EXPERIENCE_LEVELS = {
    "first_steps": (
        "Ich bin neu in PoE 2", "I’m new to PoE 2",
        "Dein nächster Schritt, Builds für den Anfang und eine Suche, die alles findet.",
        "Your next step, builds to start with and a search that finds everything.",
    ),
    "campaign": (
        "Die ersten Schritte sind mir vertraut.", "I know how to get started.",
        "Eigene Reiter für Builds und Lexikon, dazu Boss-Guides, Atlas und Crafting.",
        "Tabs for builds and the lexicon, plus boss guides, the Atlas and crafting.",
    ),
    "maps": (
        "Ich kenne auch die tieferen Spielmechaniken.", "I know the deeper game mechanics too.",
        "Alle bisherigen Funktionen plus weitere Werkzeuge.",
        "Previous features plus more tools.",
    ),
    "experimental": (
        "Ich öffne zuerst PoB und dann das Spiel.", "I open PoB before I launch the game.",
        "Experimentelle Funktionen und zusätzliche Optionen. Für den Einstieg derzeit nicht empfohlen.",
        "Experimental features and extra settings. Currently not recommended for new players.",
    ),
}

_RANK = {key: i for i, key in enumerate(EXPERIENCE_LEVELS)}
_FEATURES = {
    "campaign_tools": "campaign",
    "atlas": "campaign",
    "crafting": "campaign",
    "endgame": "maps",
    "timers": "maps",
    "experimental": "experimental",
}


# 18.12.2026 (Fabi): many new features show only on "experimental". Every existing profile moves there once, so
# nobody wonders where they went; the catalogue of which level sees what follows later. Afterwards the choice is
# the player's again: a new mark moves everyone once more.
UNLOCK_MARK = "2026-12-18"


def unlocked_experience(prefs):
    """The one-time move of an existing profile to experimental: the preferences to save, or {}."""
    if prefs.get("experience_unlock") == UNLOCK_MARK:
        return {}
    if prefs.get("welcome_setup_completed") is not True and "experience_level" not in prefs:
        return {}  # a new profile chooses in the welcome, which keeps that choice
    return {"experience_level": "experimental", "experience_unlock": UNLOCK_MARK}


# 18.12.2026 (Fabi): the new price check, the verdict view, is everyone's view once, whatever they picked before.
# What a player picks afterwards stays; items of the Currency Exchange keep their market view.
PRICE_VIEW = "verdict"
# 25.12.2026 (Fabi: "Es sind zu viele"): five views are gone. Whoever had chosen one gets the view closest to it: the price
# at the top in the verdict, modifiers and listings in the detailed view.
REMOVED_PRICE_VIEWS = {"price": "verdict", "compact": "classic", "tabs": "classic", "table": "classic",
                       "compare": "classic"}


def kept_price_view(view):
    """The view that stands in for a removed one, any other as it is; None for what is no name."""
    return REMOVED_PRICE_VIEWS.get(view, view) if isinstance(view, str) else None


def moved_price_view(prefs):
    """The one-time move of every profile to the verdict view of the price check, afterwards from a removed view to
    the one that stands in for it: the preferences to save, or {}."""
    if prefs.get("item_check_view_move") != UNLOCK_MARK:
        return {"item_check_view": PRICE_VIEW, "item_check_view_move": UNLOCK_MARK}
    view = prefs.get("item_check_view")
    kept = kept_price_view(view)
    return {"item_check_view": kept} if kept and kept != view else {}


# 30.12.2026 (Fabi: "Ja, einmal an"): level and speedrun timer are on by default. The welcome had saved "off" for nearly
# every profile, chosen or not, so both come on once; what a player hides afterwards stays hidden.
CAPSULES_MARK = "2026-12-30"


def capsules_on(prefs):
    """The one-time switching on of the level and the speedrun timer: the preferences to save, or {}."""
    if prefs.get("hud_capsules_on") == CAPSULES_MARK:
        return {}
    return {"level_visible": True, "timer": True, "hud_capsules_on": CAPSULES_MARK}


def saved_experience(prefs):
    default = "maps" if prefs.get("welcome_setup_completed") is True else "first_steps"
    value = prefs.get("experience_level")
    return value if isinstance(value, str) and value in EXPERIENCE_LEVELS else default


def focus_detail_mode(level, preferred=None):
    if level == "first_steps":
        return "basis"
    if preferred in ("basis", "veteran"):
        return preferred
    return "veteran" if level in ("maps", "experimental") else "basis"


def experience_allows(level, feature):
    return _RANK[level] >= _RANK[_FEATURES[feature]]


# Which tabs the HUD shows (Fabi, 22.12.2026: "wenig sehen, aber doch alles finden"). Every level may switch every tab
# in the options. "Ich bin neu in PoE 2" keeps its own choice, so trying it out loses nothing the other levels have
# hidden. Both places of the "Builds" switch and the HUD ask here.
TAB_FEATURES = {"build": "campaign_tools", "endgame": "atlas"}  # the other tabs show on every level
# The builds stand there from the first start on also for players new to PoE 2 (Fabi, 22.12.2026, L304).
BEGINNER_TABS = {"build"}
HIDDEN_TABS, SHOWN_TABS = "hidden_hud_tabs", "shown_hud_tabs"


def level_shows_tab(level, name):
    """Whether a level shows a tab of its own accord."""
    if level == "first_steps" and name in BEGINNER_TABS:
        return True
    feature = TAB_FEATURES.get(name)
    return feature is None or experience_allows(level, feature)


def _saved_tabs(prefs, key):
    """The names saved under `key`, None where there is no list (yet)."""
    value = prefs.get(key)
    return {name for name in value if isinstance(name, str)} if isinstance(value, (list, tuple, set)) else None


def hud_tab_on(prefs, level, name):
    """The switch of a tab: the player's choice, else the level's default. "Ich bin neu in PoE 2" saves the tabs it
    shows ("shown_hud_tabs"), the other levels as ever the ones they hide."""
    if level == "first_steps":
        shown = _saved_tabs(prefs, SHOWN_TABS)
        return level_shows_tab(level, name) if shown is None else name in shown
    return level_shows_tab(level, name) and name not in (_saved_tabs(prefs, HIDDEN_TABS) or ())


def chosen_hud_tabs(prefs, level, names, visible, every=("quest", "build", "lookup", "endgame")):
    """The preferences to save after tabs were switched on or off; `every`: all tabs of the HUD."""
    if level == "first_steps":
        shown = {name for name in every if hud_tab_on(prefs, level, name)}
        return {SHOWN_TABS: sorted(shown.union(names) if visible else shown.difference(names))}
    hidden = _saved_tabs(prefs, HIDDEN_TABS) or set()
    return {HIDDEN_TABS: sorted(hidden.difference(names) if visible else hidden.union(names))}


# What "Ich bin neu in PoE 2" switches on by itself in the HUD's overview (draft C, L304). The other levels have both.
EXTRAS = ("market", "crafting")
EXTRAS_ON = "beginner_extras"


def extra_on(prefs, level, name):
    """Whether a beginner's HUD shows one of the functions that start switched off."""
    return level == "first_steps" and name in EXTRAS and name in (_saved_tabs(prefs, EXTRAS_ON) or ())


def chosen_extras(prefs, name, on):
    """The preferences to save after one of them was switched on or off."""
    shown = _saved_tabs(prefs, EXTRAS_ON) or set()
    return {EXTRAS_ON: sorted(shown | {name} if on else shown - {name})}
