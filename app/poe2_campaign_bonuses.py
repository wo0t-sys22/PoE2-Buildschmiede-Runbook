"""The permanent bonuses of the whole campaign, for the Runbook's list of them (poe2_campaign_book draws it).

permanent_bonuses lists the rows of the guide with their checklist IDs. bonus_page makes the list's page of them
(Fabi, 23.12.2026): the bonus is what counts, not the way to it. Rows that belong to one bonus stand together, each
with its own tick as before: the clan relics belong to the charm slot, the Final Letter to Shambrin's book. No Tk.
"""

from __future__ import annotations

import re

from poe2_language import CATALOG, area_label, display_label
from poe2_overlay_base import area_clues, campaign_layout_id
from poe2_shared_content import campaign_section_rows

BONUS_HEADING = "Permanenter Bonus"
CAMPAIGN_BONUSES = ("Dauerhafte Boni", "Permanente Boni", "Permanent bonuses")
# The lookup subcategory of the campaign that shows the list.
CAMPAIGN_BONUS_PAGE = "bonuses"

# The way to the Orok Poison: a row of the area's layout, for the guide lists only the draught among the bonuses.
POISON = "run:a3-venom-layout"
# A bonus one brings something for: its check -> the checks of what to bring.
PARTS = {
    "route:a2-titans-altar": ("run:a2-bone-pits-relic", "run:a2-keth-relic"),
    "run:a2-caravan-letter": ("route:a2-deshar-letter",),
    "run:a3-town-poison": (POISON,),
    "route:a3-aggorat": ("route:a3-utzaal-heart",),
    "run:a4-shark-blessing": ("route:a4-whakapanu",),
}
# One tick for the same thing in another area: Servi's draught stands in town and in the Venom Crypts, the Kabala
# Clan Relic drops in the Lost City too (as poe2_focus_act2 and poe2_focus_act3 read them).
SAME = {
    "run:a3-town-poison": ("route:a3-venom-servi",),
    "run:a2-keth-relic": ("run:a2-lost-city-relic",),
}
# What the page needs besides the rows the guide lists as bonuses.
FOUND = (POISON, "run:a2-lost-city-relic")
POINTS, SPIRIT, CHOICE = "points", "spirit", "choice"
# What a bonus gives, by the words of its English text.
KINDS = (
    ("weapon set", POINTS), ("spirit", SPIRIT), ("cold resistance", "cold"), ("fire resistance", "fire"),
    ("lightning resistance", "lightning"), ("maximum life", "life"), ("maximum mana", "mana"),
    ("charm slot", "charm"), ("ascendancy", "ascendancy"),
)
# The sum at the head of the page, in this order; MORE is what no number adds up.
SUM_KINDS = (POINTS, SPIRIT, "life", "mana", "fire", "cold", "lightning", "charm")
MORE = "more"
SUM_NAMES = {
    POINTS: ("Waffenset-Punkte", "Weapon Set Points", "Weapon Set Points"), SPIRIT: ("Wille", "Spirit", "Spirit"),
    "life": ("Leben", "Life", "Life"), "mana": ("Mana", "Mana", "Mana"),
    "fire": ("Feuerwiderstand", "Fire Resistance", "Fire Resistance"),
    "cold": ("Kältewiderstand", "Cold Resistance", "Cold Resistance"),
    "lightning": ("Blitzwiderstand", "Lightning Resistance", "Lightning Resistance"),
    "charm": ("Phiolenplatz", "Charm Slot", "Charm Slot"), MORE: ("Weitere Boni", "Weitere Boni", "More bonuses"),
}
# Shorter than the guide's words where these name the same thing.
NAMES = {
    POINTS: ("+2 Waffenset-Punkte", "+2 Weapon Set Points", "+2 Weapon Set Points"),
    "run:a3-town-poison": ("Giftgemisch nach Wahl", "Venom Draught nach Wahl", "Venom Draught of your choice"),
    "route:a4-hinekora-mana": ("5 % maximales Mana", "5 % Maximum Mana", "5% Maximum Mana"),
    "run:a5-waterwheel": ("5 % maximales Leben", "5 % Maximum Life", "5% Maximum Life"),
}
# Who or what gives the bonus where the area's way (poe2_campaign_way) names something else: its name there or in
# three languages, and its picture ("" for the area's).
SOURCES = {
    "run:freythorn-reward": ("boss:king-mists", "campaign/boss:king-mists"),
    "run:a2-caravan-letter": ("term.shambrin", "campaign/act2.letter"),
    "route:a2-keth-kabala": ("boss:kabala", "campaign/boss:kabala"),
    "run:a3-town-poison": ("act3.servi", "campaign/act3.servi"),
    POISON: ("act3.poison", "campaign/act3.poison"),
    "route:a3-chaos-trial": (("4 Runden und Boss", "4 Runden und Boss", "4 rounds and boss"), "campaign/rounds"),
    "route:a3-ignagduk": ("boss:ignagduk", "campaign/boss:ignagduk"),
    "route:a3-aggorat": ("act3.altar", "campaign/act3.altar"),
    "route:a4-omniphobia": ("boss:omniphobia", ""),
    "route:a4-prison": ("boss.forael", "campaign/act4.key"),
    "run:a4-halls-tattoos": (("Drei Prüfungen", "Drei Prüfungen", "Three tests"), ""),
    "run:a5-waterwheel": ("npc.elwynian", "campaign/npc.elwynian"),
    "run:a5-arena-book": ("npc.cedrus", "campaign/npc.cedrus"),
    "run:a5-crypt-spirit": ("Blighted Crypt", "campaign/quest_item.gemcrust_skull"),
    "run:a5-den-book": ("", ""),
    "run:a6-oriana-book": ("act6.oriana", ""),
    "run:a6-beast-book": ("doryani", ""),
}
# What one chooses from, in the words of the guide's detailed text (tests/test_campaign_bonuses.py compares them):
# (whose lesson or tattoo it is, the choice).
CHOICES = {
    "route:a2-titans-altar": (
        ("", ("30 % Phiolenfüllungen", "30 % Charm Charges", "30% Charm Charges")),
        ("", ("30 % Phiolen-Wirkdauer", "30 % Charm Effect Duration", "30% Charm Effect Duration"))),
    "run:a3-town-poison": (
        ("", ("25 % Betäubungsschwelle", "25 % Stun Threshold", "25% stun threshold")),
        ("", ("30 % Schwelle für elementare Beeinträchtigungen", "30 % Elemental Ailment Threshold",
              "30% elemental ailment threshold")),
        ("", ("25 % Manaregenerationsrate", "25 % Mana Regeneration Rate", "25% mana regeneration rate"))),
    "route:a4-prison": (
        ("", ("30 % Lebenswiederherstellung durch Lebensfläschchen", "30 % Life Recovery durch Life Flasks",
              "30% Life Recovery from life flasks")),
        ("", ("30 % Manawiederherstellung durch Manafläschchen", "30 % Mana Recovery durch Mana Flasks",
              "30% Mana Recovery from mana flasks"))),
    "run:a4-halls-tattoos": (
        ("Tawhoa", ("+5 Geschick oder +5 % Blitzwiderstand", "+5 Dexterity oder +5 % Lightning Resistance",
                    "+5 Dexterity or +5% Lightning Resistance")),
        ("Tasalio", ("+5 Intelligenz oder +5 % Kältewiderstand", "+5 Intelligence oder +5 % Cold Resistance",
                     "+5 Intelligence or +5% Cold Resistance")),
        ("Ngamahu", ("+5 Stärke oder +5 % Feuerwiderstand", "+5 Strength oder +5 % Fire Resistance",
                     "+5 Strength or +5% Fire Resistance"))),
    "run:a4-shark-blessing": (
        ("Kaom", ("30 % Rüstung, Ausweichen und Energieschild", "30 % Armour, Evasion und Energy Shield",
                  "30% Armour, Evasion and Energy Shield")),
        ("Rakiata", ("15 % Rüstung gegen Elementarschaden, Abwendungswert, schnellere Energieschildaufladung",
                     "15 % Armour gegen Elemental Damage, Deflection Rating, schnellerer Energy Shield Recharge",
                     "15% Armour against Elemental Damage, Deflection Rating, faster Energy Shield Recharge"))),
}
# The guide's detailed text ends with where one changes the choice later (its last sentence).
CHANGEABLE = ("route:a2-titans-altar", "route:a4-prison", "run:a4-shark-blessing")
# What one brings can be handed in at another place later, as the last sentence about it says.
HAND_IN = {"run:a4-shark-blessing": "route:a4-whakapanu"}
TEXT = {
    "of": ("{done} von {total}", "{done} von {total}", "{done} of {total}"),
    "missed": ("{count} fehlt", "{count} fehlt", "{count} missing"),
    "missed_many": ("{count} fehlen", "{count} fehlen", "{count} missing"),
    "act": ("Akt {number}", "Akt {number}", "Act {number}"),
    "intro": ("Hak hier oder auf der Gebietsseite ab, beides zählt. Ein Klick auf einen Bonus zeigt den Weg.",
              "Hak hier oder auf der Gebietsseite ab, beides zählt. Ein Klick auf einen Bonus zeigt den Weg.",
              "Tick a bonus here or on its area page, both count. A click on a bonus shows the way."),
    "open": ("Gebiet öffnen", "Gebiet öffnen", "Open area"),
    "choose": ("Zur Wahl", "Zur Wahl", "Your choice"),
    "change": ("Später änderbar", "Später änderbar", "Can be changed later"),
    "hand_in": ("Auch später am Steg", "Auch später am Steg", "Also later on the docks"),
    "bring": ("Mitbringen", "Mitbringen", "Bring along"),
    "whole": ("Ausführlich", "Ausführlich", "In detail"),
    "done": ("Geholt", "Geholt", "Collected"),
    "todo": ("Noch offen", "Noch offen", "Still open"),
    "none": ("Keine dauerhaften Boni verfügbar.", "Keine dauerhaften Boni verfügbar.",
             "No permanent bonuses available."),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def act_label(act, language):
    return text("act", language, number=act.removeprefix("Act "))


def permanent_bonuses(state, index, language, catalog=CATALOG, *, found=()):
    """The permanent bonuses in campaign order, each once: act, area key and name, its check, its compact text (what
    to do, in a few words) and its detailed one. A bonus that two areas share by one check stays with the first of
    them, "also" names the others. found: checks outside the bonuses to list as well."""
    layouts = catalog.get("areaLayouts", {})
    seen, bonuses = {}, []

    def listed(section, row):
        return section["heading"] == BONUS_HEADING or row.get("checkId") in found

    for act, areas in index.items():
        for area, name in areas.items():
            layout = layouts.get(campaign_layout_id(catalog, name, area_clues(state, name)))
            if not layout or "sections" not in layout:
                continue
            details = {row.get("checkId"): row.get(language) or row.get("hybrid")
                       for section, _, rows in campaign_section_rows(layout, "basis")
                       for row in rows if listed(section, row)}
            for section, _, rows in campaign_section_rows(layout, "veteran"):
                for row in rows:
                    check, text = row.get("checkId"), row.get(language) or row.get("hybrid")
                    if not check or not text or not listed(section, row):
                        continue
                    if check in seen:
                        seen[check]["also"].append((act, area))
                        continue
                    seen[check] = {"act": act, "area": area, "name": name, "check": check, "text": text,
                                   "detail": details.get(check) or text, "also": []}
                    bonuses.append(seen[check])
    return bonuses


def bonus_status(bonus, checked, acts, current_act):
    """"done" once its check is ticked, "missed" while the player is already in a later act, else "open"."""
    if checked.get(bonus["check"]):
        return "done"
    if current_act in acts and bonus["act"] in acts and acts.index(bonus["act"]) < acts.index(current_act):
        return "missed"
    return "open"


def bonus_statuses(bonuses, checked, acts, current_act):
    """The status of each bonus. A run that ticks none of them does not use the ticks for bonuses, so nothing of an
    earlier act counts as missed there."""
    tracking = any(checked.get(bonus["check"]) for bonus in bonuses)
    return [status if tracking or status != "missed" else "open"
            for status in (bonus_status(bonus, checked, acts, current_act) for bonus in bonuses)]


# The page ------------------------------------------------------------------------------------------------------------
def ticked(check, checked):
    """Whether the check or one that says the same in another area is ticked."""
    return any(checked.get(same) for same in (check, *SAME.get(check, ())))


def bonus_kind(gain):
    """(kind, how much) of an English gain: "+2 Weapon Set Passive Skill Points" -> ("points", 2)."""
    words = gain.casefold()
    amount = re.search(r"\d+", words)
    return next((kind for part, kind in KINDS if part in words), CHOICE), int(amount.group()) if amount else 0


def way_steps(text, gain, choices=()):
    """The compact text as steps: "Beira besiegen → Head … benutzen → +10 % Cold Resistance" without the gain at its
    end, which stands above them, and without a step that only names the choices, which stand below, or a bare
    "Benutzen" after it."""
    amount = re.match(r"\+\d+|\d+", gain)
    steps = []
    for step in text.split(" → "):
        if any(who and who in step for who, _words in choices) or choices and step.casefold() in ("benutzen", "use"):
            continue
        pieces = [piece for piece in step.split(" · ")
                  if not (amount and re.match(rf"\+?{re.escape(amount.group().lstrip('+'))}\b", piece))]
        if pieces:
            steps.append(" · ".join(pieces))
    return tuple(step[:1].upper() + step[1:] for step in steps)


def detail_steps(text):
    """The sentences of the detailed text."""
    return tuple(re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])", text))


