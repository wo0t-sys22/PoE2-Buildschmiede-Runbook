"""The Well of Souls in the endgame (Fabi's choice on L124/L130, 19.12.2026): when the character stands there in the
endgame, the area page shows one endgame page instead of the campaign's guide. Its head tile like a map's with the
Atlas quest Abyssal Power, the Well helper as a tip one can hide, the market of what the Well is about (Heart of the
Well identified and unidentified, the two Abyss omens, Preserved and Ancient bones) and Vessel of Kulemak at the foot.

This module holds what needs no Tk: whether the Well is the endgame one, the prices and their words. The page is
poe2_well_endgame_view.WellEndgameMixin.
"""
from __future__ import annotations

from datetime import date, datetime

from poe2_overlay_base import zone_key

WELL = zone_key("The Well of Souls")
# The Well's areas in the client log: the pinnacle (area level 79/82) is always the endgame; the hub has level 22 in
# the campaign and in the endgame alike.
PINNACLE = "abyss_pinnacle"
ENDGAME_LEVEL = 65

# Prices of the Well's market, by their English names (client 1.0.0.5.2). The omens come from Ritual into the Abyss
# market (poe2_market.BORROWED_ROWS); Preserved Cranium and Vertebrae have no Ancient form and stay out.
OMENS = ("Omen of Light", "Omen of Abyssal Echoes")
BONE_KINDS = ("Preserved", "Ancient")
BONES = ("Rib", "Jawbone", "Collarbone")
# The Heart's prices from the night run's probes (poe2_price_rules.probe): identified and unidentified differ much
# (Fabi, 19.12.2026: "Das kann nämlich stark abweichen").
HEART = "Heart of the Well"
HEART_PROBES = (("identified", "brunnen/heart/identifiziert"), ("unidentified", "brunnen/heart/unidentifiziert"))
HEART_ART = "preview/unique/heart-of-the-well"
DIVINE, CHAOS, EXALTED = "Divine Orb", "Chaos Orb", "Exalted Orb"

# The page's words. Game names: German as the German client writes them, hybrid with the English ones (Regelwerk §3).
TEXT = {
    "title": ("Der Brunnen der Seelen", "The Well of Souls", "The Well of Souls"),
    "tags": ("Abgrund · Akt 2", "Brunnen der Seelen · Abyss · Akt 2", "Abyss · Act 2"),
    "quest": ("Atlas-Quest", "Atlas-Quest", "Atlas quest"),
    "quest_name": ("Macht des Abgrunds", "Abyssal Power", "Abyssal Power"),
    "helper": ("Brunnen-Helfer", "Brunnen-Helfer", "Well helper"),
    "helper_text": (
        "Item in den Brunnen legen, „Enthüllen“ klicken, dann {hotkey}: Der Helfer liest die 3 Angebote und zeigt, "
        "welches sich lohnt.",
        "Item in den Well legen, „Reveal“ klicken, dann {hotkey}: Der Helfer liest die 3 Angebote und zeigt, welches "
        "sich lohnt.",
        "Put the item in the well, click \"Reveal\", then {hotkey}: the helper reads the 3 offers and shows which one "
        "pays."),
    # Where no key reads the offers (Linux): the helper opens from the price check, {hotkey} its key.
    "helper_by_hand": (
        "Maus auf das Item im Brunnen, {hotkey}: Der Helfer geht auf. „Enthüllen“ klicken und die 3 Angebote im Helfer "
        "anklicken, er zeigt, welches sich lohnt.",
        "Maus auf das Item im Well, {hotkey}: Der Helfer geht auf. „Reveal“ klicken und die 3 Angebote im Helfer "
        "anklicken, er zeigt, welches sich lohnt.",
        "Point at the item in the well and press {hotkey}: the helper opens. Click \"Reveal\", then pick the 3 offers in "
        "the helper, it shows which one pays."),
    "helper_pill": ("{hotkey} · Angebote lesen", "{hotkey} · Angebote lesen", "{hotkey} · read offers"),
    "hide_tip": ("Tipp nicht mehr anzeigen", "Tipp nicht mehr anzeigen", "Don't show this tip"),
    "market": ("Marktlage", "Marktlage", "Market"),
    "heart": ("Herz des Abgrunds", "Heart of the Well", "Heart of the Well"),
    "identified": ("identifiziert", "Identified", "identified"),
    "unidentified": ("nicht identifiziert", "Unidentified", "unidentified"),
    "Omen of Light": ("Omen des Lichts", "Omen of Light", "Omen of Light"),
    "Omen of Abyssal Echoes": ("Omen der abgründigen Echos", "Omen of Abyssal Echoes", "Omen of Abyssal Echoes"),
    # The client knows no name for the three bones but their class; PoE2DB lists them as "Ancient Bones" on its Abyss
    # page, so "Bones" for all three (Fabi, 19.12.2026, L130).
    "Preserved": ("Erhaltene Knochen", "Preserved Bones", "Preserved Bones"),
    "Ancient": ("Uralte Knochen", "Ancient Bones", "Ancient Bones"),
    "Rib": ("Rippe", "Rib", "Rib"),
    "Jawbone": ("Kieferknochen", "Jawbone", "Jawbone"),
    "Collarbone": ("Schlüsselbein", "Collarbone", "Collarbone"),
    "no_price": ("noch kein Preis", "noch kein Preis", "no price yet"),
    "loading": ("Marktpreise werden geladen …", "Marktpreise werden geladen …", "Loading market prices …"),
    "offline": ("Ohne Verbindung zur Buildschmiede gibt es keine Marktpreise.",
                "Ohne Verbindung zur Buildschmiede gibt es keine Marktpreise.",
                "Market prices need the connection to Buildschmiede."),
    "today": ("Marktpreise von heute, {time}", "Marktpreise von heute, {time}", "Market prices of today, {time}"),
    "yesterday": ("Marktpreise von gestern, {time}", "Marktpreise von gestern, {time}",
                  "Market prices of yesterday, {time}"),
    "day": ("Marktpreise vom {day}, {time}", "Marktpreise vom {day}, {time}", "Market prices of {day}, {time}"),
    "prices": ("Abgrund-Preise ›", "Abyss-Preise ›", "Abyss prices ›"),
    "campaign": ("Kampagnenseite ›", "Kampagnenseite ›", "Campaign page ›"),
}
LANGUAGES = ("de", "hybrid", "en")


