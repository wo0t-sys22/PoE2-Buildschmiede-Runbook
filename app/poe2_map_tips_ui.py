"""Map tips in the HUD (Fabi's choice of 17.12.2026, all five variants of the draft; reworked the same day).

The map card shows the tips of the map right under its facts, and on the campaign page in the map also the report
card (variant 2). The search shows "Maps with many …" (variant 4), the hideout or town now and then one tip
(variant 3, weighted by the market prices of the items it names) and the Atlas guide answers "what do you run out
of?" (variant 1, in poe2_endgame_atlas_ui). Every card uses the lexicon's card, chip and patch badge.

Fabi's choice of 18.12.2026 for the map advice (L1): the tips card judges the map for the goal of the Atlas planner
(variant 1 of the draft, poe2_map_advice) with its reasons and the Atlas states to tap; where the Abyss list has no
row the report card asks how much Abyss the map holds (variant 5); the header card says the verdict as a chip
(variant 2). Of the old card only the Waystone line stays, beside the reminders of the map itself.
"""

import logging
from pathlib import Path
import random
import re
from threading import Thread
import tkinter as tk
import webbrowser

from poe2_farm_steps import whole_words
from poe2_hud_cards import fit_font
from poe2_item_sheet import ItemSheet
from poe2_map_tips import (ASKED_RATINGS, DROP_REPORTS, LOW_REPORTS, MANY_LABELS, MAX_DROP_REPORTS, NOTE_LIMIT,
                           RATING_LABELS, RATING_STEPS, RATINGS, REGION_LABELS, REPORT_LABELS, REPORT_PHRASES,
                           SUPPLY_LABELS, WAYSTONE_TIERS, clean_note, label, level_tier, report_kinds, tier_level,
                           tier_reading, tip_worth)
from poe2_market import format_price, market_category_for, market_unit_art, own_market_state
from poe2_overlay_base import INFO, MUTED, SUCCESS
from poe2_overlay_controls import FlowRow, PATCH_STATUS, round_off, watch
from poe2_overlay_theme_art import mix_color
from poe2_round_art import (RoundPill, arrow_disc, art_lead, as_font, disc_icon, fit_pill, photo_banner,
                            photo_disc, photo_size, pill_button, pill_image, pill_with_art)


# How often the hideout or town shows a tip: the chance per visit, or never.
TIP_FREQUENCIES = ("often", "less", "off")
TIP_CHANCES = {"often": .5, "less": .2, "off": 0}
TIP_HUBS = ("hideout", "town", "ziggurat")
SEARCH_ROWS = 8
# A price shows beside a tip from this worth in Divine Orbs on.
PRICE_SHOWN = .1
# The Waystone tier the map card counts with until the player picks one or runs a map.
DEFAULT_TIER = 15
MAP_ART = "topics/waystones.webp"  # the sign of an Atlas map in the hideout tip
# An irradiated map, as the client names it (KeywordPopups "Irradiated": "Area has +1 to Monster Level").
IRRADIATED = ("bestrahlt", "Irradiated", "Irradiated")
# The drops of the report card, short: the heading says "more than usual".
DROP_PILLS = {"runes": ("Runen", "Runes", "Runes"), "waystones": ("Wegsteine", "Waystones", "Waystones"),
              "tablets": ("Tafeln", "Tablets", "Tablets"), "currency": ("Währung", "Currency", "Currency"),
              "items": ("Besonderes Item", "Besonderes Item", "Special item"),
              "bases": ("Bestimmte Basen", "Bestimmte Bases", "Certain bases"),
              "strongboxes": ("Tresore", "Strongboxes", "Strongboxes")}
ATLAS_LINK = ("Im Atlasbaum zeigen ›", "Im Atlas Tree zeigen ›", "Show in the Atlas tree ›")
# The hover card of an Atlas region on the map's header card.
REGION_TEXT = {
    "count": ("Atlas-Region mit {count} Maps.", "Atlas-Region mit {count} Maps.", "Atlas region of {count} maps."),
    "nodes": ("Im Atlasbaum: {names}.", "Im Atlas Tree: {names}.", "In the Atlas tree: {names}."),
    "own": ("Davon in deinem Baum: {names}.", "Davon in deinem Tree: {names}.", "In your tree: {names}."),
    "click": ("Klick zeigt sie im Atlasbaum.", "Klick zeigt sie im Atlas Tree.", "Click to see them in the Atlas tree."),
    # The Breach Stronghold is no landscape: a map of it counts only once a Breach Stronghold is revealed on the Atlas
    # (client EndgameMapBiomes "BreachCity", boss area Hive Colony; Fabi, 18.12.2026: "Das sagt mir gar nichts").
    "breach": ("Riss-Festung", "Breach Stronghold", "Breach Stronghold"),
    "breach_note": ("Die Map kann in einer Riss-Festung liegen: einer eigenen Zone auf dem Atlas wie die Städte. Sie "
                    "bleibt verborgen, bis du einen Riss-Stein einsetzt; ihr Boss-Gebiet ist die Schwarmkolonie.",
                    "Die Map kann in einem Breach Stronghold liegen: einer eigenen Zone auf dem Atlas wie die Cities. "
                    "Er bleibt verborgen, bis du einen Breachstone einsetzt; sein Boss-Gebiet ist die Hive Colony.",
                    "The map can lie in a Breach Stronghold: a zone of its own on the Atlas like the cities. It stays "
                    "hidden until you use a Breachstone; its boss area is the Hive Colony."),
}
BREACH_REGION = "Breach Stronghold"
# Atlas nodes the map card shows straight from the tree when no tip covers them (Fabi, 18.12.2026: "haben wir
# wirklich nur den einen Bonus?"): a region's Adept and Mastery. The region words drop out of the short line.
NODE_TEXT = {
    "choices": ("Wähle 1 von {count} Boni", "Wähle 1 von {count} Boni", "Pick 1 of {count} bonuses"),
    "region": ("Region {name}", "Region {name}", "{name} region"),
    "node": ("Atlas-Knoten „{name}“", "Atlas-Knoten „{name}“", "Atlas node “{name}”"),
    "gain": ("Du bekommst", "Du bekommst", "You get"),
    "harder": ("Dafür härter", "Dafür härter", "In return, harder"),
    "pick": ("Du wählst einen dieser Boni", "Du wählst einen dieser Boni", "You pick one of these bonuses"),
    "picked": ("gewählt", "gewählt", "picked"),
}
# Lines of a node that make the monsters stronger, by the client's English line (Fabi, 18.12.2026: four lines in a row
# said nothing to him; what you get and what gets harder stand apart).
HARDER_LINE = re.compile(r"Toughness|Effectiveness|Monster Damage|Damage of Monsters|Monsters deal", re.I)
HARDER_COLOR = "#d9a35b"
REGION_PHRASE = {"de": re.compile(r"\s+(?:in|für) [\wÄÖÜäöüß]+-Gebiet(?:en|e)?\b"),
                 "en": re.compile(r"\s+(?:in|within) \w+ Areas\b")}
REGION_NAMES_SHOWN = 5
LOCKED_NOTE = ("Overlay entsperren, um etwas zu schreiben", "Overlay entsperren, um etwas zu schreiben",
               "Unlock the overlay to write")
# Colour B (Fabi, 18.12.2026): no gold; what is neither good nor bad reads in a light grey.
NEUTRAL = "#d6d9de"
# Fabi (18.12.2026, Stand 2 of the map card): the boss's name in a calm light red beside its round picture (variant F)
# instead of a red bar; the bonuses of the map with what the own Atlas tree holds; what players say.
BOSS_RED = "#e87a6c"
BOSS_DISC = 65
STRONGBOX_ART = "topics/strongbox.webp"
BOSS_FACTS = ("Resistances", "Life", "Damage", "Monster type")
# The headings of the map card wear pictures of the game (Fabi, 18.12.2026: "ein Ingame PoE2-Icon", fewer generic
# signs): the Atlas button of the world map for the bonuses, the social panel's three figures for what players say.
# (art, sign while the picture is missing)
SECTION_ART = {"bonuses": ("topics/atlas-tree-button.png", "atlas_tree"), "players": ("ui/chat.png", "checklist")}
SECTION_ICON = 30
# One gap between the parts of a card: heading and first row, row and row, the last row and the way to the tree.
CARD_GAP = 6
FOLDED_CARDS = ("bonuses", "players")  # the cards whose heading folds them away: "Atlas-Boni", "Spieler sagen"
MAP_SHOTS = Path(__file__).resolve().parent / "images" / "maps"
# A boss's picture from the game, images/bosses/<its lexicon id without "boss.">.png: a square screenshot, cut round in
# its bar (Fabi, 18.12.2026). Without one the bar shows the boss sign.
BOSS_SHOTS = Path(__file__).resolve().parent / "images" / "bosses"
# A campaign area's screenshots, images/areas/<its layout id>.png, then -2.png …: across the top of its page like a
# map's (Fabi, 19.12.2026: the Well of Souls, which has no boss of its own).
AREA_SHOTS = Path(__file__).resolve().parent / "images" / "areas"
MAP_CARD_TEXT = {
    "bonuses": ("Boni auf dieser Map", "Boni auf dieser Map", "Bonuses on this map"),
    "atlas_bonuses": ("Atlas-Boni", "Atlas-Boni", "Atlas bonuses"),
    "active": ("{on} von {all} aktiv", "{on} von {all} aktiv", "{on} of {all} active"),
    "mine": ("aktiv", "aktiv", "active"),
    "other": ("andere Wahl", "andere Wahl", "other choice"),
    "missing": ("inaktiv", "inaktiv", "inactive"),
    "map": ("immer", "immer", "always"),
    "players": ("Spieler sagen", "Spieler sagen", "Players say"),
    "report": ("Melden ›", "Melden ›", "Report ›"),
    "reports": ("aus {count} Meldungen", "aus {count} Meldungen", "from {count} reports"),
    "few": ("Noch zu wenige Meldungen.", "Noch zu wenige Meldungen.", "Not enough reports yet."),
    "few_count": ("Noch zu wenige Meldungen ({count} bisher).", "Noch zu wenige Meldungen ({count} bisher).",
                  "Not enough reports yet ({count} so far)."),
    "boss_page": ("Boss-Seite ›", "Boss-Seite ›", "Boss page ›"),
}
STATE_ORDER = {"mine": 0, "map": 1, "other": 2, "missing": 3, None: 4}


def map_tips(view):
    return getattr(view.app, "map_tips", None)


def wait_for(view, key, thread, done, delay=200):
    """Run done() in Tk's thread once the background thread ended: Tk is only touched from its own thread, so the
    HUD window checks every delay ms. One job per key and window; closing the window cancels it."""
    window = getattr(view, "window", None)
    if window is None:
        return
    jobs = view.__dict__.setdefault("map_tip_jobs", {})
    if not view.__dict__.get("map_tip_jobs_bound"):
        view.map_tip_jobs_bound = True

        def cancel(event):
            if event.widget is not window:
                return
            for job in jobs.values():
                try:
                    window.after_cancel(job)
                except tk.TclError:
                    pass
            jobs.clear()
        window.bind("<Destroy>", cancel, add="+")

    def check():
        jobs.pop(key, None)
        if thread.is_alive():
            jobs[key] = window.after(delay, check)
        else:
            done()
    if key in jobs:
        window.after_cancel(jobs.pop(key))
    jobs[key] = window.after(delay, check)