def _source(check, name, language):
    """(name, picture) of who or what gives the bonus; the picture is "" where only the area's shows it."""
    from poe2_campaign_art import station_art
    from poe2_campaign_way import _name, way

    if check in SOURCES:
        ref, art = SOURCES[check]
        if isinstance(ref, tuple):
            return display_label(ref, language), art
        return (_name(ref)[language] if ref else ""), art
    stations = [station for station in way(name, language)
                if station["bonus"] and check in (station["check"], *station["also"])]
    return (stations[-1]["name"], station_art(stations[-1])) if stations else ("", "")


def _row(bonus, language):
    """What a row of the page shows of a bonus, without its state."""
    from poe2_campaign_short import area_bonuses

    check, name = bonus["check"], bonus["name"]
    known = {key: next((row for row in area_bonuses(name, key) if row["check"] == check), {})
             for key in {language, "en"}}
    gains = {key: row.get("gain", "") for key, row in known.items()}
    kind, amount = bonus_kind(gains["en"] or bonus["text"])
    gain = gains[language] or bonus["text"]
    short = NAMES.get(check) or (NAMES[POINTS] if (kind, amount) == (POINTS, 2) else None)
    source, art = _source(check, name, language)
    choices = tuple((who, display_label(words, language)) for who, words in CHOICES.get(check, ()))
    value = re.match(r"\+?\d+(?:\s?%)?", gain)
    value = re.sub(r"\s?%", "%" if language == "en" else " %", value.group()) if value else ""
    return {"id": check, "act": bonus["act"], "area": bonus["area"], "name": name,
            "title": display_label(short, language) if short else gain, "kind": kind, "amount": amount,
            "value": value, "place": area_label(name, language), "source": source, "art": art,
            "steps": known[language].get("steps") or way_steps(bonus["text"], gain, choices),
            "detail": bonus["detail"], "parts": (), "choices": choices,
            "change": detail_steps(bonus["detail"])[-1] if check in CHANGEABLE else "", "hand_in": ""}