def say(key, language, **values):
    words = TEXT[key]
    return words[LANGUAGES.index(language) if language in LANGUAGES else 1].format(**values)


def well_in_endgame(status, last_level=0, endgame_mode=False):
    """Whether the character stands at the Well of Souls in the endgame, from the client log's location
    (server.get_location_status). The pinnacle is always the endgame. At the hub, whose level is 22 either way: a map,
    an endgame boss or the Ziggurat since the game's login, else the level of this session's last level-up from 65 on,
    else the last level known (checked on 109 visits of the hub in Fabi's log: 79 could be told, none wrongly)."""
    if zone_key(status.get("zone") or "") != WELL:
        return False
    if str(status.get("area_id") or "").casefold() == PINNACLE or (status.get("area_level") or 0) >= ENDGAME_LEVEL:
        return True
    if endgame_mode or any(len(step) > 1 and step[1] for step in status.get("zone_trail") or ()):
        return True
    level = status.get("character_level") or last_level or 0
    return int(level) >= ENDGAME_LEVEL


def price_parts(value, per_divine, language):
    """(number, currency) of a price in Divine Orbs as the HUD writes it (Fabi, 20.12.2026: one rule for all the
    Runbook's prices): in the unit poe2_price_summary.shown_price reads it in, Divine Orbs from one, below that Chaos
    Orbs, below that Exalted Orbs, but 1,4 Chaos Orbs as 20 Exalted Orbs rather than "1"; its number by
    poe2_market.format_price, Exalted and Chaos Orbs whole, Divine Orbs with one decimal, "<0,1", German separators.
    `per_divine` {unit: how many of it one Divine Orb buys} (divine_rates) or a number of Exalted Orbs. The currency
    stands as its picture behind the number, never as a word (Fabi, 19.12.2026)."""
    from poe2_market import format_price
    from poe2_price_summary import shown_price

    rates = per_divine if isinstance(per_divine, dict) else {EXALTED: per_divine or 0}
    worth = {DIVINE: 1.0, **{unit: 1 / rate for unit, rate in rates.items() if rate and rate > 0}}
    amount, unit = shown_price(value, DIVINE, worth)
    return format_price(amount, language, unit), unit


def market_values(snapshot):
    """{English name: value in Divine Orbs} of the Well's omens and bones in an Abyss market snapshot."""
    wanted = {*OMENS, *(f"{kind} {bone}" for kind in BONE_KINDS for bone in BONES)}
    found = {}
    if snapshot is None:
        return found
    for row in snapshot.rows:
        if row.name in wanted and row.name not in found and not row.historical:
            value = snapshot.quote(row, DIVINE)
            if value:
                found[row.name] = value
    return found


def per_divine(snapshot):
    """Exalted Orbs per Divine Orb of a snapshot, None without the rate."""
    if snapshot is None:
        return None
    divine, exalted = snapshot.rate(DIVINE), snapshot.rate(EXALTED)
    return divine / exalted if divine and exalted else None


def divine_rates(snapshot):
    """{"Exalted Orb": …, "Chaos Orb": …}: how many of each one Divine Orb buys by a snapshot's rates, for
    price_parts; the units without a rate left out, None without any."""
    divine = snapshot.rate(DIVINE) if snapshot is not None else None
    if not divine:
        return None
    return {unit: divine / rate for unit in (EXALTED, CHAOS) if (rate := snapshot.rate(unit))} or None


def heart_prices():
    """{"identified": Divine Orbs, "unidentified": …} from the night run's probes, without the ones not searched."""
    import poe2_price_rules as rules

    found = {}
    for state, key in HEART_PROBES:
        probe = rules.probe(key)
        if probe is not None and probe[0]:
            found[state] = probe[0]
    return found


def stand(timestamp, language, today=None):
    """The market's stand in the player's words: "Marktpreise von heute, 10:33" (Fabi, 19.12.2026: no "Trade-Proben",
    no "Abyss-Markt der Website")."""
    if not timestamp:
        return ""
    when = datetime.fromtimestamp(timestamp)
    today = today or date.today()
    clock = when.strftime("%H:%M")
    if when.date() == today:
        return say("today", language, time=clock)
    if (today - when.date()).days == 1:
        return say("yesterday", language, time=clock)
    day = when.strftime("%d %b") if language == "en" else when.strftime("%d.%m.")
    return say("day", language, day=day.lstrip("0"), time=clock)


__all__ = ["BONES", "BONE_KINDS", "HEART", "HEART_ART", "OMENS", "divine_rates", "heart_prices", "market_values",
           "per_divine", "price_parts", "say", "stand", "well_in_endgame"]
