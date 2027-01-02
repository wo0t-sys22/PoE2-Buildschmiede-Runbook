"""The learned price rules: what the night runs read from GGG's Trade API about what raises an item's price, each
rule with its evidence. Plain data, no Tk; tools/preis_rechenkern.py collects, tools/preis_regeln.py writes
poe2_price_rules.json, the price check (poe2_price_verdict) and the Well of Souls helper (poe2_well_*) read it.

Fabi, 19.12.2026: the price check must not guess. A reason the Runbook gives for a price names what it saw: which
searches, how many listings, when. Where no night run checked a modifier, the Runbook says so instead of claiming that
buyers look for it.

A rule compares the floors of two searches that differ in one thing: physical against total DPS of the same number, a
third flat attack modifier against two, a further rune socket. The floor of a search is where its listings start
without lures (poe2_price_verdict.assess), in Divine Orbs at the exchange rate of the night.

    evidence = dps_evidence("weapon.dagger", "pdps", 480)
    evidence.factor          # 11.3: physical DPS daggers start 11 times higher than total DPS daggers of that DPS
    evidence.text("de")      # "Dolche ab 540 Phys-DPS starten bei 34 Div, ab 540 Gesamt-DPS bei 3 Div (Stand 19.12.)."
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
import gzip
import json
import math
from pathlib import Path

from poe2_language import pair_text

RULES_PATH = Path(__file__).with_name("poe2_price_rules.json")
# Flat added attack damage (trade stat ids, 1.0): physical, fire, cold and lightning.
FLAT_ATTACK = frozenset(("explicit.stat_3032590688", "explicit.stat_1573130764", "explicit.stat_4067062424",
                         "explicit.stat_1754445556"))
# Item classes as a sentence names them: (German plural, English plural).
CLASS_NAMES = {
    "weapon.dagger": ("Dolche", "Daggers"), "weapon.spear": ("Speere", "Spears"),
    "weapon.warstaff": ("Kampfstäbe", "Quarterstaves"), "weapon.bow": ("Bögen", "Bows"),
    "weapon.crossbow": ("Armbrüste", "Crossbows"), "weapon.onemace": ("Einhandstreitkolben", "One Hand Maces"),
    "weapon.twomace": ("Zweihandstreitkolben", "Two Hand Maces"), "weapon.claw": ("Klauen", "Claws"),
    "weapon.flail": ("Flegel", "Flails"), "weapon.onesword": ("Einhandschwerter", "One Hand Swords"),
    "weapon.twosword": ("Zweihandschwerter", "Two Hand Swords"), "weapon.oneaxe": ("Einhandäxte", "One Hand Axes"),
    "weapon.twoaxe": ("Zweihandäxte", "Two Hand Axes"), "accessory.ring": ("Ringe", "Rings"),
    "accessory.amulet": ("Amulette", "Amulets"), "accessory.belt": ("Gürtel", "Belts"),
    "armour.gloves": ("Handschuhe", "Gloves"), "armour.quiver": ("Köcher", "Quivers"),
    "armour.boots": ("Stiefel", "Boots"), "armour.helmet": ("Helme", "Helmets"),
    "armour.chest": ("Körperrüstungen", "Body Armours"), "armour.focus": ("Fokusse", "Foci"),
    "weapon.wand": ("Zauberstäbe", "Wands"), "weapon.staff": ("Stäbe", "Staves"),
    "jewel": ("Juwelen", "Jewels"), "armour.shield": ("Schilde", "Shields"),
    "armour.buckler": ("Faustschilde", "Bucklers"), "weapon.talisman": ("Talismane", "Talismans"),
    "weapon.sceptre": ("Zepter", "Sceptres"), "weapon.trap": ("Fallen", "Traps"),
}
DPS_NAMES = {"pdps": ("Phys-DPS", "physical DPS"), "edps": ("Ele-DPS", "elemental DPS"),
             "dps": ("Gesamt-DPS", "total DPS")}
# A rise in price by this factor per tenth more of a value makes the value steep: the search compares a narrower span.
STEEP, STEEPER = 1.5, 2.0
CONFIDENCE = {"hoch": ("belegt", "well supported"), "mittel": ("ein Beleg", "one check"),
              "niedrig": ("wenige Angebote", "few listings")}


@dataclass(frozen=True)
class Evidence:
    """A rule as the views tell it: its factor, how sure it is and the sentence that names what was seen."""
    kind: str
    category: str
    factor: float
    confidence: str
    checked: str
    rule: dict

    def text(self, language="de"):
        words = rule_text(self.rule, language, self.checked)
        return pair_text(words, words, language)


@lru_cache(maxsize=1)
def _data():
    try:
        return json.loads(RULES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# A rule seen this many days ago speaks less surely; past STALE it is left out (R11: markets move, a night run merges
# older nights' probes it did not search again). Counted to today, so the file of an old Runbook ages, too (L96); to
# the file's newest night where the computer's clock is behind it.
AGING, STALE = 14, 30
LOWER = {"hoch": "mittel", "mittel": "niedrig", "niedrig": "niedrig"}


def _day(text):
    try:
        return date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def _today():
    return date.today()


def rules():
    """Every rule of the file, as dicts; aged ones a step less sure, stale ones left out."""
    data = _data()
    newest = _day(data.get("checked", ""))
    if newest and (today := _today()):
        newest = max(newest, today)
    found = []
    for rule in data.get("rules", ()):
        if not isinstance(rule, dict):
            continue
        seen = _day(rule.get("checked", ""))
        age = (newest - seen).days if newest and seen else 0
        if age > STALE:
            continue
        if age > AGING:
            rule = {**rule, "confidence": LOWER.get(rule.get("confidence"), "niedrig")}
        found.append(rule)
    return tuple(found)


def checked():
    """The date of the night run the rules come from, "" without a file."""
    return str(_data().get("checked", ""))


def _evidence(rule):
    return Evidence(rule["kind"], rule["category"], float(rule.get("factor", 1)), rule.get("confidence", "niedrig"),
                    rule.get("checked") or checked(), rule)


def _class_name(category, language):
    """An item class as the game names it: German in German, English in Hybrid and English (Regelwerk §3)."""
    names = CLASS_NAMES.get(category)
    if names is None:
        return category.partition(".")[2] or category
    return names[language != "de"]


def _date(text, language):
    parts = text.split("-")
    if len(parts) != 3:
        return text
    return f"{int(parts[2])}.{int(parts[1])}." if language != "en" else f"{parts[1]}/{parts[2]}"


# How the rules' sentences write a currency; the price check's text shows each one's picture in place of its word.
SHORT = {"Divine Orb": "Div", "Chaos Orb": "Chaos", "Exalted Orb": "Ex"}


def price_short(value, language, per_divine=None, chaos_per_divine=None):
    """A value in Divine Orbs as a short price, as the rules' sentences write it; `per_divine` Exalted Orbs and
    `chaos_per_divine` Chaos Orbs per Divine Orb where the value comes from today's rates rather than the night's
    (review, 19.12.2026)."""
    return _price(value, language, per_divine, chaos_per_divine)


def _price(value, language, per_divine=None, chaos_per_divine=None):
    """A floor in Divine Orbs as a short price at the night's rates, as the price check writes a price
    (poe2_price_summary.shown_price): Div from one, below that Chaos from one, below that Ex, always in a number that
    keeps the price ("10 Ex", not "1 Chaos" for 1,43). A night that kept no Chaos rate (before 19.12.2026) writes
    Exalted Orbs below one Divine Orb, as before."""
    from poe2_price_summary import price_text, shown_price
    data = _data()
    if not per_divine:
        per_divine, chaos_per_divine = data.get("exalted_per_divine"), data.get("chaos_per_divine")
    rates = {"Divine Orb": 1, "Exalted Orb": per_divine, "Chaos Orb": chaos_per_divine}
    amount, unit = shown_price(value, "Divine Orb", {name: 1 / float(rate) for name, rate in rates.items() if rate})
    return f"{price_text(amount, language, unit)} {SHORT[unit]}"


def rule_text(rule, language="de", when=""):
    """The sentence of a rule: what the two searches found and the day it was seen. How the runs worked it out stays
    out of the Runbook (Fabi, 22.12.2026: "keine internen Rechenkernerklärungen"); a tolerance has no sentence."""
    english = language == "en"
    name = _class_name(rule["category"], language)
    date = _date(when or rule.get("checked") or checked(), language)
    kind = rule["kind"]
    if kind == "tolerance":
        return ""
    if kind == "probe":
        # Another session's search (rechenkern-auftraege.json): its own words and its floor (review, 19.12.2026).
        about, floor, total = rule.get("about") or rule.get("key", ""), _price(rule["floor"], language), rule.get("total")
        if english:
            return f"{about}: from {floor} ({rule.get('count', 0)} of {total} listings, Trade, {date})."
        return f"{about}: ab {floor} ({rule.get('count', 0)} von {total} Angeboten, Trade, {date})."
    floor, against = _price(rule["floor"], language), _price(rule["floor_against"], language)
    source = (f"as of {date}" if english else f"Stand {date}") if date else "Trade"
    if kind == "dps":
        value = rule["value"]
        with_name, against_name = (DPS_NAMES[rule["stat"]][english], DPS_NAMES[rule["against"]][english])
        if english:
            return (f"{name} with {value} {with_name} start at {floor}, with {value} {against_name} at {against} "
                    f"({source}).")
        return f"{name} ab {value} {with_name} starten bei {floor}, ab {value} {against_name} bei {against} ({source})."
    if kind == "flat":
        have = rule["have"]
        if english:
            return (f"{name} with {have + 1} good flat attack modifiers (tier 3 or better) start at {floor}, with "
                    f"{have} at {against} ({source}).")
        return (f"{name} mit {have + 1} guten Flat-Angriffsmods (T3 oder besser) starten bei {floor}, mit {have} bei "
                f"{against} ({source}).")
    if kind == "flat-open":
        have = rule["have"]
        if english:
            return (f"{name} with {have} good flat attack modifiers and an open prefix start at {floor}, without the "
                    f"open prefix at {against} ({source}).")
        return (f"{name} mit {have} guten Flat-Angriffsmods und freiem Präfix starten bei {floor}, ohne freies Präfix "
                f"bei {against} ({source}).")
    if kind == "flat-any":
        # Flat attack modifiers of any tier: found raising nothing on rings (19.12.2026), said as seen.
        have = rule["have"]
        if rule.get("open"):
            if english:
                return (f"{name} with {have} flat attack modifiers of any tier and an open prefix start at {floor}, "
                        f"without the open prefix at {against} ({source}).")
            return (f"{name} mit {have} Flat-Angriffsmods beliebiger Stufe und freiem Präfix starten bei {floor}, "
                    f"ohne freies Präfix bei {against} ({source}).")
        if english:
            return (f"{name} with {have + 1} flat attack modifiers of any tier start at {floor}, with {have} at "
                    f"{against} ({source}).")
        return (f"{name} mit {have + 1} Flat-Angriffsmods beliebiger Stufe starten bei {floor}, mit {have} bei "
                f"{against} ({source}).")
    if kind == "sockets":
        have = rule["have"]
        if english:
            return (f"Normal {name.lower()} with {have + 1} rune sockets start at {floor}, with {have} at {against} "
                    f"({source}).")
        return f"Normale {name} mit {have + 1} Sockeln starten bei {floor}, mit {have} bei {against} ({source})."
    if kind == "kombi":
        need, below = _need_text(rule.get("need") or (), language), _need_text(rule.get("need_against") or (), language)
        if english:
            other = f"with {below} at {against}" if below else f"any rare from {against}"
            return f"{name} with {need} start at {floor}, {other} ({source})."
        other = f"mit {below} bei {against}" if below else f"alle seltenen ab {against}"
        return f"{name} mit {need} starten bei {floor}, {other} ({source})."
    if kind == "slope":
        stat = DPS_NAMES.get(rule["stat"], (rule["stat"], rule["stat"]))[english]
        if english:
            return (f"{name} with {rule['value_high']} {stat} start at {floor}, with {rule['value']} at {against} "
                    f"({source}).")
        return (f"{name} ab {rule['value_high']} {stat} starten bei {floor}, ab {rule['value']} {stat} bei {against} "
                f"({source}).")
    return ""


# A finding about a DPS level holds for items at that level or above it, and for items a tenth below it; a slope also
# for items up to a quarter above its upper level (review, 19.12.2026: a dagger of 104 physical DPS was told what
# daggers of 540 cost).
BELOW = .9
ABOVE = 1.25


def _acting(rule):
    """Whether a rule may change the search, its reasons and warnings: one that rests on one or two listings, or one
    aged to "niedrig" (rules()), only stays in the file (review, 19.12.2026)."""
    return rule.get("confidence") in ("hoch", "mittel")


def dps_evidence(category, key, value=None):
    """The rule comparing `key` ("pdps", "edps") with total DPS on the class: the highest level the item's `value`
    reaches (BELOW); None where it reaches none. Without `value` the lowest level."""
    found = sorted((rule for rule in rules() if rule.get("kind") == "dps" and rule.get("category") == category
                    and rule.get("stat") == key and _acting(rule)), key=lambda rule: float(rule["value"]))
    if value is not None:
        found = [rule for rule in found if float(value) >= BELOW * float(rule["value"])][-1:]
    return _evidence(found[0]) if found else None


def dps_drives(category, key, value, least):
    """Whether any level the item's `value` reaches (BELOW) found `key` raising the class's price by `least` or more."""
    return any(rule.get("kind") == "dps" and rule.get("category") == category and rule.get("stat") == key
               and _acting(rule) and float(value or 0) >= BELOW * float(rule["value"])
               and float(rule.get("factor") or 0) >= least for rule in rules())


def flat_evidence(category, have):
    """What a further flat attack modifier adds on an item with `have` of them."""
    rule = next((rule for rule in rules() if rule.get("kind") == "flat" and rule.get("category") == category
                 and rule.get("have") == have and _acting(rule)), None)
    return _evidence(rule) if rule else None


def open_prefix_evidence(category, have):
    rule = next((rule for rule in rules() if rule.get("kind") == "flat-open" and rule.get("category") == category
                 and rule.get("have") == have and _acting(rule)), None)
    return _evidence(rule) if rule else None


def socket_evidence(category, have):
    """What a further rune socket adds on a normal base of the class with `have` sockets."""
    rule = next((rule for rule in rules() if rule.get("kind") == "sockets" and rule.get("category") == category
                 and rule.get("have") == have and _acting(rule)), None)
    return _evidence(rule) if rule else None


def slope(category, stat, value=None):
    """The rise of the class's price per tenth more of `stat`, (factor, rule) or None; with the item's `value` only
    where it lies near the levels the night run measured (BELOW, ABOVE)."""
    rule = next((rule for rule in rules() if rule.get("kind") == "slope" and rule.get("category") == category
                 and rule.get("stat") == stat and _acting(rule)), None)
    if rule is None or value is not None and not (
            BELOW * float(rule["value"]) <= float(value) <= ABOVE * float(rule["value_high"])):
        return None
    return float(rule["per10"]), rule


def probe(key):
    """(floor in Divine Orbs, listings it rests on, total listings) of another session's night-run probe by its key
    (Arbeitsfassung/Nachtlauf-*/rechenkern-auftraege.json), None where it was not searched or found no price."""
    rule = next((rule for rule in rules() if rule["kind"] == "probe" and rule.get("key") == key), None)
    return None if rule is None else (rule["floor"], rule["count"], rule.get("total"))


def tolerance_rule(category, stat):
    """The Prüfstand's span for the class's compared DPS (tools/preis_pruefstand.py), None without a sure one."""
    if stat not in DPS_NAMES:
        return None
    return next((rule for rule in rules() if rule.get("kind") == "tolerance" and rule.get("category") == category
                 and rule.get("confidence") in ("hoch", "mittel")), None)


def tolerance(category, stat, default, value=None):
    """The span to search `stat` in, in percent: the one the Prüfstand priced the night's listings best with, else
    narrower where its price rises steeply (Fabi, 19.12.2026: per modifier fixed or with a span instead of a flat
    10 %). `default` where no night run measured it."""
    # Like the night's levels, the learned span holds for the DPS the Prüfstand compared: a dagger of 104 physical
    # DPS keeps the usual one (second review, 19.12.2026). A rule without its range (older files) holds for all.
    learned = tolerance_rule(category, stat)
    if learned is not None and (value is None or "low" not in learned
                                or BELOW * float(learned["low"]) <= float(value) <= ABOVE * float(learned["high"])):
        return int(learned["value"])
    found = slope(category, stat, value)
    if found is None:
        return default
    factor, _ = found
    learned = 3 if factor >= STEEPER else 5 if factor >= STEEP else None
    if learned is None:
        return default
    return learned if default is None else min(default, learned)


def flat_minimums(category):
    """{trade stat id: least value} a flat attack modifier of the class needs to count for the flat rules: the night
    run counted good ones only (tier 3 or better), since rings with three flat modifiers of any tier started at
    1 Exalted Orb, as rings with one did (19.12.2026)."""
    rule = next((rule for rule in rules() if rule.get("kind") == "flat" and rule.get("category") == category
                 and isinstance(rule.get("minimum"), dict)), None)
    return {stat: float(value) for stat, value in rule["minimum"].items()} if rule else {}


def good_flats(category, have):
    """How many of `have` are good flat attack modifiers: a mapping {trade stat id: value} compares the values with
    flat_minimums, a plain collection of ids counts every flat one."""
    minimums = flat_minimums(category)
    if isinstance(have, dict):
        return sum(1 for stat, value in have.items() if stat in FLAT_ATTACK
                   and (value is None or float(value) >= minimums.get(stat, 0)))
    return len(FLAT_ATTACK & set(have))


def combo_gain(category, have, new_id, new_value=None):
    """What adding `new_id` (rolled to `new_value`, if known) to an item with the modifiers `have` (trade stat ids,
    or {id: value}) is worth by the rules: an Evidence, or None where no night run compared it or the new modifier
    is too weak to count."""
    if new_id not in FLAT_ATTACK:
        return None
    if new_value is not None and float(new_value) < flat_minimums(category).get(new_id, 0):
        return None
    return flat_evidence(category, good_flats(category, have))


# ---- combinations of sought-after modifiers (tools/preis_rechenkern.KOMBIS, round 3 of the night run 19.12.2026)

@lru_cache(maxsize=2)
def _stat_names(english):
    """GGG's Trade texts {id: text}, English or German (app/poe2_trade_stats*.json.gz)."""
    name = "poe2_trade_stats.json.gz" if english else "poe2_trade_stats_de.json.gz"
    try:
        with gzip.open(Path(__file__).with_name(name), "rt", encoding="utf-8") as file:
            return dict(json.load(file)["stats"])
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _number(value, language):
    text = f"{float(value):g}"
    return text.replace(".", ",") if language != "en" else text


