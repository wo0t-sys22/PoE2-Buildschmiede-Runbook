"""Which option has no effect right now, and why (Fabi, 25.12.2026: "welche Optionen sich gegenseitig beissen").

One table. An option it blocks stays in its place, greyed out, with a few words beside its name; a click on them leads
to the option that causes it. Its stored value stays as it is and counts again once the cause is gone. A rule that
does not lock only says so: the option still does something elsewhere. Without Tk; the options ask here on every change.
A new option belongs into this table or into tests/test_settings_rules.py, where the ones without a rule stand.
"""

from __future__ import annotations

from typing import Callable, NamedTuple

from poe2_experience import FOCUS_MODES, experience_allows
from poe2_hotkeys import BUBBLE_ACTION, OWN_BOOK_KEY
from poe2_ssf import ssf_mode


class Rule(NamedTuple):
    """options: whom it concerns. applies(app): whether it holds now. short and why: (German, English), the words
    beside the name and the sentence behind them; Hybrid follows from the German ones (poe2_language.pair_text).
    cause: the option that brings it about. locks: greyed out, or only a hint."""
    options: tuple
    applies: Callable
    short: tuple
    why: tuple
    cause: str = ""
    locks: bool = True


def _pref(app, key, default=None):
    return app.prefs.get(key, default)


def _ssf(app):
    return ssf_mode(app.prefs)


def _desktop(app):
    return bool(app.second_monitor_mode)


def _vertical(app):
    return bool(app.vertical_hud_active)


def _timer_there(app):
    """The clock in the HUD or the timer window of its own, which stays when that clock goes."""
    return bool(app.timer_visible or getattr(app, "speedrun_details_open", False))


def _price_view(app):
    from poe2_price_views import view_key

    return view_key(app)


_DESKTOP = ("Zweitmonitor ist an", "Second monitor is on")
_SOLID = ("HUD ist deckend", "HUD is opaque")
_QUICK = ("quick:eye", "quick:lock")