def refresh_counts(view, tips_store):
    """The website's report counts, fetched in the background only while "Website content" is switched on; the page
    is drawn again once they changed."""
    if getattr(view.app, "website_enabled", True) is not True:
        return
    changed = []
    thread = tips_store.refresh_soon(on_done=lambda: changed.append(True))
    if thread is not None:
        wait_for(view, "counts", thread, lambda: changed and view.update(view.app.state, force=True))


def map_title(view, map_id):
    entry = view.app.website_lexicon().get(map_id) or {}
    title = entry.get("title") or {}
    language = view.app.language
    return title.get(language) or title.get("en") or title.get("de") or map_id


def live_area_level():
    """The area level the client log reports for the area the character is in, None without one."""
    import server  # The HUD's location state; late like the overlay modules that import this one.
    level = server.get_location_status().get("area_level")
    return level if isinstance(level, int) and not isinstance(level, bool) else None


def tier_name(tier, irradiated, language):
    """"T15 + Irradiated" (German "T15 bestrahlt")."""
    if not irradiated:
        return f"T{tier}"
    named = label(IRRADIATED, language)
    return f"T{tier} {named}" if language == "de" else f"T{tier} + {named}"


def reading_text(reading, language):
    """What an area level says about the Waystone: "T15 + Irradiated", or both readings when it fits both."""
    if reading.irradiated is None:
        joiner = " or " if language == "en" else " oder "
        return f"T{reading.tier}{joiner}{tier_name(reading.other, True, language)}"
    return tier_name(reading.tier, reading.irradiated, language)


def area_level_text(base, live, language, waystone=None):
    """The area level of an Atlas map: the one of the run in the map with what it says about the Waystone, else the
    range of the Waystone tiers. The lexicon's value is the level of a Tier 1 Waystone, which read like the level of
    every run (Fabi, 17.12.2026). An irradiated map is one level higher, so 80 is a T16 or an irradiated T15 until a
    copied Waystone tells (Fabi, 18.12.2026)."""
    if live is not None:
        reading = tier_reading(live, waystone)
        return f"{live} ({reading_text(reading, language)} · live)" if reading else f"{live} (live)"
    if str(base) == str(tier_level(1)):
        joiner = " to " if language == "en" else " bis "
        return f"{tier_level(1)} (T1){joiner}{tier_level(WAYSTONE_TIERS)} (T{WAYSTONE_TIERS})"
    return base


def waystone_memory(prefs, map_id):
    """The Waystone remembered for this map: one copied in game holds for the next map run (until a map card has
    read it), one chosen on a map card only for that map."""
    memory = prefs.get("last_waystone")
    return memory if isinstance(memory, dict) and memory.get("map") in (None, map_id) else None


def remember_waystone(app, text):
    """A Waystone copied in game (the price check hotkey) tells the tier of the map run next: the map card reads an
    area level that fits two tiers by it for WAYSTONE_MEMORY seconds. Returns the tier, None for other items."""
    import time
    from poe2_map_tips import copied_waystone
    tier = copied_waystone(text)
    if tier:
        app.save_preferences(last_waystone={"tier": tier, "at": time.time()})
    return tier


def map_tier(view, map_id, live=None):
    """(tier, live) the map card counts with: a tier picked on this card, the tier of the run in this map (by the
    Waystone copied last when the area level fits two), the tier picked or run last, or DEFAULT_TIER."""
    picked = view.__dict__.get("map_tier_pick")
    memory = waystone_memory(view.app.prefs, map_id)
    reading, unread = tier_reading(live, memory), tier_reading(live)
    if picked and picked[0] == map_id:
        # A picked tier is live when the run's level fits it, as a plain or an irradiated map.
        return picked[1], unread is not None and picked[1] in (unread.tier, unread.other)
    if reading:
        if memory and memory.get("map") is None and reading.irradiated is not None and unread.irradiated is None:
            # The copied Waystone has settled this map; the next map asks again (the review of 18.12.2026: a Waystone
            # checked to sell it would else read every map for three hours).
            view.app.save_preferences(last_waystone={**memory, "map": map_id})
        if view.app.prefs.get("map_tier") != reading.tier:
            view.app.save_preferences(map_tier=reading.tier)
        return reading.tier, True
    saved = view.app.prefs.get("map_tier")
    return (saved if isinstance(saved, int) and 1 <= saved <= WAYSTONE_TIERS else DEFAULT_TIER), False


def tip_tag(tip, language):
    """The short line of a tip on the map card: its tag, or what players report."""
    if tip.get("tag"):
        return tip["tag"][language]
    if tip["badge"] == "community":
        named = label(REPORT_LABELS[tip["supply"]], language)
        return f"Players: {named}" if language == "en" else f"Spieler: {named}"
    return tip_text(tip, language)


def from_tier(level, language):
    """"ab T11": the tier from which a rule of that area level holds."""
    tier = level_tier(level)
    named = f"T{tier}" if tier else (f"area level {level}" if language == "en" else f"Gebietsstufe {level}")
    return f"from {named}" if language == "en" else f"ab {named}"


def source_name(tip, language):
    """The source without the game version the patch badge already shows: "Client 1.0.0c · PoE2DB" reads
    "Spieldaten · PoE2DB"."""
    name = tip["source"]["label"]
    if tip.get("patch"):
        name = name.replace(f'Client {tip["patch"]}', "Game files" if language == "en" else "Spieldaten")
    return name


def short_badge(tip, language):
    """The badge of a tip as text, for lists that show no chips: the patch badge's words, or the number of
    players."""
    if tip["badge"] == "verified":
        status = PATCH_STATUS["verified"].get(language, PATCH_STATUS["verified"]["en"])
        return f'{tip.get("patch") or "1.0"} {status}'
    return f'Community · {tip["count"]}'


def row_badge(tip, language):
    """The badge of a search row: a verified tip shows the round patch badge (Fabi's B4, 18.12.2026), a reported one
    the number of players."""
    if tip["badge"] == "verified":
        return {"patch": (tip.get("patch") or "1.0", "verified")}
    return {"badge": short_badge(tip, language)}


def badge_text(tip, language):
    """short_badge with the source of a verified tip."""
    if tip["badge"] == "verified":
        return f"{short_badge(tip, language)} · {source_name(tip, language)}"
    return short_badge(tip, language)


def tip_text(tip, language):
    """The sentence of a tip; a reported one says what players report."""
    if tip["text"]:
        return tip["text"][language]
    named = label(REPORT_PHRASES[tip["supply"]], language)
    if language == "en":
        return f"Players often report {named} here."
    return f"Spieler melden hier oft {named}."


def tip_heading(tip, language):
    english = language == "en"
    if tip["supply"] == "items":
        return "Tip: special drops" if english else "Tipp: besondere Drops"
    if tip.get("topic") or tip["supply"] in SUPPLY_LABELS:
        # A tip's own topic where the supply's name would mislead (Castaway: "Gold knapp?").
        named = tip["topic"][language] if tip.get("topic") else label(SUPPLY_LABELS[tip["supply"]], language)
        return f"Tip: {named} running low?" if english else f"Tipp: {named} knapp?"
    named = label(REPORT_LABELS[tip["supply"]], language)
    return f"Tip: {named}" if english else f"Tipp: {named}"


def price_lookup(view):
    """price_of(English name): an item's value in Divine Orbs from the market prices of the player's league the
    Runbook holds, None while the market has none. Asks the market for a missing category in the background."""
    market = getattr(view.app, "market", None)
    if market is None:
        return None
    snapshots = {}

    def price_of(name):
        category = market_category_for(name)
        if not category:
            return None
        if category not in snapshots:
            try:
                state = own_market_state(view.app, category)
            except (OSError, ValueError):
                state = None
            snapshots[category] = state.snapshot if state else None
        snapshot = snapshots[category]
        wanted = name.casefold()
        row = next((row for row in snapshot.rows if row.name.casefold() == wanted and not row.variant), None) \
            if snapshot else None
        return snapshot.quote(row, "Divine Orb") if row else None
    return price_of


def open_map_card(view, map_id):
    entry = view.app.term_tips.build_lexicon_entry(("term", map_id))
    if entry is not None:
        view._open_map_link(entry)


def _sheet(view, parent):
    return ItemSheet(view, parent, view.app.language, lambda container, value, **style: view.pack_message(
        container, value, **style))


def round_pill(view, parent, text, action, color, *, primary=False, points=9, padx=10, pady=4):
    """A round pill of Design C (the hideout tip's actions): the main one filled in the theme's main-button colour
    (the website's sand) with dark ink, the others in the grey of all buttons (Fabi, 22.12.2026), none with a ring."""
    px, theme = view.layout.px, view.theme
    if primary:
        color = getattr(theme, "primary_color", "") or color
        tint, ink, hover = color, mix_color(color, "#000000", .8), mix_color(color, "#ffffff", .14)
    else:
        rest = theme.button_color
        tint, ink, hover = rest, theme.text, mix_color(rest, theme.text, .12)
    button = tk.Button(parent, text=text, command=action, font=view.ui_font(points, "bold"), fg=ink,
                       activeforeground=ink)
    pill_button(button, tint, hover=hover, padx=px(padx), pady=px(pady))
    if not isinstance(parent, FlowRow):
        button.pack(side="left", padx=(0, px(6)))
    return button