def _one_need(need, language):
    """One condition of a combination in GGG's Trade words, quoted as the game writes it: German only in German."""
    english = language == "en"
    if "id" in need:
        text = _stat_names(language != "de").get(need["id"]) or need["id"]
        if need.get("min") is not None:
            text = text.replace("#", _number(need["min"], language), 1)
        return f"“{text}”" if english else f"„{text}“"
    count, of = need.get("count", 1), need.get("of") or {}
    if of and set(of) <= FLAT_ATTACK:
        if count == 1:
            return "one good flat attack modifier" if english else "einem guten Flat-Angriffsmod"
        return f"{count} good flat attack modifiers" if english else f"{count} guten Flat-Angriffsmods"
    first = next(iter(of.items()), None)
    if first is None:
        return ""
    shown = _one_need({"id": first[0], "min": first[1]}, language)
    others = len(of) - 1
    if not others:
        return shown
    if english:
        return f"{shown} or {others} similar" if count == 1 else f"{count} of {len(of)} such as {shown}"
    return f"{shown} oder {others} ähnliche" if count == 1 else f"{count} von {len(of)} wie {shown}"


def need_text(values, language):
    """The item's own values {Trade id: value} as a combination names them: „+65% gesamt Elementarwiderstand“."""
    return _need_text([{"id": ident, "min": value} for ident, value in values.items()], language)