# The first rule that holds counts, so the wider cause stands before the narrower one.
RULES = (
    # Price check ----------------------------------------------------------------------------------------------------
    Rule(("price_view", "price_style", "price_first", "exact_searches"), _ssf,
         ("SSF-Modus ist an", "SSF mode is on"),
         ("Im SSF-Modus sucht der Preis-Check keine Preise, er zeigt die SSF-Karte.",
          "In SSF mode the price check looks for no prices, it shows the SSF card."), "ssf_mode"),
    # The Well helper opens in SSF mode too and takes the modifiers for its trade link by this option.
    Rule(("all_mods",), _ssf,
         ("Nur Brunnen der Seelen", "Well of Souls only"),
         ("Im SSF-Modus gilt die Option nur am Brunnen der Seelen, für Items mit einem noch verborgenen Mod.",
          "In SSF mode the option counts only at the Well of Souls, for items with a modifier still hidden."),
         "ssf_mode", False),
    Rule(("price_style",), lambda app: _price_view(app) in ("classic", "columns"),
         ("Nicht in deiner Ansicht", "Not in your view"),
         ("„Ausführlich“ und „Zwei Spalten“ zeigen nur die Angebote. Die Option gilt für die anderen Ansichten.",
          "“Detailed” and “Two columns” show only the listings. The option counts for the other views."),
         "price_view", False),
    Rule(("close_on_leave",), lambda app: not _ssf(app) and _price_view(app) in ("toast", "sidebar"),
         ("Nicht in deiner Ansicht", "Not in your view"),
         ("Seitenleiste und Mini-Hinweis bleiben beim Klick daneben offen. Für die anderen Fenster gilt die Option.",
          "Sidebar and mini notice stay open when you click outside. The option counts for the other windows."),
         "price_view", False),
    # One key for everything needs the copy from the game: without it both keys always stand there (Linux).
    Rule((OWN_BOOK_KEY,), lambda app: getattr(app.native, "game_chat_hotkey", True) is False,
         ("Hier immer getrennt", "Always apart here"),
         ("Eine Taste für alles braucht die X11-Erweiterung XTEST. Ohne sie kann das Runbook kein Item aus dem Spiel "
          "kopieren.",
          "One key for everything needs the X11 extension XTEST. Without it Runbook cannot copy an item from the "
          "game.")),
    Rule(("runeshape_names",), lambda app: not getattr(app.native, "runeshape_reading", False),
         ("Geht hier nicht", "Not available here"),
         ("Hier liest das Runbook das Runenbuch nicht vom Bildschirm.",
          "Here Runbook does not read the Runeshape book from the screen.")),
    # Linux reads the book, the Ritual window and the stash, not yet the Well of Souls.
    Rule(("well",), lambda app: getattr(app.native, "well_reading", True) is False,
         ("Geht hier nicht", "Not available here"),
         ("Am Brunnen der Seelen liest das Runbook hier keine Angebote. Die Runbook-Taste auf dem Item dort öffnet "
          "den Helfer.",
          "Here Runbook does not read the offers at the Well of Souls. The Runbook key on the item there opens the "
          "helper.")),
    # Campaign -------------------------------------------------------------------------------------------------------
    Rule(("checklist_detail", "checklist_fold", "checklist_hide"), lambda app: not app.checklist_enabled,
         ("Checkliste ist aus", "Checklist is off"),
         ("Ohne Checkliste gibt es keine Haken und keine erledigten Abschnitte.",
          "Without the checklist there are no ticks and no completed sections."), "checklist"),
    Rule(("checklist_detail",), lambda app: app.mode not in FOCUS_MODES,
         ("Nur in Intelligent", "Intelligent only"),
         ("Deine Kampagnenansicht zeigt die Haken immer. Die Kacheln gibt es nur in Intelligent.",
          "Your campaign view always shows the ticks. Only Intelligent has the cards."), "mode"),
    Rule(("checklist_fold",), lambda app: _pref(app, "checklist_hide_completed") is True,
         ("Werden ausgeblendet", "They are hidden"),
         ("Erledigte Abschnitte sind ganz ausgeblendet, da bleibt nichts zum Einklappen.",
          "Completed sections are hidden completely, nothing is left to collapse."), "checklist_hide"),
    Rule(("context_tips",), lambda app: "Tipps" in _pref(app, "hidden_sections", ()),
         ("Tipps sind ausgeblendet", "Tips are hidden"),
         ("Der Abschnitt „Tipps“ ist ausgeblendet, damit auch diese Tipps.",
          "The “Tips” section is hidden, and these tips with it."), "section:Tipps"),
    Rule(("timer_view",), lambda app: not _timer_there(app),
         ("Timer ist aus", "Timer is off"),
         ("Das Fenster gehört zum Speedrun-Timer, und der ist gerade ausgeblendet.",
          "The window belongs to the speedrun timer, which is hidden right now."), "timer", False),
    # They still run the clock, and the boss timer opens the fight in the boss guide.
    Rule(("key:5", "key:6", "key:7"), lambda app: not experience_allows(app.experience_level, "timers"),
         ("Kein Timer in deiner Stufe", "No timer on your level"),
         ("Den Timer siehst du erst ab der Stufe „Ich kenne auch die tieferen Spielmechaniken“.",
          "You see the timer only from the level “I know the deeper game mechanics too” on."), "experience", False),
    # The place of the HUD: the second monitor before everything that only an overlay has ----------------------------
    Rule(("width", "height"), _desktop, _DESKTOP,
         ("Auf dem Zweitmonitor ziehst du das Fenster an Kanten und Ecken groß.",
          "On the second monitor you resize the window at its edges and corners."), "layout"),
    # The speedrun timer stays over the game there and keeps the transparency.
    Rule(("transparency",), lambda app: _desktop(app) and not (
        _timer_there(app) and experience_allows(app.experience_level, "timers")), _DESKTOP,
         ("Das Fenster auf dem Zweitmonitor ist immer deckend.",
          "The window on the second monitor is always opaque."), "layout"),
    Rule(("menu_background", "solid_background", "see_through"), _desktop, _DESKTOP,
         ("Das Fenster auf dem Zweitmonitor ist immer deckend.",
          "The window on the second monitor is always opaque."), "layout"),
    Rule(("map_visibility", "collapse_hubs", "hide_hubs"), _desktop, _DESKTOP,
         ("Auf dem Zweitmonitor verdeckt das Runbook nichts und bleibt immer offen.",
          "On the second monitor Runbook covers nothing and always stays open."), "layout"),
    Rule(("quick", *_QUICK), _desktop, _DESKTOP,
         ("Das Fenster auf dem Zweitmonitor zeigt nur das Zahnrad.",
          "The window on the second monitor shows only the gear."), "layout"),
    Rule(("mouse_passthrough",), _desktop, _DESKTOP,
         ("Das Fenster auf dem Zweitmonitor lässt sich nicht sperren.",
          "The window on the second monitor cannot be locked."), "layout"),
    Rule(("key:2", "key:12", f"key:{BUBBLE_ACTION}"), _desktop, _DESKTOP,
         ("Auf dem Zweitmonitor macht diese Taste nichts.", "On the second monitor this key does nothing."), "layout",
         False),
    Rule(("bar_edge", "page_height"), lambda app: not _vertical(app),
         ("Nur mit Symbolleisten", "Icon bars only"),
         ("Gilt nur für die Anordnung „Vertikale Symbolleisten“.",
          "Counts only for the layout “Vertical icon bars”."), "layout"),
    Rule(("icon_labels",), _vertical,
         ("Nicht mit Symbolleisten", "Not with icon bars"),
         ("In den vertikalen Symbolleisten ist kein Platz für Beschriftungen.",
          "The vertical icon bars have no room for labels."), "layout"),
    Rule(_QUICK, lambda app: _pref(app, "hud_quick_visible", True) is not True,
         ("Leiste ist aus", "Bar is off"),
         ("Der Knopf steht in der Leiste der Schnelleinstellungen, und die ist aus.",
          "The button is part of the quick settings bar, which is off."), "quick"),
    Rule(("transparency", "menu_background", "see_through"), lambda app: app.solid_hud_background and not _desktop(app),
         _SOLID, ("„Deckender HUD-Hintergrund“ ist an, da scheint nichts durch.",
                  "“Opaque HUD background” is on, so nothing shows through."), "solid_background"),
    Rule(("card_background",), lambda app: app.solid_hud_background and not _desktop(app)
         and app.card_background == "translucent",
         _SOLID, ("Halbtransparente Kacheln sind deckend, solange „Deckender HUD-Hintergrund“ an ist.",
                  "Translucent cards are opaque while “Opaque HUD background” is on."), "solid_background", False),
    Rule(("hide_hubs",), lambda app: _pref(app, "collapse_in_hubs") is not True,
         ("Einklappen ist aus", "Collapsing is off"),
         ("Gilt erst, wenn „In Städten und Verstecken einklappen“ an ist.",
          "Counts once “Collapse in towns and hideouts” is on."), "collapse_hubs"),
    Rule(("overlays_follow_game", "hotkeys_follow_game", "mouse_passthrough"), lambda app: not app.native,
         ("Geht hier nicht", "Not available here"),
         ("Auf diesem System kann das Runbook das nicht.", "Runbook cannot do this on this system.")),
    Rule(("tab:lookup",), lambda app: app.experience_level == "first_steps" and not _vertical(app),
         ("Suche steht immer", "Search always stays"),
         ("Bei „Ich bin neu in PoE 2“ führt die Suche oben ins Nachschlagen, ein Reiter dafür fehlt.",
          "With “I'm new to PoE 2” the search at the top leads to Lookup, there is no tab for it."), "experience"),
    Rule(("search_bar:lookup",), lambda app: True,
         ("Steht immer", "Always there"),
         ("Im Nachschlagen steht die Suchleiste immer.", "Lookup always has its search bar.")),
)