def _part(bonus, language):
    """What one brings for a bonus, by its own name: the row of the Final Letter names the points of the book, the
    one of the Orok Poison the way to it."""
    row = _row(bonus, language)
    return {**row, "title": row["source"]} if row["kind"] == POINTS or row["id"] == POISON else row


def bonus_rows(bonuses, language):
    """The bonuses of permanent_bonuses as rows of the page: what one brings for a bonus stands inside its row, a
    second row for the same thing is left out. A bonus stands where its last part is found."""
    known = {bonus["check"]: bonus for bonus in bonuses}
    inside = {part: whole for whole, parts in PARTS.items() if whole in known for part in parts}
    twice = {same for check, others in SAME.items() if check in known for same in others}
    rows = []
    for position, bonus in enumerate(bonuses):
        check = bonus["check"]
        if check in inside or check in twice:
            continue
        row = _row(bonus, language)
        parts = [part for part in PARTS.get(check, ()) if part in known]
        row["parts"] = tuple(_part(known[part], language) for part in parts)
        for entry in (row, *row["parts"]):
            entry["areas"] = tuple(area for same in (entry["id"], *SAME.get(entry["id"], ())) if same in known
                                   for area in ((known[same]["act"], known[same]["area"]), *known[same]["also"]))
        if HAND_IN.get(check) in parts:
            row["hand_in"] = detail_steps(known[HAND_IN[check]]["detail"])[-1]
        last = max([position, *(at for at, other in enumerate(bonuses) if other["check"] in parts)])
        rows.append((last, position, row))
    return [row for _last, _position, row in sorted(rows, key=lambda entry: entry[:2])]