def _need_text(needs, language):
    parts = [text for text in (_one_need(need, language) for need in needs) if text]
    joint = " and " if language == "en" else " und "
    return joint.join(parts) if len(parts) < 3 else ", ".join(parts[:-1]) + joint + parts[-1]


def kombi_met(rule, values):
    """The filter ids by which an item's values {trade id: value} meet a combination rule, () if they do not."""
    idents = []
    for need in rule.get("need") or ():
        if "id" in need:
            value = values.get(need["id"])
            if value is None or value < need["min"]:
                return ()
            idents.append(need["id"])
            continue
        # A least value of None asks for the modifier at all.
        have = [ident for ident, least in (need.get("of") or {}).items()
                if values.get(ident) is not None and (least is None or values[ident] >= least)]
        if len(have) < need.get("count", 1):
            return ()
        idents.extend(have)
    return tuple(dict.fromkeys(idents))


def kombi_unsearched(rule, values, searched):
    """The filter ids an item meets a combination rule by that a search leaves out, `searched(id)` telling whether it
    holds one: each modifier the rule needs, and of "so many of these" only as many as the search lacks (review,
    19.12.2026: an amulet with spell and minion levels, searched by spell levels, holds "one skill level")."""
    missing = []
    for need in rule.get("need") or ():
        if "id" in need:
            if not searched(need["id"]):
                missing.append(need["id"])
            continue
        have = [ident for ident, least in (need.get("of") or {}).items()
                if values.get(ident) is not None and (least is None or values[ident] >= least)]
        held = [ident for ident in have if searched(ident)]
        lacking = need.get("count", 1) - len(held)
        if lacking > 0:
            missing.extend([ident for ident in have if ident not in held][:lacking])
    return missing