def blocked(ident, app):
    """The rule that greys the option out right now, or None."""
    return next((rule for rule in RULES if rule.locks and ident in rule.options and rule.applies(app)), None)


def reason(ident, app):
    """What to say beside the option's name: the rule that locks it, else a hint, else None."""
    return blocked(ident, app) or next(
        (rule for rule in RULES if not rule.locks and ident in rule.options and rule.applies(app)), None)


# What a level of experience hides an option by (Option.needs). A value set before may keep its effect there: then the
# option stays in reach. Not in here: what the level itself switches off (the timer, the colours, the search bars).
LEVEL_NEEDS = ("not_beginner", "campaign_tools", "experimental")
STILL_COUNTS = {
    "section:Boss-Guide": lambda app: "Boss-Guide" in _pref(app, "hidden_sections", ()),
    "checklist": lambda app: not app.checklist_enabled,
    "checklist_detail": lambda app: _pref(app, "focus_detail_checklist") is True,
    "checklist_fold": lambda app: _pref(app, "checklist_fold_completed", True) is not True,
    "checklist_hide": lambda app: _pref(app, "checklist_hide_completed") is True,
    "stream_trade": lambda app: _pref(app, "stream_trade_site") is True,
    "website": lambda app: not app.website_enabled,
    "tooltips": lambda app: not app.tooltips_enabled,
    "solid_background": lambda app: app.solid_hud_background,
    "see_through": lambda app: _pref(app, "linux_transparent", True) is not True,
}


def still_counts(ident, app):
    return ident in STILL_COUNTS and bool(STILL_COUNTS[ident](app))