def bonus_page(state, index, language, checked, current_act, *, act=None):
    """The page: how many bonuses are there and collected, the sum of what they give and the bonuses by act with
    their state. act is the one unfolded, "" for none, None for the one the player is in, else the first with an open
    bonus."""
    rows, acts = bonus_rows(permanent_bonuses(state, index, language, found=FOUND), language), tuple(index)
    checks = {row["id"]: ticked(row["id"], checked) for row in rows}
    statuses = bonus_statuses([{"act": row["act"], "check": row["id"]} for row in rows], checks, acts, current_act)
    for row, status in zip(rows, statuses):
        row["status"] = status
        # Whoever has the bonus brought what it takes.
        row["parts"] = tuple({**part, "status": "done" if status == "done" or ticked(part["id"], checked) else "open"}
                             for part in row["parts"])
    if act is None:
        waiting = [row["act"] for row in rows if row["status"] != "done"]
        act = current_act if any(row["act"] == current_act for row in rows) else waiting[0] if waiting else ""
    return {
        "rows": rows, "done": sum(row["status"] == "done" for row in rows), "total": len(rows),
        "sums": bonus_sums(rows, language),
        "acts": [{"act": key, "label": act_label(key, language), "open": key == act, "rows": shown,
                  "done": sum(row["status"] == "done" for row in shown),
                  "missed": sum(row["status"] == "missed" for row in shown)}
                 for key in acts if (shown := [row for row in rows if row["act"] == key])],
    }