def kombi_rules(category, strong=1.0):
    """The class's steps of combination chains that a night run found raising the price at least `strong`-fold."""
    return [rule for rule in rules() if rule.get("kind") == "kombi" and rule.get("category") == category
            and _acting(rule) and float(rule.get("factor") or 0) >= strong]


def _needed(rule):
    """How many modifiers a combination asks for: "three of these" counts three (a jewel's, 22.12.2026)."""
    return sum(need.get("count", 1) for need in rule.get("need") or ())


def kombi_evidence(category, values, strong=1.0):
    """(Evidence, filter ids) of the furthest step of the class's combination chains that the item meets and that a
    night run found raising the price at least `strong`-fold, None if none."""
    best = None
    for rule in kombi_rules(category, strong):
        idents = kombi_met(rule, values)
        if idents and (best is None or (_needed(rule), rule["floor"]) > (_needed(best[0]), best[0]["floor"])):
            best = (rule, idents)
    return (_evidence(best[0]), best[1]) if best else None


def mod_reason(category, stat_id, language="de", have_ids=(), value=None):
    """Why a modifier counts on the class, as far as the rules know; else that the market has not been checked."""
    if (found := combo_gain(category, have_ids, stat_id, value)) is not None:
        return found.text(language)
    return "Not checked on the market yet." if language == "en" else "Noch nicht am Markt geprüft."