def _chip(view, parent, text, color, action=None, *, edge=False, art=None, art_after=None):
    """The lexicon's chip (ItemSheet), round in Design C: a label with its capsule as picture, tinted from the card.
    edge rings it in its colour, for the own pick of the player's Atlas tree; art puts a small picture at its start,
    or after the words art_after that the chip starts with (a price's sign behind its number)."""
    px = view.layout.px
    fill = parent.cget("bg")
    font = view.ui_font(8, "bold")
    ring = None  # no line around a chip (Fabi, 18.12.2026: the thin frames do not render cleanly)
    spot = None
    if art:
        measured = as_font(parent, font)
        lead, size, left = art_lead(measured, px(8), px(2))
        if art_after is None:
            text, spot = lead + text, (size, left)
        else:
            room = " " * max(1, -(-(size + max(3, size // 5)) // max(1, measured.measure(" "))))
            text, spot = art_after + room + text, (size, px(8) + measured.measure(art_after))
    chip = tk.Label(parent, text=text, compound="center", padx=0, pady=0, font=font, bd=0, bg=fill,
                    fg=color, highlightthickness=0)
    chip.lit = False

    def paint(width, height):
        chip.pills = (pill_image(parent, width, height, mix_color(fill, color, .28 if edge else .20), ring),
                      pill_image(parent, width, height, mix_color(fill, color, .34), ring))
        if spot:
            chip.pills = tuple(pill_with_art(parent, pill, art, *spot) for pill in chip.pills)
        chip.pill = chip.pills[0]
        chip.configure(image=chip.pills[chip.lit])

    def light(lit):
        chip.lit = lit
        chip.configure(image=chip.pills[lit])

    fit_pill(chip, font, px(8), px(2), paint)
    if action:
        chip.configure(cursor="hand2")
        chip.bind("<Enter>", lambda _event: light(True), add="+")
        chip.bind("<Leave>", lambda _event: light(False), add="+")
        chip.bind("<ButtonRelease-1>", lambda _event: action(), add="+")
        # In the game the HUD passes a click only to controls with invoke() (ClickTargets).
        chip.invoke = action
    return chip


class RatingScale(tk.Canvas):
    """One scale of the report card (Monster: wenig · normal · viel) as a round track with three steps; a click
    picks a step, a second click takes it back. Steps the website does not count yet stay dim."""

    def __init__(self, view, parent, scale, language, width, on_change, allowed=()):
        self.view, self.scale, self.on_change = view, scale, on_change
        self.kinds = RATINGS[scale]
        self.words = [label(step, language) for step in RATING_STEPS[scale]]
        self.allowed = set(allowed)
        self.ground = parent.cget("bg")
        self.font = view.ui_font(9, "bold")
        px = view.layout.px
        self.step_width, self.inset = width, max(1, px(2))
        self.height = self.font.metrics("linespace") + 2 * px(4)
        self.value, self.hovered, self.enabled = None, None, True
        super().__init__(parent, width=3 * width, height=self.height, bg=self.ground, bd=0, highlightthickness=0,
                         cursor="hand2")
        self.bind("<Motion>", lambda event: self._hover(self._step_at(event.x)), add="+")
        self.bind("<Leave>", lambda _event: self._hover(None), add="+")
        self.bind("<ButtonRelease-1>", lambda event: self._click(self._step_at(event.x)), add="+")
        self.paint()

    def overlay_pointer(self, phase, event):
        """A click in the game reaches the scale through the HUD's click window (ClickTargets)."""
        if phase == "release":
            self._click(self._step_at(event.x_root - self.winfo_rootx()))

    def _step_at(self, x):
        return max(0, min(2, int(x // self.step_width)))

    def _hover(self, index):
        if index != self.hovered:
            self.hovered = index
            self.paint()

    def _click(self, index):
        if self.enabled:
            self.choose(None if self.kinds[index] == self.value else self.kinds[index])

    def choose(self, kind):
        """Pick a step by its kind (None takes the pick back); on_change may refuse it by returning False."""
        if kind is not None and kind not in self.allowed:
            self.on_change(self.scale, kind, refused=True)
            return False
        if self.on_change(self.scale, kind) is False:
            return False
        self.value = kind
        self.paint()
        return True

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.configure(cursor="hand2" if enabled else "")
        self.paint()

    def paint(self):
        theme, ground = self.view.theme, self.ground
        self.delete("all")
        width, height, inset = 3 * self.step_width, self.height, self.inset
        track = pill_image(self, width, height, mix_color(ground, theme.text, .06), mix_color(ground, theme.text, .2))
        self.create_image(0, 0, image=track, anchor="nw")
        self.pictures = [track]
        for index, kind in enumerate(self.kinds):
            x = index * self.step_width
            usable = self.enabled and kind in self.allowed
            if kind == self.value or (index == self.hovered and usable):
                chosen = kind == self.value
                # Colour B: the chosen step in the blue of a choice, without a ring.
                fill = theme.active if chosen else mix_color(ground, theme.text, .12)
                spot = pill_image(self, self.step_width - 2 * inset, height - 2 * inset, fill, None)
                self.create_image(x + inset, inset, image=spot, anchor="nw")
                self.pictures.append(spot)
            ink = theme.text if usable or kind == self.value else mix_color(theme.text, ground, .6)
            self.create_text(x + self.step_width / 2, height / 2, text=self.words[index], fill=ink, font=self.font,
                             tags=("step", kind))


def _map_hero(view, row, tip, language, title, action):
    """Design C (Fabi, 18.12.): the map of a hideout tip stands first and large beside a Waystone disc, under it
    what kind of place it is; the whole line opens the map card."""
    px, theme = view.layout.px, view.theme
    fill = row.cget("bg")
    cursor = "hand2" if action else ""
    hero = tk.Frame(row, bg=fill, cursor=cursor)
    hero.pack(fill="x", padx=px(4), pady=(px(2), px(8)))
    picture = disc_icon(hero, view._icon_pixels(40), art=MAP_ART, ground=mix_color(fill, "#000000", .35))
    disc = tk.Label(hero, image=picture, bg=fill, bd=0, cursor=cursor)
    disc.image = picture
    disc.pack(side="left", padx=(0, px(10)))
    names = tk.Frame(hero, bg=fill, cursor=cursor)
    names.pack(side="left", fill="x", expand=True)
    title = f"{title}\u00a0›"  # the arrow stays with the last word
    name = tk.Label(names, text=title, anchor="w", justify="left", bg=fill, fg=theme.text, cursor=cursor,
                    font=view.title_font(15, "bold"), bd=0, padx=0, pady=0)
    name.pack(fill="x")
    kind = ["Atlas map" if language == "en" else "Atlas-Map"]
    if tip.get("level"):
        kind.append(from_tier(tip["level"], language))
    regions = [label(REGION_LABELS[region], language) for region in tip.get("regions", ()) if region in REGION_LABELS]
    if regions:
        kind.append(", ".join(regions[:2]))
    kind_label = tk.Label(names, text=" · ".join(kind), anchor="w", justify="left", bg=fill, fg=MUTED, cursor=cursor,
                          font=view.ui_font(9), bd=0, padx=0, pady=0)
    kind_label.pack(fill="x")

    def wrap(event):
        room = max(1, event.width)
        font = fit_font(name, view.title_font, 15, title, room)
        name.configure(wraplength=room, font=font, text=whole_words(name, font, title, room))
        kind_label.configure(wraplength=room)

    names.bind("<Configure>", wrap, add="+")
    if action:
        for widget in (hero, disc, names, name, kind_label):
            widget.bind("<ButtonRelease-1>", lambda _event: action(), add="+")
        hero.invoke = action
    return name


def _tip_row(view, parent, tip, language, *, title=None, action=None, worth=None):
    """One tip: the map's name as a link when given, the sentence, then its badges in one row: the patch badge and
    the source of a verified tip or the number of players, and the market price of the dearest item it names.
    With a title, the map stands first and large, then what the tip gives as one bold line, then why."""
    px = view.layout.px
    fill = parent.cget("bg")
    row = tk.Frame(parent, bg=fill)
    row.guide_card_color = fill
    row.pack(fill="x", pady=(0, px(6)))
    if title:
        row.name = _map_hero(view, row, tip, language, title, action)
        if tip.get("tag"):
            # As the guide's text: game terms such as Strongboxes and Waystones show their tooltip (Fabi, 18.12.2026).
            row.gist = view.pack_message(row, tip["tag"][language], font=view.ui_font(11, "bold"), padding=4,
                                         glossary_colors=True)
    body = tk.Label(row, text=tip_text(tip, language), anchor="w", justify="left", bg=fill,
                    fg=mix_color(view.theme.text, fill, .18) if title else view.theme.text,
                    font=view.ui_font(10), bd=0, padx=px(4))
    body.pack(fill="x")
    body.bind("<Configure>", lambda event: body.configure(wraplength=max(1, event.width - px(8))))
    badges = FlowRow(row, bg=fill, gap=px(5))
    badges.guide_card_color = fill
    badges.pack(fill="x", padx=px(4), pady=(px(3), 0))
    source = tip["source"]
    if tip["badge"] == "verified":
        row.badge = view.patch_badge(badges, tip.get("patch") or "1.0", pady=(0, 0), status="verified", pack=False)
        row.source = _chip(view, badges, f"{source_name(tip, language)} ↗", MUTED,
                           lambda: webbrowser.open(source["url"]))
    else:
        players = "players" if language == "en" else "Spieler"
        row.badge = _chip(view, badges, f'Community · {tip["count"]} {players}', INFO)
    if worth and worth[0] >= PRICE_SHOWN:
        item = worth[1].get(language) or worth[1]["en"]
        # "≈ 1,4 [Divine] · item": the currency as its sign behind the number (Fabi, 20.12.2026).
        row.price = _chip(view, badges, f"· {item}", SUCCESS, art=market_unit_art("Divine Orb"),
                          art_after=f"≈ {format_price(worth[0], language)} ")
    row.tip, row.body = tip, body
    return row


def render_map_tips(view, sheet, map_id, *, report=False, area_level=None, record=None, bosses=()):
    """The map card under its header (Fabi, 18.12.2026, Stand 2): each boss as a closed bar, then "Boni auf dieser
    Map" with what of it the own Atlas tree holds, then what players say, with the report behind "Melden ›" in the
    map. bosses is [(lexicon entry, open its page)]. The Waystone tier and the verdict for a goal are gone."""
    language = view.app.language
    for boss, action in bosses:
        boss_bar(view, sheet, boss, language, action)
    tips_store = map_tips(view)
    if tips_store is None or not map_id:
        return None
    refresh_counts(view, tips_store)
    tips = tips_store.for_map(map_id)
    box = bonus_card(view, sheet, map_id, [tip for tip in tips if tip["badge"] == "verified"], language,
                     area_level, map_regions(record))
    if not (record or {}).get("playsAs"):
        # A map not in the game yet gets no reports: the game shows another map in its place (patch 1.0.0c).
        players_card(view, sheet, map_id, tips_store, language, report, area_level)
    return box


def map_regions(record):
    """The Atlas regions of a map entry as the map tips name them ("Mountains"), () without them."""
    fact = next((fact for fact in (record or {}).get("facts") or ()
                 if (fact.get("label") or {}).get("en") == "Atlas regions"), None)
    return tuple(region for region in re.split(r", | and ", ((fact or {}).get("value") or {}).get("en", "")) if region)


def _screenshots(folder, name):
    """The screenshots of folder/<name>.png in order, then <name>-2.png, <name>-3.png …"""
    if not name or not folder.is_dir():
        return []
    pattern = re.compile(rf"{re.escape(name)}(?:-(\d+))?\.png")
    found = sorted((int(match.group(1) or 1), path.name, path) for path in folder.iterdir()
                   if (match := pattern.fullmatch(path.name)))
    return [path for _, _, path in found]


def map_screenshots(map_id):
    """The map's screenshots in order: images/maps/<name>.png, then <name>-2.png, <name>-3.png …"""
    return _screenshots(MAP_SHOTS, (map_id or "").removeprefix("map."))


def area_screenshots(area_id):
    """A campaign area's screenshots in order: images/areas/<layout id>.png, then <layout id>-2.png …"""
    return _screenshots(AREA_SHOTS, area_id or "")


def _pady_top(widget):
    pady = widget.pack_info().get("pady", 0)
    return int(pady[0] if isinstance(pady, (tuple, list)) else str(pady).split()[0])


def map_screenshot(map_id):
    """The map's first screenshot, None while there is none."""
    shots = map_screenshots(map_id)
    return shots[0] if shots else None


def mostly_pictured(shots):
    """Whether a list of maps shows its photos: with one here and there the names jumped in and out."""
    shots = [bool(shot) for shot in shots]
    return 2 * sum(shots) >= len(shots)


# How the screenshot meets the card's line (Fabi, 18.12.2026: the line stopped halfway down): "frei" drops the line
# of the header card and lets the picture run into its fill, "rahmen" draws the line on over the picture.
BANNER_LOOK = "rahmen"


def map_banner(view, surface, map_id):
    """The map's screenshot across the whole top of its header card, edge to edge with the card's round corners
    (Fabi, 18.12.2026: "über die ganze Breite"). A click shows the next screenshot, dots tell how many there are.
    Every screenshot fills the height of the first; nothing without one."""
    return shot_banner(view, surface, map_screenshots(map_id), map_id)


def area_banner(view, parent, area_id):
    """A campaign area's screenshot as a card of its own at the top of its page, framed like the section cards under
    it and drawn like a map's banner (Fabi, 19.12.2026: the Well of Souls). None without a screenshot."""
    shots = area_screenshots(area_id)
    if not shots or not photo_size(parent, shots[0]):
        return None
    px = view.layout.px
    surface = view.card_shell(parent, radius=px(12), inset=px(3))
    surface.body.guide_card_color = surface.fill
    surface.area_id = area_id
    surface.pack(fill="x", pady=(0, px(6)))
    shot_banner(view, surface, shots, ("area", area_id), margin=0)
    return surface


def shot_banner(view, surface, shots, key, margin=4):
    """Screenshots across the whole top of a card; key remembers the chosen one while the page is drawn anew,
    margin is the card's space to the page on either side."""
    size = photo_size(surface, shots[0]) if shots else None
    if not size:
        return None
    px = view.layout.px
    ratio = size[1] / size[0]
    chosen = view.__dict__.setdefault("map_shot_index", {})
    # A label, not a canvas picture: in the game the HUD lets only controls with invoke() take a click.
    banner = tk.Label(surface, bg=surface.cget("bg"), bd=0, highlightthickness=0, padx=0, pady=0,
                      cursor="hand2" if len(shots) > 1 else "")
    item = surface.create_window(0, 0, anchor="nw", window=banner, tags=("map-banner",))
    surface.map_banner, surface.map_banner_item, surface.map_shots = banner, item, shots

    def draw(_event=None):
        width = surface.winfo_width()
        if width <= 2 * surface.inset + px(20):
            return
        height = round(width * ratio)
        index = chosen.get(key, 0) % len(shots)
        look = {}
        fill = surface._hex(surface.fill)
        if BANNER_LOOK == "rahmen":
            if surface.border:  # the cards have no line since 23.12.2026
                look["edge"] = (surface._hex(surface.border), surface.border_inset)
        elif fill:
            look["fade"] = (fill, max(px(18), height // 5))
            if surface._hex(surface.border) != fill:
                surface.set_colors(border=fill)
        picture = photo_banner(surface, shots[index], width, height, radius=surface.radius,
                               marks=(len(shots), index, px(7), px(6)), **look)
        if picture is None:
            return
        banner.configure(image=picture, bg=surface.cget("bg"))
        banner.image = surface.map_banner_image = picture
        surface.map_shot = index
        top = height + surface.inset
        if _pady_top(surface.body) != top:
            surface.body.pack_configure(pady=(top, surface.inset))

    def next_shot(_event=None):
        chosen[key] = (chosen.get(key, 0) + 1) % len(shots)
        draw()

    surface.next_map_shot = next_shot
    if len(shots) > 1:
        banner.invoke = next_shot
        banner.bind("<ButtonRelease-1>", next_shot, add="+")
    surface.bind("<Configure>", draw, add="+")
    # Room for the picture before the first layout, so the card does not grow once it is drawn. A page drawn anew
    # builds the card in a new frame that has no width yet: the nearest holder with one tells it (maps-fehlend,
    # 19.12.2026: the card first stood 23 px high, then jumped to 248 px once the picture came).
    holder = surface.master
    while holder is not None and holder.winfo_width() <= 1:
        holder = holder.master
    estimate = (holder.winfo_width() if holder is not None else 0) - 2 * px(margin)
    if estimate > 2 * surface.inset + px(20):
        surface.body.pack_configure(pady=(round(estimate * ratio) + surface.inset, surface.inset))
    draw()
    return banner


def resist_colors():
    """The elements of a boss's resistances in the colours of the build values, in every language (Fabi,
    18.12.2026)."""
    from poe2_build_values_ui import STAT_COLORS
    words = {"fire": ("Fire", "Feuer"), "cold": ("Cold", "Kälte"), "lightning": ("Lightning", "Blitz"),
             "chaos": ("Chaos",)}
    return {word: STAT_COLORS[key] for key, names in words.items() for word in names}


def resist_chips(value):
    """The resistances of a boss as [(text, colour)]: "Fire 90 %" in the colour of fire."""
    colors = resist_colors()
    return [(part, colors.get(part.split()[0], NEUTRAL)) for part in (piece.strip() for piece in value.split("·"))
            if part]


def boss_screenshot(record):
    """The boss's screenshot (images/bosses/<name>.png), None while there is none."""
    ident = (record or {}).get("id") or ""
    path = BOSS_SHOTS / f"{ident.removeprefix('boss.')}.png"
    return path if ident and path.is_file() else None


# Until a boss has its own screenshot (Fabi, 30.12.2026): the game's picture of the campaign boss it is, by the same
# name or the same model in the client.
BOSS_STAND_INS = {
    "riona-winters-cackle": "boss:beira", "gelida-the-frost-tongue": "boss:beira", "rael-the-frost-hand": "boss:beira",
    "ishtaroth-the-perennial": "boss:jamanra-risen", "jamanra-the-abomination": "boss:jamanra",
    "count-geonor": "boss:geonor", "diamora-the-song-of-death": "boss:diamora",
    "doryani-royal-thaumaturge": "boss:doryani", "the-king-in-the-mists": "boss:king-mists",
    "the-queen-of-filth": "boss:queen-filth", "yaota-the-loathsome": "boss:queen-filth",
    "viper-napuatzi": "boss:viper", "yama-the-white": "boss:yama", "connal-the-tormented": "boss:lachlann",
    "gorian-the-moving-earth": "boss:devourer", "incarnation-of-death": "boss:executioner",
    "meltwax-mockery-of-faith": "boss:candlemass", "saphira-the-dread-consort": "boss:asinia",
    "the-black-crow": "boss:crowbell", "tycho-the-black-praetor": "boss:draven",
    "caedron-the-hyena-lord": "act2.rathbreaker", "manassa-the-serpent-queen": "boss:kabala",
    "pirasha-the-forgotten-prisoner": "boss:balbala", "the-bone-colossus": "boss:iktab-ekbab",
    "vastweld-the-colossal-guardian": "boss:zalmarath", "zar-wali-the-bone-tyrant": "boss:tor-gul",
    "brakka-the-withered-crone": "boss:ignagduk", "elvara-the-savage-flame": "boss:ignagduk",
    "ignatia-the-flame-sworn": "boss:ignagduk", "grudgelash-vile-thorn": "boss:rootdredge",
    "gulzal-the-living-furnace": "boss:mektul", "oloton-the-remorseless": "boss:blackjaw",
    "tetzcatl-the-blazing-guardian": "boss:zicoatl", "tonqui-seer-of-the-sun": "boss:ketzuli",
    "zekoa-the-headcrusher": "boss:silverfist", "chetza-the-feathered-plague": "boss:scourge",
    "manoki-the-chosen": "boss:tavakai",
}
SAME_SHOT = {"torrek-of-the-drowned-fleet": "malgor-the-nautilord"}


def boss_picture(master, record, size, ground=None):
    """The boss's screenshot cut round, else the picture that stands in for it, None without either."""
    name = ((record or {}).get("id") or "").removeprefix("boss.")
    path = boss_screenshot(record) or (boss_screenshot({"id": SAME_SHOT[name]}) if name in SAME_SHOT else None)
    if path is not None:
        return photo_disc(master, path, size)
    ref = BOSS_STAND_INS.get(name)
    return disc_icon(master, size, art="campaign/" + ref, **({"ground": ground} if ground else {})) if ref else None


def boss_bar(view, sheet, boss, language, action):
    """A boss of the map as a closed bar (Fabi, 18.12.2026: always closed; variant F: its name in a calm light red
    beside a round picture, no red bar). A click opens its values from the client and the way to its page."""
    px, theme = view.layout.px, view.theme
    record = (getattr(boss, "target", None) or {}).get("row") or {}
    surface = sheet._card()
    fill = surface.fill
    head = tk.Frame(surface.body, bg=fill, cursor="hand2")
    head.guide_card_color = fill
    head.pack(fill="x", padx=px(8), pady=px(6))
    ground = mix_color(fill, "#000000", .35)
    photo = boss_picture(head, record, view._icon_pixels(BOSS_DISC), ground)
    picture = photo or disc_icon(head, view._icon_pixels(BOSS_DISC), glyph="boss", color=BOSS_RED, ground=ground,
                                 fill_share=.62)
    surface.boss_photo = photo is not None
    disc = tk.Label(head, image=picture, bg=fill, bd=0, cursor="hand2")
    disc.image = picture
    disc.pack(side="left", padx=(0, px(10)))
    chevron = tk.Label(head, bg=fill, bd=0, cursor="hand2")
    chevron.pack(side="right", padx=(px(6), 0))
    names = tk.Frame(head, bg=fill, cursor="hand2", width=1)
    names.pack(side="left", fill="x", expand=True)
    name = tk.Label(names, text=boss.title, anchor="w", justify="left", bg=fill, fg=BOSS_RED, cursor="hand2",
                    font=view.title_font(13, "bold"), bd=0, padx=0, pady=0)
    name.pack(fill="x")
    # No "Map-Boss" under the name: the red name and the picture say it (Fabi, 18.12.2026); the picture grows instead.
    def wrap(event):
        room = max(1, event.width)
        # "Wegbereiter-Raffinierer" goes on below behind its hyphen where the HUD is narrow; a long word without one
        # gets smaller letters instead of a break in it.
        font = fit_font(name, view.title_font, 13, boss.title.replace("-", "- "), room)
        name.configure(wraplength=room, font=font, text=whole_words(name, font, boss.title, room))

    names.bind("<Configure>", wrap, add="+")
    detail = tk.Frame(surface.body, bg=fill)
    detail.guide_card_color = fill
    size = view._icon_pixels(22)

    def draw(opened):
        ground = mix_color(fill, theme.text, .1)
        image = arrow_disc(head, size, -1 if opened else 1, ground, ground, theme.text)
        chevron.configure(image=image)
        chevron.image = image

    def fill_detail():
        facts = {(fact.get("label") or {}).get("en"): fact for fact in record.get("facts") or ()}
        grid = tk.Frame(detail, bg=fill)
        grid.guide_card_color = fill
        grid.pack(fill="x", pady=(0, px(6)))
        grid.columnconfigure(1, weight=1)
        surface.boss_facts = []
        for row, key in enumerate(key for key in BOSS_FACTS if key in facts):
            caption = facts[key]["label"].get(language) or key
            value = (facts[key].get("value") or {}).get(language) or ""
            tk.Label(grid, text=caption, anchor="nw", bg=fill, fg=MUTED, font=view.ui_font(9, "bold"), bd=0
                     ).grid(row=row, column=0, sticky="nw", padx=(0, px(10)), pady=(0, px(2)))
            if key == "Resistances":
                # Each element a chip in its colour, wrapping as a whole (Fabi, 18.12.2026: the line broke inside
                # "Lightning 0 %").
                flow = FlowRow(grid, bg=fill, gap=px(4))
                flow.guide_card_color = fill
                flow.grid(row=row, column=1, sticky="ew", pady=(0, px(3)))
                surface.resist_chips = [_chip(view, flow, text, color) for text, color in resist_chips(value)]
            else:
                tk.Label(grid, text=value, anchor="w", justify="left", bg=fill, fg=theme.text, font=view.ui_font(10),
                         bd=0).grid(row=row, column=1, sticky="ew", pady=(0, px(2)))
            surface.boss_facts.append((caption, value))
        line = tk.Frame(detail, bg=fill)
        line.guide_card_color = fill
        line.pack(fill="x")
        surface.boss_page = RoundPill(view, line, label(MAP_CARD_TEXT["boss_page"], language), action, points=9)
        surface.boss_page.pack(side="right")

    def toggle(_event=None):
        surface.boss_open = not surface.boss_open
        if surface.boss_open:
            if not detail.winfo_children():
                fill_detail()
            detail.pack(fill="x", padx=px(10), pady=(0, px(8)))
        else:
            detail.pack_forget()
        draw(surface.boss_open)

    surface.boss_open, surface.boss_name, surface.toggle_boss, surface.boss_head = False, name, toggle, head
    surface.boss_entry = boss
    draw(False)
    for widget in (head, disc, chevron, names, name):
        widget.bind("<ButtonRelease-1>", toggle, add="+")
    # The whole bar is one click target in the game (Fabi, 18.12.2026: "kann man gar nicht anklicken").
    head.invoke = toggle
    return surface


def _section_art(view, card, key):
    """The heading's picture of the game in a dark disc, before the heading's text."""
    art, sign = SECTION_ART[key]
    head = card.sheet_heading.master
    fill = head.cget("bg")
    picture = disc_icon(head, view._icon_pixels(SECTION_ICON), art=art, glyph=sign, color=view.theme.text,
                        ground=mix_color(fill, "#000000", .3))
    mark = tk.Label(head, image=picture, bg=fill, bd=0)
    mark.image = picture
    mark.pack(side="left", padx=(0, view.layout.px(8)), before=card.sheet_heading)
    card.sheet_art = mark
    return mark


def _option_fits(entry, text):
    """Whether a mastery's option is one a tip names: its capitalised words and percentages all stand in the tip's
    English sentence ("60% increased Quantity of Runes found" in the Runes tip, not in the Tablets one)."""
    words = set(re.findall(r"[A-Za-z]+|\d+%", text))
    marks = [word for line in entry["stats"]["en"] for word in re.findall(r"\b[A-Z][a-z]+\b|\d+%", line)]
    return bool(marks) and all(mark in words for mark in marks)


def bonus_state(tree, mine, tip):
    """(state, node, option) of a tip on the map card: "map" for a rule of the map itself; for an Atlas bonus of a
    region "mine" when the own tree holds it (a mastery with this option picked), "other" for a mastery with
    another pick, "missing" without the node; None when the tree is unknown."""
    if not tip.get("regions"):
        return "map", None, None
    if tree is None:
        return None, None, None
    region, group = tip["regions"][0], tip.get("group")
    node = next((ident for ident, where in tree.regions.items() if where == region
                 and (tree.group(ident) == group if group else not tree.group(ident))), None)
    if node is None:
        return None, None, None
    if mine is None or node not in mine.nodes:
        return "missing", node, None
    if not group:
        return "mine", node, None
    option = mine.choices.get(node)
    entry = tree.choice(node, option)
    return ("mine" if entry and _option_fits(entry, tip["text"]["en"]) else "other"), node, option


def tip_art(tip):
    """The picture of a bonus: a strongbox for the Strongbox rules, else the supply's Atlas goal."""
    from poe2_atlas_tree import GOAL_BY_KEY
    if "strongbox" in tip["id"] or tip["id"].endswith("-adept"):
        return STRONGBOX_ART
    goal = GOAL_BY_KEY.get(tip["supply"])
    return goal.icon if goal else MAP_ART


def bonus_card(view, sheet, map_id, tips, language, level, regions):
    """"Boni auf dieser Map" (Fabi, 18.12.2026): every bonus a map can give, what of it the own Atlas tree holds
    first, "1 von 4 aktiv" beside the heading, the regions without known bonuses and the way to the tree."""
    state = atlas_state(view)
    tree = state.tree if state is not None else None
    mine = getattr(state, "mine", None) if state is not None else None
    rows = sorted(((tip, *bonus_state(tree, mine, tip)) for tip in tips),
                  key=lambda row: STATE_ORDER.get(row[1], 4))
    # The region's other Atlas nodes, straight from the tree, after the tips.
    covered = {row[2] for row in rows if row[2]}
    nodes = []
    if tree is not None:
        from poe2_atlas_tree import region_nodes
        for region in regions:
            for ident in region_nodes(tree, region):
                if ident not in covered and ident not in (node for node, _ in nodes):
                    nodes.append((ident, region))
    node_states = [(ident, region, "mine" if mine is not None and ident in mine.nodes else "missing")
                   for ident, region in nodes]
    node_states.sort(key=lambda row: STATE_ORDER.get(row[2], 4))
    if not rows and not node_states:
        return None
    known = [row for row in rows if row[1] is not None] + [(None, state, None, None) for _, _, state in node_states]
    on = sum(row[1] in ("mine", "map") for row in known)
    # A map gives no bonuses of its own: they come from the Atlas (Fabi, 18.12.2026). Only a map with rules of its
    # own (more Strongboxes, what its boss drops) keeps "Boni auf dieser Map".
    own = any(not tip.get("regions") for tip in tips)
    box, body = sheet._section_card(label(MAP_CARD_TEXT["bonuses" if own else "atlas_bonuses"], language),
                                    tone=view.theme.text)
    _section_art(view, box, "bonuses")
    box.sheet_badge = None
    if known:
        box.sheet_badge = _chip(view, box.sheet_heading.master,
                                label(MAP_CARD_TEXT["active"], language).format(on=on, all=len(known)), NEUTRAL)
        box.sheet_badge.pack(side="right")
    box.map_id, box.rows, box.area_level = map_id, [row[0] for row in rows], level
    box.bonus_rows = [_bonus_row(view, body, tip, bonus, node, tree, language, level)
                      for tip, bonus, node, _ in rows]
    box.node_rows = [_node_row(view, body, tree, ident, region, state, language, level,
                               chosen=mine.choices.get(ident) if mine is not None and state == "mine" else None)
                     for ident, region, state in node_states]
    px = view.layout.px
    fill = body.cget("bg")
    nodes = []
    if tree is not None:
        from poe2_atlas_tree import region_nodes
        nodes = list(dict.fromkeys(ident for region in regions for ident in region_nodes(tree, region)))
    # Only the way to the tree under the rows, at the rows' gap: the line naming the regions without known bonuses
    # looked tacked on (Fabi, 18.12.2026).
    box.atlas_link = None
    if nodes:
        foot = tk.Frame(body, bg=fill)
        foot.guide_card_color = fill
        foot.pack(fill="x", pady=(px(CARD_GAP), 0))
        box.atlas_link = RoundPill(view, foot, label(ATLAS_LINK, language), lambda: show_in_atlas(view, nodes),
                                   points=9)
        box.atlas_link.pack(side="right")
    _foldable(view, box, "bonuses")
    return box


def _node_lines(node, game):
    """[(line without the region words, makes monsters harder)] of a node's stats or of one choice."""
    lines = node["stats"].get(game) or node["stats"].get("en") or ()
    english = node["stats"].get("en") or lines
    return [(_tidy(REGION_PHRASE[game].sub("", line)), bool(HARDER_LINE.search(english[index] if index < len(english)
                                                                                else line)))
            for index, line in enumerate(lines)]


def _tidy(line):
    line = re.sub(r"\s{2,}", " ", line).strip()
    return line[:1].upper() + line[1:]


def _node_row(view, parent, tree, ident, region, state, language, level, *, chosen=None):
    """An Atlas node of the map's region as a bonus row: what it gives first (a Mastery: the picked bonus, else how
    many it offers), the region, whether the own tree holds it. Opened (Fabi, 18.12.2026: "Was sind das für 4
    Schnipsel?"): what you get and what gets harder apart, a Mastery's bonuses to pick from, the node's name and the
    way to it in the tree."""
    from poe2_atlas_tree import game_language, region_line
    node = tree.nodes[ident]
    game = game_language(language)
    choices = node.get("choices") or ()
    picked = next((entry for entry in choices if entry["id"] == str(chosen)), None) if chosen is not None else None
    if picked is not None:
        title = _node_lines(picked, game)[0][0]
    elif choices:
        title = label(NODE_TEXT["choices"], language).format(count=len(choices))
    else:
        lines = _node_lines(node, game) or [("", False)]
        title = lines[min(region_line(node, region), len(lines) - 1)][0]
    tip = {"id": f"atlas-node-{ident}", "regions": [region], "level": node.get("level"), "supply": None}

    def detail(holder):
        px = view.layout.px
        fill = holder.cget("bg")
        wrap = max(1, view.layout.width - px(110))
        tk.Label(holder, text=label(NODE_TEXT["node"], language).format(name=tree.name(ident, language)),
                 anchor="w", justify="left", bg=fill, fg=MUTED, font=view.ui_font(9), bd=0, wraplength=wrap
                 ).pack(fill="x", pady=(0, px(4)))

        def heading(text, color):
            tk.Label(holder, text=text, anchor="w", bg=fill, fg=color, font=view.ui_font(9, "bold"), bd=0
                     ).pack(fill="x", pady=(px(2), px(1)))

        def line(text, mark, color, ink=None):
            row = tk.Frame(holder, bg=fill)
            row.guide_card_color = fill
            row.pack(fill="x", pady=(0, px(2)))
            tk.Label(row, text=mark, bg=fill, fg=color, font=view.ui_font(10, "bold"), bd=0, width=2, anchor="n"
                     ).pack(side="left", anchor="n")
            tk.Label(row, text=text, anchor="w", justify="left", bg=fill, fg=ink or view.theme.text,
                     font=view.ui_font(9), bd=0, wraplength=wrap).pack(side="left", fill="x", expand=True)

        if choices:
            heading(label(NODE_TEXT["pick"], language), view.theme.text)
            for entry in choices:
                mine = picked is not None and entry["id"] == picked["id"]
                text = " / ".join(text for text, _ in _node_lines(entry, game))
                if mine:
                    text += f" · {label(NODE_TEXT['picked'], language)}"
                harder = all(hard for _, hard in _node_lines(entry, game))
                line(text, "●" if mine else "○", SUCCESS if mine else HARDER_COLOR if harder else MUTED,
                     SUCCESS if mine else None)
        else:
            lines = _node_lines(node, game)
            gains, harder = [text for text, hard in lines if not hard], [text for text, hard in lines if hard]
            if gains:
                heading(label(NODE_TEXT["gain"], language), SUCCESS)
                for text in gains:
                    line(text, "+", SUCCESS)
            if harder:
                heading(label(NODE_TEXT["harder"], language), HARDER_COLOR)
                for text in harder:
                    line(text, "▲", HARDER_COLOR)
        requires = (node.get("requires") or {}).get(game)
        if requires:
            tk.Label(holder, text=requires, anchor="w", justify="left", bg=fill, fg=MUTED, font=view.ui_font(9),
                     bd=0, wraplength=wrap).pack(fill="x", pady=(px(3), 0))
        foot = tk.Frame(holder, bg=fill)
        foot.guide_card_color = fill
        foot.pack(fill="x", pady=(px(4), 0))
        RoundPill(view, foot, label(ATLAS_LINK, language), lambda: show_in_atlas(view, [ident]), points=9
                  ).pack(side="right")

    art = f"atlas/tree/{node['icon']}" if "icon" in node else None
    return _bonus_row(view, parent, tip, state, ident, tree, language, level, title=title, art=art, detail=detail)


def _bonus_row(view, parent, tip, state, node, tree, language, level, *, title=None, art=None, detail=None):
    """One bonus: its picture, what it gives, the Atlas node, and whether the own tree holds it. Green when it does;
    "ab T11" while the area level of the run is below the level it needs. A click shows the full tip and its
    source."""
    px, theme = view.layout.px, view.theme
    fill = parent.cget("bg")
    lit = state in ("mine", "map")
    tone = mix_color(fill, SUCCESS, .16) if state == "mine" else mix_color(fill, theme.text, .05)
    # The row's own surface colour, so its edge and its content are one colour.
    surface = view._card_surface(tone) if callable(getattr(view, "_card_surface", None)) else tone
    row = view.card_shell(parent, bg=fill, fill=tone, border=surface, radius=px(8), inset=px(1))
    # The first row keeps the heading's distance, each further one the same gap to the row above.
    row.pack(fill="x", pady=(px(CARD_GAP) if parent.pack_slaves() else px(CARD_GAP - 2), 0))
    tone = getattr(row, "fill", tone)
    inner = row.body
    inner.guide_card_color = tone
    line = tk.Frame(inner, bg=tone, cursor="hand2")
    line.guide_card_color = tone
    line.pack(fill="x", padx=px(7), pady=px(5))
    picture = disc_icon(line, view._icon_pixels(40), art=art or tip_art(tip), ground=mix_color(tone, "#000000", .3),
                        shade=1.0 if lit or state is None else .6)
    disc = tk.Label(line, image=picture, bg=tone, bd=0, cursor="hand2")
    disc.image = picture
    disc.pack(side="left", padx=(0, px(8)))
    # The state as a chip on the right, one short word (Fabi, 18.12.2026: "aktiv" and "inaktiv").
    row.status = None
    if state is not None:
        row.status = _chip(view, line, label(MAP_CARD_TEXT[state], language), SUCCESS if state == "mine" else MUTED)
        row.status.pack(side="right", padx=(px(6), 0))
    texts = tk.Frame(line, bg=tone, cursor="hand2", width=1)
    texts.guide_card_color = tone
    texts.pack(side="left", fill="x", expand=True)
    color = SUCCESS if state == "mine" else theme.text if lit or state is None else mix_color(theme.text, tone, .4)
    row.title = tk.Label(texts, text=title or tip_tag(tip, language), anchor="w", justify="left", bg=tone, fg=color,
                         font=view.ui_font(10, "bold"), bd=0, cursor="hand2")
    row.title.pack(fill="x")
    # The region, not the node's name: "Desert Adept" says nothing to a new player (Fabi, 18.12.2026); the name
    # stands in the opened row.
    regions = [label(REGION_LABELS[region], language) for region in tip.get("regions", ()) if region in REGION_LABELS]
    where = label(NODE_TEXT["region"], language).format(name=", ".join(regions)) if regions else ""
    locked = bool(level and tip.get("level") and level < tip["level"])
    if locked:
        where = " · ".join(filter(None, (where, from_tier(tip["level"], language))))
    row.where = tk.Label(texts, text=where, anchor="w", justify="left", bg=tone, fg=MUTED, font=view.ui_font(9), bd=0,
                         cursor="hand2") if where else None
    if row.where is not None:
        row.where.pack(fill="x")
    words = {label_: label_.cget("text").replace(" %", "\u00a0%") for label_ in (row.title, row.where) if label_ is not None}

    def wrap(event):
        # A word wider than the row, such as "Erfahrungspunkte" at large type, goes on below behind a hyphen.
        room = max(1, event.width - 2)  # a label keeps a pixel free on each side
        for label_, said in words.items():
            label_.configure(wraplength=room, text=whole_words(label_, label_.cget("font"), said, room))

    texts.bind("<Configure>", wrap, add="+")
    holder = tk.Frame(inner, bg=tone)
    holder.guide_card_color = tone

    def toggle(_event=None):
        if holder.winfo_manager():
            holder.pack_forget()
            return
        if not holder.winfo_children():
            detail(holder) if detail else _tip_row(view, holder, tip, language)
        holder.pack(fill="x", padx=px(7), pady=(0, px(5)))
    for widget in (line, disc, texts, row.title, row.where, row.status):
        if widget is not None:
            widget.bind("<ButtonRelease-1>", toggle, add="+")
    # The row's line is one click target in the game; its opened details keep their own links.
    line.invoke = toggle
    row.tip, row.state, row.node, row.locked, row.toggle, row.details = tip, state, node, locked, toggle, holder
    row.line = line
    return row


def players_card(view, sheet, map_id, tips_store, language, report, level=None):
    """"Spieler sagen" (Fabi, 18.12.2026): what players reported often enough as chips, how many reports there are,
    and in the map "Melden ›", which opens the report card under it."""
    px = view.layout.px
    card, body = sheet._section_card(label(MAP_CARD_TEXT["players"], language), tone=view.theme.text)
    _section_art(view, card, "players")
    card.map_id = map_id
    fill = body.cget("bg")
    found = tips_store.community_supplies(map_id)
    reports = tips_store.counts(map_id).get("reports", 0)
    card.chips = []
    if found:
        flow = FlowRow(body, bg=fill, gap=px(5))
        flow.guide_card_color = fill
        flow.pack(fill="x", pady=(px(CARD_GAP - 2), 0))
        for kind, _count in found:
            card.chips.append(_chip(view, flow, label(REPORT_LABELS[kind], language),
                                    MUTED if kind in LOW_REPORTS else SUCCESS))
        note = label(MAP_CARD_TEXT["reports"], language).format(count=reports)
    elif reports:
        note = label(MAP_CARD_TEXT["few_count"], language).format(count=reports)
    else:
        note = label(MAP_CARD_TEXT["few"], language)
    card.note = tk.Label(body, text=note, anchor="w", justify="left", bg=fill, fg=MUTED, font=view.ui_font(9), bd=0)
    card.note.pack(fill="x", padx=px(2), pady=(px(CARD_GAP if found else CARD_GAP - 2), 0))
    card.report_card = card.report_button = None
    if report:
        def open_report():
            # The open report stays open while the HUD draws the page again (view.map_report_open).
            shown = card.report_card
            if shown is not None and shown.winfo_exists():
                if shown.winfo_manager():
                    shown.pack_forget()
                    view.map_report_open = None
                else:
                    shown.pack(fill="x", padx=px(4), pady=(0, px(6)), after=card)
                    view.map_report_open = map_id
                return
            advice = map_advice(view, map_id, level)
            card.report_card = render_map_report(view, sheet, map_id, ask=getattr(advice, "ask", ()) or ())
            if card.report_card is not None:
                card.report_card.pack_configure(after=card)
                view.map_report_open = map_id
        head = card.sheet_heading.master
        card.report_button = RoundPill(view, head, label(MAP_CARD_TEXT["report"], language), open_report, points=9)
        card.report_button.pack(side="right")
        if view.__dict__.get("map_report_open") == map_id:
            open_report()
    _foldable(view, card, "players")
    return card


def closed_cards(view):
    """The folded cards of the map page, for every map: kept in the settings ("map_cards_closed"), so a restart shows
    them as they were left. Without an app that saves (previews, tests) only in the view."""
    app = getattr(view, "app", None)
    if getattr(app, "save_preferences", None) is None:
        return set(view.__dict__.get("map_cards_closed") or ())
    saved = (getattr(app, "prefs", None) or {}).get("map_cards_closed")
    return {key for key in FOLDED_CARDS if key in saved} if isinstance(saved, (list, tuple)) else set()


def keep_closed_cards(view, closed):
    save = getattr(getattr(view, "app", None), "save_preferences", None)
    if save is None:
        view.map_cards_closed = set(closed)
    else:
        save(map_cards_closed=sorted(closed))


def _foldable(view, card, key):
    """The heading folds the card's content away and back (Fabi, 18.12.2026: "sollte immer einklappbar sein"); the
    choice holds for every map and stays after a restart (closed_cards). Both start open."""
    px = view.layout.px
    head, body = card.sheet_heading.master, card.sheet_body
    fill = head.cget("bg")
    size = view._icon_pixels(18)
    chevron = tk.Label(head, bg=fill, bd=0, cursor="hand2")
    right = [widget for widget in head.pack_slaves() if widget.pack_info().get("side") == "right"]
    chevron.pack(side="right", padx=(px(6), 0), **({"before": right[0]} if right else {}))
    # The heading takes what the chip and the chevron leave, and a second line where that is too narrow (23.12.2026:
    # at 150 % "1 von 15 aktiv" lost its round ends).
    title = card.sheet_heading
    title.pack_forget()
    title.pack(side="left", fill="x", expand=True)
    title.bind("<Configure>", lambda event: title.configure(wraplength=max(1, event.width)), add="+")

    def draw():
        opened = key not in closed_cards(view)
        ground = mix_color(fill, view.theme.text, .1)
        image = arrow_disc(head, size, -1 if opened else 1, ground, ground, view.theme.text)
        chevron.configure(image=image)
        chevron.image = image
        if opened and not body.winfo_manager():
            body.pack(fill="x", padx=px(8), pady=(0, px(6)))
        elif not opened and body.winfo_manager():
            body.pack_forget()
        head.pack_configure(pady=(px(6), px(2) if opened else px(6)))
        card.folded = not opened

    def toggle(_event=None):
        keep_closed_cards(view, closed_cards(view) ^ {key})
        draw()

    # Each part of the heading is a click target of its own: "Melden ›" beside them keeps its own click.
    for widget in (card.sheet_heading, getattr(card, "sheet_art", None), chevron):
        if widget is not None:
            widget.configure(cursor="hand2")
            widget.bind("<ButtonRelease-1>", toggle, add="+")
            widget.invoke = toggle
    card.toggle_fold, card.fold_chevron = toggle, chevron
    draw()

def map_advice(view, map_id, level=None):
    """The map advice for the Atlas planner's goal (poe2_map_advice), None when it cannot be told."""
    from poe2_map_advice import Strategy, advise, strategy_from_state
    tips_store = map_tips(view)
    state = atlas_state(view)
    try:
        strategy = strategy_from_state(state) if state is not None else Strategy()
        return advise(map_id, strategy, view.app.language, tips=tips_store.for_map(map_id) if tips_store else (),
                      reports=tips_store.community_supplies(map_id) if tips_store else (),
                      states=(), level=level, tree=state.tree if state is not None else None)
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        logging.warning("Map-Beratung für %s nicht möglich: %s", map_id, error)
        return None


def atlas_state(view):
    """The Atlas tree's state the Endgame page and the planner share, None without the Endgame page."""
    endgame = getattr(view, "endgame", None)
    return endgame.atlas_state() if callable(getattr(type(endgame), "atlas_state", None)) else None


def show_in_atlas(view, nodes):
    """The Atlas tree page with these nodes ringed (the Atlas tree first, else the league tree they are in)."""
    state = atlas_state(view)
    if state is None or not nodes:
        return
    from poe2_atlas_tree import MAIN_TREE
    tree = state.tree
    subtree = MAIN_TREE if any(tree.tree_of(ident) == MAIN_TREE for ident in nodes) else tree.tree_of(nodes[0])
    state.choose_subtree(subtree, highlight=[ident for ident in nodes if tree.tree_of(ident) == subtree])
    view.open_atlas_tab("tree")


def region_chips(view, sheet, record, caption, language):
    """The Atlas regions of a map's header card as chips (caption None: under its name, else as a fact row) (Fabi, 18.12.2026: "Was ist Desert, Faridun City?"): the
    hover card says how many maps lie in the region, which Atlas nodes name it and which of them the own tree holds;
    a click shows those nodes in the Atlas tree. False when a region is not one of the map lexicon."""
    from poe2_atlas_tree import region_maps, region_nodes
    fact = next((fact for fact in record.get("facts") or ()
                 if (fact.get("label") or {}).get("en") == "Atlas regions"), None)
    if not fact:
        return False
    regions = [region for region in re.split(r", | and ", (fact.get("value") or {}).get("en", "")) if region]
    found = [region_maps(region) for region in regions]
    if not regions or not all(found):
        return False
    state = atlas_state(view)
    chips, previews = [], []
    for region, (labels, count) in zip(regions, found):
        name = label(labels, language)
        nodes = region_nodes(state.tree, region) if state else ()
        lines = [label(REGION_TEXT["count"], language).format(count=count)]
        if region == BREACH_REGION:
            name, lines = label(REGION_TEXT["breach"], language), [label(REGION_TEXT["breach_note"], language)]
        if nodes:
            names = list(dict.fromkeys(state.tree.name(ident, language) for ident in nodes))
            shown = ", ".join(names[:REGION_NAMES_SHOWN]) + (" …" if len(names) > REGION_NAMES_SHOWN else "")
            lines.append(label(REGION_TEXT["nodes"], language).format(names=shown))
            own = list(dict.fromkeys(state.tree.name(ident, language) for ident in nodes if ident in state.mine.nodes))
            if own:
                lines.append(label(REGION_TEXT["own"], language).format(names=", ".join(own)))
            lines.append(label(REGION_TEXT["click"], language))
        chips.append((name, NEUTRAL, (lambda nodes=nodes: show_in_atlas(view, list(nodes))) if nodes else None))
        previews.append((name, " ".join(lines), None, None))
    if caption is None:
        # Fabi (18.12.2026, Stand 2): the regions as plain chips under the map's name.
        made = sheet.header_chips(chips)
    else:
        made = sheet.fact_chips(caption, chips)
    for chip, region, preview in zip(made, regions, previews):
        chip.region_name, chip.preview = region, preview
        chip.detail_at_point = lambda x, y, preview=preview: (preview[0], preview)
        view.app.term_tips.register(chip)
    return bool(made)


def render_map_report(view, sheet, map_id, ask=()):
    """What the player noticed in this map (Fabi, 18.12.2026): up to MAX_DROP_REPORTS drops that came more often,
    the monsters, the layout and the boss each on a scale of three, and an optional note for the team, sent
    anonymously once per map and day. Steps the website does not count yet stay dim; the note asks to unlock the
    overlay while it cannot take the keyboard. The scales of ASKED_RATINGS come only when the map advice asks for
    them (ask): Abyss where its list has no row."""
    tips_store = map_tips(view)
    if tips_store is None:
        return None
    language = view.app.language
    english = language == "en"
    px, theme = view.layout.px, view.theme
    card, body = sheet._section_card("What did you notice here?" if english else "Was ist dir hier aufgefallen?",
                                     tone="info", icon="checklist")
    card.map_id = map_id
    fill = body.cget("bg")
    accepted, most = tips_store.accepted()
    card.buttons, card.chosen, card.ratings = {}, [], {}
    done = tips_store.reported_today(map_id)

    def heading(parent, text, top=4):
        caption = tk.Label(parent, text=text, anchor="w", bg=fill, fg=MUTED, font=view.ui_font(8, "bold"), bd=0,
                           padx=px(4))
        caption.pack(fill="x", pady=(px(top), px(3)))
        return caption

    def say(text, tone=MUTED):
        status.configure(text=text, fg=tone)

    def count(drops=None, ratings=None):
        return len(report_kinds(card.chosen if drops is None else drops,
                                card.ratings if ratings is None else ratings, accepted))

    def toggle(kind):
        chosen = card.chosen
        if kind in chosen:
            chosen.remove(kind)
        elif len(chosen) >= MAX_DROP_REPORTS or count(drops=[*chosen, kind]) > most:
            say(f"At most {MAX_DROP_REPORTS} drops." if english and len(chosen) >= MAX_DROP_REPORTS else
                f"Höchstens {MAX_DROP_REPORTS} Drops." if len(chosen) >= MAX_DROP_REPORTS else
                f"At most {most} points." if english else f"Höchstens {most} Punkte.")
            return
        else:
            chosen.append(kind)
        for name, button in card.buttons.items():
            button.set(selected=name in chosen)
        sync()

    def rate(scale, kind, refused=False):
        if refused:
            say("The website counts this from its next update." if english else
                "Das zählt die Website erst nach ihrem nächsten Update.")
            return False
        ratings = {**card.ratings, scale: kind}
        if kind and count(ratings=ratings) > most:
            say(f"At most {most} points." if english else f"Höchstens {most} Punkte.")
            return False
        if kind:
            card.ratings[scale] = kind
        else:
            card.ratings.pop(scale, None)
        sync()
        return True

    heading(body, "DROPS · MORE THAN USUAL, UP TO 3" if english else "DROPS · MEHR ALS SONST, BIS ZU 3", top=0)
    drops = FlowRow(body, bg=fill, gap=px(5))
    drops.guide_card_color = fill
    drops.pack(fill="x", padx=px(4))
    for kind in DROP_REPORTS:
        card.buttons[kind] = RoundPill(view, drops, label(DROP_PILLS[kind], language), lambda kind=kind: toggle(kind),
                                       points=9, toggle=True)
    heading(body, "THE MAP" if english else "DIE MAP", top=8)
    scales = tk.Frame(body, bg=fill)
    scales.guide_card_color = fill
    scales.pack(fill="x", padx=px(4))
    step_font = view.ui_font(9, "bold")
    step = max(step_font.measure(label(word, language)) for steps in RATING_STEPS.values() for word in steps) + 2 * px(12)
    card.scales = {}
    for index, scale in enumerate(scale for scale in RATINGS if scale not in ASKED_RATINGS or scale in ask):
        tk.Label(scales, text=label(RATING_LABELS[scale], language), anchor="w", bg=fill, fg=theme.text,
                 font=view.ui_font(9, "bold"), bd=0).grid(row=index, column=0, sticky="w", padx=(0, px(10)),
                                                          pady=(0, px(4)))
        allowed = [kind for kind in RATINGS[scale] if kind in accepted or kind == RATINGS[scale][1]]
        card.scales[scale] = RatingScale(view, scales, scale, language, step, rate, allowed)
        card.scales[scale].grid(row=index, column=1, sticky="w", pady=(0, px(4)))
    heading(body, "YOUR OWN NOTE (OPTIONAL, ONLY THE TEAM READS IT)" if english else
            "EIGENE BEOBACHTUNG (OPTIONAL, LIEST NUR DAS TEAM)", top=6)
    note = tk.StringVar(card)
    placeholder = tk.StringVar(card, value=label(LOCKED_NOTE, language))
    field = mix_color(fill, theme.text, .07)
    entry = tk.Entry(body, textvariable=note, font=view.ui_font(10), bg=field, fg=theme.text,
                     insertbackground=theme.text, relief="flat", highlightthickness=1, disabledbackground=field,
                     readonlybackground=field, disabledforeground=mix_color(theme.text, fill, .45),
                     highlightbackground=mix_color(fill, theme.edge, .8),
                     highlightcolor=mix_color(theme.active, theme.text, .15))
    round_off(entry, px(8))
    entry.card_backdrop_color = theme.control
    entry.pack(fill="x", padx=px(4), ipady=px(3))
    # The HUD takes the keyboard only while the player types here.
    entry.bind("<ButtonRelease-1>", lambda _event: entry.focus_force() if not card.locked_view else None, add="+")
    # In the game a click on the field reaches it through the HUD's click window.
    entry.invoke = lambda: entry.focus_force() if not card.locked_view else None
    entry.bind("<Return>", lambda _event: send() or "break")
    actions = tk.Frame(body, bg=fill)
    actions.guide_card_color = fill
    actions.pack(fill="x", padx=px(4), pady=(px(8), 0))
    send_button = RoundPill(view, actions, "Send" if english else "Melden", lambda: send(), primary=True)
    send_button.pack(side="left")
    counter = tk.Label(actions, anchor="e", bg=fill, fg=MUTED, font=view.ui_font(8), bd=0)
    counter.pack(side="right")
    status = tk.Label(body, anchor="w", justify="left", bg=fill, fg=MUTED, font=view.ui_font(8), bd=0, padx=px(4))
    status.pack(fill="x", pady=(px(4), 0))
    status.bind("<Configure>", lambda event: status.configure(wraplength=max(1, event.width - px(8))))
    hint = ("Anonymous, one report per map and day. From 10 reports the Runbook shows it as a tip." if english else
            "Anonym, eine Meldung pro Map und Tag. Ab 10 Meldungen zeigt das Runbook es als Tipp an.")

    def limit(*_):
        text = note.get()
        if len(text) > NOTE_LIMIT:
            note.set(text[:NOTE_LIMIT])
        sync()
    watch(entry, note, limit)

    def ready():
        return bool(count() or clean_note(note.get())) and not card.sending and not done

    def sync():
        size = len(note.get())
        counter.configure(text=f"{size}/{NOTE_LIMIT}" if size else "")
        send_button.set(enabled=ready())

    def sync_lock():
        """The note takes the keyboard only while the overlay is unlocked (Fabi, 18.12.2026)."""
        if not entry.winfo_exists():
            return
        card.locked_view = bool(getattr(view.app, "click_through", False))
        if card.locked or card.locked_view:
            entry.configure(textvariable=placeholder if card.locked_view and not note.get() else note,
                            state="disabled")
        else:
            entry.configure(textvariable=note, state="normal")

    def thanks(kinds):
        named = ", ".join(label(REPORT_LABELS[kind], language) for kind in kinds if kind in REPORT_LABELS)
        if not named:
            return ("Your note reached the team today. Thank you!" if english
                    else "Deine Notiz ist heute angekommen. Danke!")
        return f"Reported today: {named}. Thank you!" if english else f"Heute gemeldet: {named}. Danke!"

    def lock():
        card.locked = True
        for button in card.buttons.values():
            button.set(enabled=False)
        for scale in card.scales.values():
            scale.set_enabled(False)
        sync_lock()
        send_button.set(enabled=False)

    def unlock():
        card.locked = False
        for button in card.buttons.values():
            button.set(enabled=True)
        for scale in card.scales.values():
            scale.set_enabled(True)
        sync_lock()
        sync()

    def finish(result, kinds):
        nonlocal done
        card.sending = False
        if not card.winfo_exists():
            return
        if result in ("sent", "today"):
            done = kinds or ("note",)
            say(thanks(done), view.section_color(SUCCESS))
            lock()
            return
        say("Sending did not work. Try again later." if english else
            "Senden hat nicht geklappt. Versuch es später noch einmal.")
        unlock()

    def send():
        kinds, text = tuple(report_kinds(card.chosen, card.ratings, accepted)), clean_note(note.get())
        if card.sending or done or not (kinds or text):
            return
        card.sending = True
        lock()
        say("Sending …" if english else "Wird gesendet …")

        results = []
        card.sender = Thread(target=lambda: results.append(tips_store.report(map_id, kinds, language, note=text)),
                             name="map-report", daemon=True)
        card.sender.start()

        def sent():
            # A card drawn anew meanwhile reads the day's report from the log.
            if card.winfo_exists():
                finish(results[0] if results else "failed", kinds)
        wait_for(view, "report", card.sender, sent, delay=100)

    card.sending = card.locked = card.locked_view = False
    card.note, card.entry, card.status, card.send, card.toggle, card.rate = note, entry, status, send, toggle, rate
    card.send_button, card.ready, card.sync_lock = send_button, ready, sync_lock
    view.__dict__.setdefault("lock_watchers", {})["map_report"] = sync_lock
    if done:
        say(thanks(done), view.section_color(SUCCESS))
        lock()
    else:
        say(hint)
        sync_lock()
        sync()
    return card


def _map_disc(view, parent, map_id):
    """The map's own screenshot for its line in the search; without one the line has no disc."""
    shot = map_screenshot(map_id)
    return photo_disc(parent, shot, view._icon_pixels(26)) if shot else None


def render_supply_group(view, parent, supply, query=""):
    """The search group "Maps with many …" for a search of a supply or a base: the maps first, then a hint how the
    data grows."""
    tips_store = map_tips(view)
    if tips_store is None:
        return None
    language = view.app.language
    english = language == "en"
    px = view.layout.px
    refresh_counts(view, tips_store)
    box = tk.Frame(parent, bg=view.hud_bg)
    box.pack(fill="x", pady=(0, px(6)))
    view.pack_message(box, label(MANY_LABELS[supply], language), points=10, font=view.ui_font(10, "bold"))
    rows = tips_store.maps_for(supply, query)[:SEARCH_ROWS]
    box.rows, box.supply = rows, supply
    for map_id, tip in rows:
        title = map_title(view, map_id)
        row, _ = view.lookup_row(box, title, lambda map_id=map_id: open_map_card(view, map_id), "", NEUTRAL,
                                 image=_map_disc(view, box, map_id), subtitle=tip_text(tip, language), **row_badge(tip, language))
        row.tip = tip
    for rule in tips_store.general(supply)[:2]:
        tip = {"supply": supply, "text": rule["text"], "badge": "verified", "source": rule["source"], "count": 0,
               "id": rule["id"], "items": rule["items"], "patch": rule["patch"]}
        _tip_row(view, box, tip, language)
    if not rows:
        view.pack_message(box, "No map is known for this yet. Report on the map card what you notice in a map." if english
                          else "Dazu ist noch keine Map bekannt. Melde auf der Map-Karte, was dir in einer Map auffällt.",
                          tone="muted", points=9)
    return box


def search_tips(tips_store, map_id):
    """The tips a search of a map's name shows: what holds for this map itself. The Atlas masteries of its region hold
    for 15 to 40 maps alike and stand on the map card (Fabi, 18.12.2026: "Flotsam" showed three of them as large
    cards, "total plain und nicht nützlich")."""
    return [tip for tip in tips_store.for_map(map_id) if not tip.get("regional")]


def maps_for_query(view, query):
    """Maps with tips of their own whose name the search names ("jade isles", "Jadeinseln"), at most two, in the order
    of their names. Fabi (18.12.2026): tips like the one a search for "rakiata" shows belong to every search that has
    them."""
    tips_store = map_tips(view)
    wanted = " ".join(str(query or "").casefold().split())
    if tips_store is None or len(wanted) < 4:
        return []
    lexicon = view.app.website_lexicon()
    known = dict.fromkeys(map_id for tip in tips_store.verified["tips"] for map_id in tip["maps"])
    with tips_store.lock:
        community = tips_store.community
    known.update(dict.fromkeys((community or {}).get("maps", {})))
    found = []
    for map_id in known:
        titles = ((lexicon.get(map_id) or {}).get("title") or {}).values()
        if any(wanted in " ".join(str(title).casefold().split()) for title in titles) and search_tips(tips_store,
                                                                                                         map_id):
            found.append(map_id)
    return sorted(found, key=lambda map_id: map_title(view, map_id))[:2]


def render_map_query_group(view, parent, query):
    """The search group "Map tips" for a search of a map's name: one row per map, its tips' short tags in one line,
    that opens the map card with the whole sentences (Fabi, 18.12.2026: a card per tip took the whole search). None
    when the search names no map with tips of its own."""
    tips_store = map_tips(view)
    maps = maps_for_query(view, query)
    if not maps:
        return None
    language = view.app.language
    px = view.layout.px
    refresh_counts(view, tips_store)
    box = tk.Frame(parent, bg=view.hud_bg)
    box.pack(fill="x", pady=(0, px(6)))
    view.pack_message(box, "Map tips" if language == "en" else "Map-Tipps", points=10, font=view.ui_font(10, "bold"))
    box.rows, box.maps = [], maps
    for map_id in maps:
        tips = search_tips(tips_store, map_id)[:SEARCH_ROWS]
        # "Tipp · Reservoir", like "Price · …": the map's own search result keeps its plain name.
        many = len(tips) > 1
        title = (("Tips · " if many else "Tip · ") if language == "en" else ("Tipps · " if many else "Tipp · ")
                 ) + map_title(view, map_id)
        row, _ = view.lookup_row(box, title, lambda map_id=map_id: open_map_card(view, map_id), "", NEUTRAL,
                                 image=_map_disc(view, box, map_id), subtitle=" · ".join(tip_tag(tip, language) for tip in tips),
                                 **row_badge(tips[0], language))
        row.tips = tips
        box.rows += [(map_id, tip) for tip in tips]
    return box


def tip_frequency(prefs):
    value = prefs.get("map_tip_frequency")
    return value if value in TIP_FREQUENCIES else "often"


def hub_tip(view, zone_key, rng=random):
    """The tip of this visit to a hideout or town, chosen once per visit and by chance: every second visit at most
    ("often"), every fifth ("less"). Tips about items the market pays well for come up more often."""
    tips_store = map_tips(view)
    state = view.__dict__.setdefault("map_tip_visit", {"zone": None, "visits": 0, "tip": None, "closed": False,
                                                       "shown": [], "worth": None})
    if state["zone"] != zone_key:
        state.update(zone=zone_key, closed=False, tip=None, worth=None)
        if zone_key is None:
            return None
        state["visits"] += 1
        due = rng.random() < TIP_CHANCES[tip_frequency(view.app.prefs)]
        if tips_store is not None and due:
            price_of = price_lookup(view)
            state["tip"] = tips_store.random_tip(rng, state["shown"], price_of=price_of)
            if state["tip"]:
                state["shown"] = [*state["shown"], state["tip"][1]["id"]][-12:]
                state["worth"] = tip_worth(state["tip"][1], price_of) if price_of else None
    if zone_key is None or state["closed"] or tip_frequency(view.app.prefs) == "off":
        return None
    return state["tip"]


def render_hub_tip(view, parent, zone_key):
    """A short tip about a map in the hideout or town, in the lexicon's card: the map as a link, the tip with its
    badges, "To the map card", "Fewer tips" and close."""
    chosen = hub_tip(view, zone_key)
    if not chosen:
        return None
    map_id, tip = chosen
    language = view.app.language
    english = language == "en"
    px = view.layout.px
    card, body = _sheet(view, parent)._section_card(tip_heading(tip, language), tone="gold", icon="endgame")
    fill = body.cget("bg")

    def fewer():
        frequency = tip_frequency(view.app.prefs)
        view.app.save_preferences(map_tip_frequency="less" if frequency == "often" else "off")
        close()

    def close():
        view.map_tip_visit["closed"] = True
        view.update(view.app.state, force=True)

    head = card.sheet_heading.master
    close_button = tk.Button(head, text="✕", command=close, cursor="hand2", font=view.ui_font(10, "bold"), bd=0,
                             relief="flat", overrelief="flat", highlightthickness=0, padx=px(4), pady=0, bg=fill,
                             fg=MUTED, activebackground=fill, activeforeground=view.theme.text)
    close_button.pack(side="right")
    worth = view.map_tip_visit.get("worth")
    _tip_row(view, body, tip, language, title=map_title(view, map_id), action=lambda: open_map_card(view, map_id),
             worth=worth)
    actions = FlowRow(body, bg=fill, gap=px(6))
    actions.guide_card_color = fill
    actions.pack(fill="x", padx=px(4), pady=(px(4), px(2)))
    # Grey: the page's one main button stands at its foot (Fabi, 22.12.2026).
    round_pill(view, actions, "To the map card ›" if english else "Zur Map-Karte ›", lambda: open_map_card(view, map_id),
               view.theme.accent)
    fewer_label = ("Fewer tips" if english else "Weniger Tipps") if tip_frequency(view.app.prefs) == "often" else (
        "No more tips" if english else "Keine Tipps mehr")
    round_pill(view, actions, fewer_label, fewer, MUTED)
    card.tip, card.map_id, card.fewer, card.close, card.close_button = tip, map_id, fewer, close, close_button
    return card