def area_signs(rows):
    """The bonuses each area has a part in: {(act, area): [{"id", "kind", "art", "status", "title", "note"}]}. That is
    where a bonus is given and where one finds what to bring for it."""
    signs = {}

    def add(area, entry, kind, note):
        signs.setdefault(area, []).append({**{key: entry[key] for key in ("id", "art", "status", "title")},
                                           "kind": kind, "note": note})

    for row in rows:
        found = {area for part in row["parts"] for area in part["areas"]}
        for part in row["parts"]:
            for area in part["areas"]:
                add(area, part, "", row["title"])
        for area in row["areas"]:
            if area not in found:  # Servi's draught has a tick in the Venom Crypts too, where its poison is
                add(area, row, row["kind"], row["source"])
    return signs


def bonus_sums(rows, language):
    """The fields of the sum: a kind each and the bonuses no number adds up together."""
    kinds = {kind: [row for row in rows if row["kind"] == kind] for kind in SUM_KINDS}
    kinds[MORE] = [row for row in rows if row["kind"] not in SUM_KINDS]
    return [bonus_sum(kind, found, language) for kind, found in kinds.items() if found]


def bonus_sum(kind, rows, language):
    """What the ticked bonuses of a kind add up to: {"kind", "name", "value", "got"}. Points and Spirit name the
    whole too, the choices how many there are; the others show what one of them gives. "have" and "lack" name each
    bonus by its place, with its number where they differ."""
    got = [row for row in rows if row["status"] == "done"]
    if kind == MORE:
        value = f"{len(got)} / {len(rows)}"
    elif kind in (POINTS, SPIRIT):
        value = f"{sum(row['amount'] for row in got)} / {sum(row['amount'] for row in rows)}"
    else:
        value = " · ".join(row["value"] for row in got or rows)
    alike = len({row["value"] for row in rows}) == 1

    def named(row):
        return row["title"] if kind == MORE else row["place"] if alike else f"{row['value']} · {row['place']}"

    return {"kind": kind, "name": display_label(SUM_NAMES[kind], language), "value": value, "got": bool(got),
            "rows": tuple(rows), "have": tuple(named(row) for row in got),
            "lack": tuple(named(row) for row in rows if row["status"] != "done")}
