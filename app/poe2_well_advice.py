"""Which of the Well of Souls' offers to take, judged on the whole item.

Fabi, 19.12.2026: on gloves with "Adds 6 to 12 Physical Damage to Attacks" and "Adds 2 to 45 Lightning damage to
Attacks" the helper named "25% increased Evasion Rating" (T7, the weakest tier) the best pick, "buyers of this item
class look for it", over "Adds 11 to 23 Fire damage to Attacks" (T4), which makes the two Triple Flat. The interest
matrix alone (poe2_trade_interest) knows neither what an offer adds to the item's other modifiers nor where its tier
stands, and its sentence about buyers had no market data behind it.

The rules here:

- An offer counts by what it adds to the item: a combination it starts or completes with modifiers the item already
  has (COMBOS: Double/Triple Flat, two or more "Gain as", life with resistances), how good its tier is among the tiers
  the item can roll (or its roll within the range of a unique's modifier), and what it raises (the Verdict's upgrade).
  The matrix only breaks ties.
- A reason names a fact of the item or the data. Market statements ("sells for more") need a finding of the price
  research (`market_findings`, the rules file of the price core when it has one); without one the tip says that the
  pick follows the item's make-up, not prices, and what "Preise schätzen" would check.
- Once the listings are searched they decide (poe2_price_verdict.well_best).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import math
from pathlib import Path
import re
from typing import NamedTuple

from poe2_item_actions import _market_modifier, _stat_template, market_row_name
from poe2_price_verdict import STRONG, well_best
from poe2_trade_interest import interest
from poe2_well_of_souls import NOTE, RANGE, veiled_side, well_unique, well_uniques

# Element names of the combinations: (German, English); hybrid writes the English game words.
ELEMENTS = {"physical": ("Physisch", "Physical"), "fire": ("Feuer", "Fire"), "cold": ("Kälte", "Cold"),
            "lightning": ("Blitz", "Lightning"), "chaos": ("Chaos", "Chaos")}


@dataclass(frozen=True)
class Combo:
    """Modifiers that count together: `pattern` on the English wording (stat template, numbers as #) names the kind
    of each member; `names` the combination by its number of kinds; `bonus` per kind beyond the first."""
    key: str
    pattern: re.Pattern
    names: dict
    bonus: float = 3.0
    least: int = 2


COMBOS = (
    # Flat damage to attacks of several elements: gloves, rings, quivers (Fabi's gloves, 19.12.2026).
    Combo("flat", re.compile(r"^adds # to # (physical|fire|cold|lightning|chaos) damage to attacks$"),
          {2: "Double Flat", 3: "Triple Flat", 4: "Quad Flat", 5: "Quad Flat"}),
    # Damage gained as extra damage of an element: Heart of the Well's prefixes, amulets, the Breach pool. Fabi
    # (19.12.2026) holds two of them on a Heart of the Well worth most; that is to be checked on the market, so the
    # combination counts no bonus of its own until a market finding gives one.
    Combo("gain", re.compile(r"^gain #% of damage as extra (fire|cold|lightning|chaos) damage$"),
          {2: "2× Gain as", 3: "3× Gain as", 4: "4× Gain as"}, bonus=0.0),
    # Resistances: an offer that adds another one to an item with one or more.
    Combo("res", re.compile(r"^#% to (fire|cold|lightning|chaos) resistance$"),
          {2: "Doppel-Res", 3: "Dreifach-Res", 4: "Vierfach-Res"}, bonus=1.5),
)
# Weight of the matrix (interest 0-3, squared) times the tier's quality: the base score of an offer.
TIERLESS_QUALITY = .5
# Without listings a pick counts as clear when it beats the next by this share of its score, or completes a combo.
CLEAR_MARGIN = .25


def _english(line):
    """A line's stat template in GGG's English wording, "adds # to # fire damage to attacks"."""
    return _stat_template(re.sub(r"(\d),(\d)", r"\1.\2", RANGE.sub("#", NOTE.sub("", line))))


def item_templates(item):
    """English stat templates of the item's explicit modifiers (German ones by their Trade stat), without the
    placeholders of hidden modifiers."""
    found = []
    for kind, line in getattr(item, "market_modifiers", None) or ():
        if veiled_side(line) or kind in ("implicit", "enchant", "rune", "pseudo"):
            continue
        row = _market_modifier("explicit", NOTE.sub("", line), item.category)
        english = market_row_name(row) if row is not None else ""
        found.append(_english(english or line))
    return tuple(found)


def _kinds(combo, templates):
    return {match[1] for template in templates if (match := combo.pattern.match(template))}


@dataclass(frozen=True)
class ComboHit:
    """A combination an offer starts or completes: its key, the kinds before and with the offer, its name."""
    key: str
    before: tuple
    after: tuple
    name: str
    bonus: float


def combo_hits(item_lines, offer_lines):
    """The combinations the offer extends: a new kind beside at least one the item already has (`least` kinds in
    all)."""
    offer = tuple(_english(line) for line in offer_lines)
    hits = []
    for combo in COMBOS:
        before, added = _kinds(combo, item_lines), _kinds(combo, offer)
        after = before | added
        if before and added - before and len(after) >= combo.least:
            hits.append(ComboHit(combo.key, tuple(sorted(before)), tuple(sorted(after)),
                                 combo.names.get(len(after), combo.names[max(combo.names)]),
                                 combo.bonus * (len(after) - 1)))
    return tuple(hits)


def tier_place(offer, outlook):
    """(place, count) of the offer's tier among the tiers the item can roll of its modifier, best first: T4 of a
    modifier whose tiers T2 to T9 the item level reaches is (3, 8). None for a modifier of one tier."""
    entry = next((entry for entry in outlook if entry["group"] == offer.group), None)
    tiers = [tier for tier in entry["tiers"]] if entry else []
    if len(tiers) < 2:
        return None
    place = next((index for index, tier in enumerate(tiers)
                  if (tier.get("id") == offer.tier_id if offer.tier_id else tier["t"] == offer.tier)), None)
    return None if place is None else (place + 1, len(tiers))


def roll_share(offer):
    """Where the read roll lies within its range, 0 to 1; None without one."""
    if len(offer.rolled) != 1 or len(offer.low) != 1 or offer.high[0] <= offer.low[0]:
        return None
    return min(1.0, max(0.0, (offer.rolled[0] - offer.low[0]) / (offer.high[0] - offer.low[0])))


def quality(offer, outlook):
    """How good the offer is within its modifier, 0 to 1: its tier's place among the reachable tiers, or for a
    modifier of one tier its roll in the range."""
    place = tier_place(offer, outlook)
    if place is not None:
        index, count = place
        return 1 - (index - 1) / count
    share = roll_share(offer)
    return TIERLESS_QUALITY if share is None else .3 + .7 * share


@dataclass(frozen=True)
class Judged:
    """One offer as the tip sees it: its score without listings, the combinations it completes, its tier's place,
    the market findings on it and `worth`, what its modifier counts on the item class by the Runbook's rule of thumb
    (poe2_trade_interest, 0 to 3), which the tip names when it decided (Fabi's helmet, 20.12.2026)."""
    score: float
    combos: tuple
    place: tuple | None
    quality: float
    findings: tuple
    worth: int = 0


@dataclass(frozen=True)
class Advice:
    """The tip: the index of the pick to take (None: no clear one), whether listings decided, each pick judged and
    the item's trade category, which the tip's words name ("Life zählt auf Helmets am meisten")."""
    best: int | None
    by_listings: bool
    clear: bool
    judged: tuple
    category: str = ""


def judge(item, picks, outlook, findings=None):
    """A Judged for each pick (poe2_price_verdict.WellPick)."""
    lines = item_templates(item)
    judged = []
    for pick in picks:
        offer = pick.offer
        hits = combo_hits(lines, offer.english)
        worth = max((interest(item.category, market_row_name(row)) for line in offer.english
                     if (row := _market_modifier("explicit", RANGE.sub("1", line), item.category)) is not None),
                    default=pick.interest)
        share = quality(offer, outlook)
        found = tuple(findings(item, offer, hits)) if findings else ()
        gain = pick.upgrade.gain if pick.upgrade is not None else 0
        score = (sum(hit.bonus for hit in hits) + worth * worth * share + min(gain, 1.0)
                 + sum(finding.get("bonus", 0) for finding in found))
        judged.append(Judged(round(score, 3), hits, tier_place(offer, outlook), share, found, worth))
    return tuple(judged)


def advise(item, picks, outlook, rates=None, findings=None):
    """Which pick to take. With listings for any pick they decide; else the score of `judge`, clear when the best
    completes a combination that counts (by its rule of thumb or the market) or beats the next by CLEAR_MARGIN."""
    if not picks:
        return Advice(None, False, False, ())
    category = getattr(item, "category", "") or ""
    judged = judge(item, picks, outlook, findings or market_findings)
    if any(getattr(pick, "estimate", None) is not None for pick in picks):
        best = well_best(picks, rates)
        return Advice(best, True, True, judged, category)
    order = _order(judged)
    best = order[0]
    if len(picks) == 1:
        return Advice(best, False, True, judged, category)
    top, runner = judged[best].score, judged[order[1]].score
    # A combination (or market finding) the next one lacks makes it clear; two offers that both complete Triple Flat
    # do not, the first of them only by its place in the list.
    clear = (_boost(judged[best]) > max(_boost(judged[order[1]]), 0) and top > runner
             or top - runner >= CLEAR_MARGIN * max(top, 1e-9))
    return Advice(best, False, clear, judged, category)


def _order(judged):
    """The picks' indices, best first: by score, then by the tier's quality, then by their place in the list."""
    return sorted(range(len(judged)), key=lambda index: (-judged[index].score, -judged[index].quality, index))


def _boost(judged):
    """What the combinations and the market findings add to a pick's score."""
    return sum(hit.bonus for hit in judged.combos) + sum(finding.get("bonus", 0) for finding in judged.findings)


# ---- market findings of the price research (preischeck-intelligent's night runs)
#
# Flat attack damage: the learned price rules (poe2_price_rules, tools/preis_regeln.py) compare items with one more
# good flat attack modifier (tier 3 or better) against those without it. tools/well_markt.py turns the night run's
# well probes into poe2_well_market.json: one more "Gain as" on a Heart of the Well against one less ("gain"), and
# items like the one at the well with an offered modifier (or a better roll of it) against without ("offer"). A
# finding replaces the rule of thumb of its combination by what the market showed: MARKET_WEIGHT per tenfold price,
# as sure as the rule is.

WELL_MARKET = Path(__file__).with_name("poe2_well_market.json")
MARKET_WEIGHT = 6.0
SURENESS = {"hoch": 1.0, "mittel": .75, "niedrig": .5}
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


@lru_cache(maxsize=1)
def _well_market_data():
    """poe2_well_market.json, {} without it."""
    try:
        data = json.loads(WELL_MARKET.read_bytes())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _well_market():
    return tuple(rule for rule in _well_market_data().get("rules", ()) if isinstance(rule, dict))


# Start prices at the bottom of the market are a few Exalted Orbs apart by who listed what (19.12.2026: gloves with
# Fabi's two flat attack modifiers from 1 Exalted Orb, with one offer from 3, with the others from 1).
JUNK_EXALTED = 5.0


def market_bonus(factor, confidence, top=None):
    """The score a price factor is worth: 0 for the same price, MARKET_WEIGHT for tenfold, at most twice that. Below
    the price check's STRONG either way (19.12.2026: Hearts with a Gain as from 1 Div, all from 200 Ex, ×1.4) it is
    no price driver there, nor here; nor where `top`, the higher start price in Exalted Orbs, is JUNK_EXALTED or
    less. The finding is told, the score stays."""
    if (not factor or factor <= 0 or 1 / STRONG < factor < STRONG
            or top is not None and top <= JUNK_EXALTED):
        return 0.0
    return max(-3.0, min(2 * MARKET_WEIGHT, MARKET_WEIGHT * math.log10(factor))) * SURENESS.get(confidence, .5)


def _top(rule, per_divine):
    """The higher start price of a rule in Exalted Orbs, None without both prices or a rate."""
    floors = [rule.get(key) for key in ("floor", "floor_against")]
    if not per_divine or not all(isinstance(value, (int, float)) for value in floors):
        return None
    return max(floors) * per_divine


def _low(rule, per_divine):
    """Whether two start prices differ only at the bottom of the market (JUNK_EXALTED)."""
    top = _top(rule, per_divine)
    return top is not None and top <= JUNK_EXALTED and rule.get("floor") != rule.get("floor_against")


def _value(numbers):
    """The Trade API's value of a line: the mean of its numbers ("Adds 6 to 12" is 9)."""
    return sum(numbers) / len(numbers) if numbers else None


def _offer_value(offer):
    return _value(offer.rolled or offer.low)


def _trade_ids(item):
    """{trade stat id: value} of the item's explicit modifiers, without hidden ones."""
    found = {}
    for kind, line in getattr(item, "market_modifiers", None) or ():
        if veiled_side(line) or kind in ("implicit", "enchant", "rune", "pseudo"):
            continue
        clean = NOTE.sub("", line)
        row = _market_modifier("explicit", clean, item.category)
        if row is not None:
            found[row.id] = _value([float(number.replace(",", ".")) for number in NUMBER.findall(clean)])
    return found


def _offer_id(item, offer):
    for line in offer.english:
        row = _market_modifier("explicit", RANGE.sub("1", line), item.category)
        if row is not None:
            return row.id
    return None


def _date(text, language):
    parts = text.split("-")
    if len(parts) != 3:
        return text
    return f"{int(parts[2])}.{int(parts[1])}." if language != "en" else f"{parts[1]}/{parts[2]}"


def _price(value, per_divine, language, chaos_per_divine=0):
    """A start price in Divine Orbs at the night's rates as the HUD writes it (poe2_well_endgame.price_parts, Fabi
    20.12.2026): Div from one, below that Chaos, below that Ex, a short "Div", "Chaos" or "Ex" behind it."""
    from poe2_price_rules import SHORT
    from poe2_well_endgame import price_parts
    number, unit = price_parts(value, {"Exalted Orb": per_divine or 0, "Chaos Orb": chaos_per_divine or 0}, language)
    return f"{number} {SHORT[unit]}"


def _flat_findings(item, offer, hits):
    """What the price rules know of the flat attack modifier the offer adds: the rise of one more good one, or that
    the offer's roll is below what the night run counted."""
    import poe2_price_rules as rules
    hit = next((hit for hit in hits if hit.key == "flat"), None)
    if hit is None:
        return []
    new_id, value = _offer_id(item, offer), _offer_value(offer)
    if new_id is None:
        return []
    have = _trade_ids(item)
    evidence = rules.combo_gain(item.category, have, new_id, value)
    if evidence is not None:
        per_divine = float(rules._data().get("exalted_per_divine") or 0)
        bonus = market_bonus(evidence.factor, evidence.confidence, _top(evidence.rule or {}, per_divine))
        return [{"text": evidence.text("de"), "text_en": evidence.text("en"), "bonus": bonus - hit.bonus,
                 "market": bonus, "general": True, "combo": "flat"}]
    minimums = rules.flat_minimums(item.category)
    least = minimums.get(new_id)
    # Below a good tier: the night run found no rise for weak flat modifiers (rings, 19.12.2026), so the combination
    # counts nothing; the same where the item's own flat modifiers are weak.
    # In words, not "T3" (Fabi, 20.12.2026: "Wer soll das bitte verstehen?"). `weak`: whose flat modifiers are too low.
    if least is not None and value is not None and value < least:
        value, least = f"{round(value, 1):g}", f"{round(least, 1):g}"
        german = (f"erst ab der drittbesten Stufe (hier Mittelwert ab {least.replace('.', ',')}), dieser hat "
                  f"{value.replace('.', ',')}")
        return [{"text": f"die Trade-Recherche zählt Zusatzschaden für Angriffe {german}",
                 "text_hybrid": f"die Trade-Recherche zählt Flat-Angriffsmods {german}",
                 "text_en": f"the trade research counts flat attack modifiers from the third best tier on (here an "
                            f"average of {least} or more), this one has {value}",
                 "bonus": -hit.bonus, "market": 0.0, "weak": "offer"}]
    weak = sum(1 for ident, have_value in have.items() if ident in rules.FLAT_ATTACK and ident in minimums
               and have_value is not None and have_value < minimums[ident])
    if not weak:
        return []
    flats = sum(1 for ident in have if ident in rules.FLAT_ATTACK)
    german = f"erst ab der drittbesten Stufe, {weak} von {flats} des Items {'liegt' if weak == 1 else 'liegen'} darunter"
    return [{"text": f"die Trade-Recherche zählt Zusatzschaden für Angriffe {german}",
             "text_hybrid": f"die Trade-Recherche zählt Flat-Angriffsmods {german}",
             "text_en": f"the trade research counts flat attack modifiers from the third best tier on, {weak} of the "
                        f"item's {flats} {'is' if weak == 1 else 'are'} below",
             "bonus": -hit.bonus, "market": 0.0, "weak": "item"}]


def _gain_findings(item, offer):
    """What poe2_well_market.json knows of one more "Gain as" on the unique."""
    gain = COMBOS[1].pattern
    if not any(gain.match(_english(line)) for line in offer.english):
        return []
    have = len(_kinds(COMBOS[1], item_templates(item)))
    # The English name: a German copy names it "Herz des Abgrunds".
    unique, record = well_unique(item)
    rule = next((rule for rule in _well_market() if rule.get("kind", "gain") == "gain"
                 and rule.get("unique") == unique and rule.get("have") == have), None)
    if rule is None or not rule.get("factor"):
        return []
    per_divine = float(_well_market_data().get("exalted_per_divine") or 0)
    chaos = float(_well_market_data().get("chaos_per_divine") or 0)
    german_name = (record or {}).get("de") or unique
    texts = {}
    # The searches asked for at least so many: the one with one fewer holds those with more too, so a start price no
    # higher says one more did not raise it (19.12.2026: 1 Div with at least one and with at least two).
    for language in ("de", "en"):
        floor, against = (_price(rule[key], per_divine, language, chaos) for key in ("floor", "floor_against"))
        date = _date(rule.get("checked", ""), language)
        count = min(rule.get("count", 0), rule.get("count_against", 0))
        same = floor == against
        if language == "en":
            source = f"Trade, {date}" + (f", {count} listings each" if count else "")
            with_text = f"with at least {have + 1} Gain as modifier{'s' if have else ''}"
            start = ((f"start at {floor} as those with at least {have} do" if have else f"start at {floor} as all do")
                     if same else f"start at {floor}, " + (f"with at least {have} from {against}" if have
                                                           else f"all from {against}"))
            texts[language] = f"{unique} listings {with_text} {start} ({source})"
        else:
            source = f"Trade, {date}" + (f", je {count} Angebote" if count else "")
            start = ((f"startet wie mit mindestens {have} bei {floor}" if have else f"startet wie alle bei {floor}")
                     if same else f"startet bei {floor}, " + (f"mit mindestens {have} ab {against}" if have
                                                             else f"alle ab {against}"))
            texts[language] = (f"{german_name} mit mindestens {have + 1} Mod{'s' if have else ''} „… des Schadens als "
                               f"extra …“ {start} ({source})")
            texts["hybrid"] = f"{unique} mit mindestens {have + 1}× Gain as {start} ({source})"
    bonus = market_bonus(rule["factor"], rule.get("confidence"), _top(rule, per_divine))
    finding = {"text": texts["de"], "text_hybrid": texts["hybrid"], "text_en": texts["en"], "bonus": bonus,
               "market": bonus, "group": rule.get("against", ""), "key": rule.get("key", ""), "merge": {},
               "combo": "gain"}
    # Beside other offers searched against the same Hearts: "Am Markt startet Herz des Abgrunds mit A bei 1 Div, …".
    listings = min(rule.get("count", 0), rule.get("count_against", 0))
    for language in ("de", "hybrid", "en"):
        english = language == "en"
        words = "en" if english else "de"
        floor, against = (_price(rule[key], per_divine, words, chaos) for key in ("floor", "floor_against"))
        subject = f"{unique} listings" if english else german_name if language == "de" else unique
        if english:
            lead, other = (f"on the market, {subject} start",
                           f"with at least {have} from {against}" if have else f"all from {against}")
        else:
            lead, other = (f"Am Markt startet {subject}",
                           f"mit mindestens {have} ab {against}" if have else f"alle ab {against}")
        finding["merge"][language] = {"lead": lead, "with": floor, "date": _date(rule.get("checked", ""), words),
                                      "listings": listings, "top": _top(rule, per_divine),
                                      "floors": (rule["floor"], rule["floor_against"]), "other": other}
    return [finding]


def _stat_values(item):
    """{"stat_…": value} of the item's explicit modifiers: the Trade API's stat without "explicit." (the well's
    modifiers list as "desecrated." too)."""
    return {ident.partition(".")[2]: value for ident, value in _trade_ids(item).items()}


def _holds(values, group):
    """Whether the values fill a [count, {stat: least value or None}] group of a search."""
    count, ids = group
    return sum(1 for stat, least in ids.items()
               if stat in values and (least is None or (values[stat] or 0) >= least)) >= count


def _offer_rules(item):
    """The "offer" rules of poe2_well_market.json for this item: its unique's, or its class's at its rarity and at
    least the item level the searches asked for (an item without one counts as fitting)."""
    unique, _ = well_unique(item)
    level = getattr(item, "item_level", None)
    for rule in _well_market():
        if rule.get("kind") != "offer" or not rule.get("factor") or not rule.get("offer"):
            continue
        if rule.get("unique") if unique is None else rule.get("unique") != unique:
            continue
        if not unique and (rule.get("category") != getattr(item, "category", None)
                           or rule.get("rarity", "rare") != getattr(item, "rarity", "")):
            continue
        if rule.get("ilvl") and level and level < rule["ilvl"]:
            continue
        yield rule


def _offer_findings(item, offer):
    """What poe2_well_market.json saw of items like this one with the offer: where the item has what the search
    needed, not the offer's group yet (with a better roll: all but one of it), and the offer falls in the group."""
    stat = _offer_id(item, offer)
    if stat is None:
        return []
    stat, value = stat.partition(".")[2], _offer_value(offer)
    values = _stat_values(item)
    found = []
    for rule in _offer_rules(item):
        count, ids = rule["offer"]
        least = ids.get(stat, False)
        if least is False or (least is not None and (value is None or value < least)):
            continue
        if not all(_holds(values, group) for group in rule.get("need", ())) or _holds(values, rule["offer"]):
            continue
        if rule.get("compare") == "roll" and not _holds(values, [count - 1, ids]):
            continue
        found.append(_offer_finding(item, rule, least))
    return found


# Where start prices differ only by a few Exalted Orbs (JUNK_EXALTED).
LOW_NOTE = ("; so niedrig zählt der Tipp den Unterschied nicht", "; at prices this low the tip does not count the gap")


def _source(date, listings, english):
    """"Trade, 19.12., je 10 Angebote": where a market finding comes from."""
    if english:
        return f"Trade, {date}" + (f", {listings} listings each" if listings else "")
    return f"Trade, {date}" + (f", je {listings} Angebote" if listings else "")


def _offer_finding(item, rule, least):
    """The finding of an "offer" rule: a sentence per language, and the pieces of one sentence over several offers of
    the same comparison (`group`, `merge`: lead, this offer's start price, all's, date and listings)."""
    per_divine = float(_well_market_data().get("exalted_per_divine") or 0)
    chaos = float(_well_market_data().get("chaos_per_divine") or 0)
    unique, record = well_unique(item)
    count, need = rule["offer"][0], len(rule.get("need", ()))
    roll = rule.get("compare") == "roll"
    least = "" if least is None else f"{least:g}"
    names = poe2_class_names(rule.get("category", ""))
    bonus = market_bonus(rule["factor"], rule.get("confidence"), _top(rule, per_divine))
    low = _low(rule, per_divine)
    finding = {"bonus": bonus, "market": bonus, "group": rule.get("against", ""), "key": rule.get("key", ""),
               "merge": {}, "refine": {}, "low": low}
    listings = min(rule.get("count", 0), rule.get("count_against", 0))
    for language in ("de", "hybrid", "en"):
        english = language == "en"
        words = "en" if english else "de"
        floor, against = (_price(rule[key], per_divine, words, chaos) for key in ("floor", "floor_against"))
        date = _date(rule.get("checked", ""), words)
        if unique:
            subject = (f"{unique} listings" if english else
                       (record or {}).get("de") or unique if language == "de" else unique)
        else:
            subject = names[0] if language == "de" else names[1]
        verb = "start" if english else "startet" if unique else "starten"
        least_text = least if english else least.replace(".", ",")
        if roll:
            mod = ((f"with this modifier from {least_text}" if count == 1 else
                    f"with {count} such modifiers from {least_text}") if english else
                   (f"mit diesem Mod ab {least_text}" if count == 1 else f"mit {count} solchen Mods ab {least_text}"))
            rest = (("with any roll" if count == 1 else "with any rolls") if english else
                    ("mit beliebigem Wert" if count == 1 else "mit beliebigen Werten"))
        elif need:
            mod = f"with your {need} modifiers and this one" if english else f"mit deinen {need} Mods und diesem"
            rest = f"all with your {need}" if english else f"alle mit deinen {need} Mods"
        else:
            with_least = (f" from {least_text}" if english else f" ab {least_text}") if least else ""
            mod = f"with this modifier{with_least}" if english else f"mit diesem Mod{with_least}"
            rest = "all" if english else "alle"
        source = _source(date, listings, english)
        text = (f"{subject} {mod} {verb} at {floor}, {rest} from {against} ({source})" if english else
                f"{subject} {mod} {verb} bei {floor}, {rest} ab {against} ({source})")
        if low:
            text += LOW_NOTE[english]
        finding["text" if language == "de" else f"text_{language}"] = text
        # A roll the offer reaches names its own start price where the sentence over several offers names the
        # search it refines ("mit A bei 2 Div", not the 1 Div of any roll).
        if roll:
            finding["refine"][language] = {"with": floor, "top": _top(rule, per_divine), "floor": rule["floor"]}
        # Over several offers: "Am Markt starten Handschuhe mit deinen 2 Mods mit A bei 1 Ex, mit B …, alle ab …".
        else:
            if english:
                lead = (f"on the market, {subject if unique else subject.lower()}"
                        + (f" with your {need} modifiers" if need else "") + f" {verb}")
            else:
                lead = f"Am Markt {verb} {subject}" + (f" mit deinen {need} Mods" if need else "")
            # `subject`, `verb` and `against` make the tip's short line of one offer: "Am Markt starten Handschuhe
            # mit und ohne A bei 1 Ex".
            finding["merge"][language] = {"lead": lead, "with": floor, "date": date, "listings": listings,
                                          "top": _top(rule, per_divine),
                                          "floors": (rule["floor"], rule["floor_against"]),
                                          "other": f"all from {against}" if english else f"alle ab {against}",
                                          "subject": subject if unique or not english else subject.lower(),
                                          "verb": verb, "against": against}
    return finding


def _market_groups(advice, letters, language):
    """{comparison: [(letter, piece)]} of the offers that share one, each piece with the offer's own roll where that
    refines the search."""
    groups = {}
    for index, judged in enumerate(advice.judged):
        for finding in judged.findings:
            piece = (finding.get("merge") or {}).get(language)
            if not piece or not finding.get("group"):
                continue
            # The offer's own roll searched against this very search: its start price, not that of any roll.
            refined = next(((other.get("refine") or {}).get(language) for other in judged.findings
                            if finding.get("key") and other.get("group") == finding["key"]
                            and (other.get("refine") or {}).get(language)), None)
            if refined:
                piece = dict(piece, top=refined["top"], floors=(refined["floor"], *piece["floors"][1:]),
                             **{"with": refined["with"]})
            groups.setdefault(finding["group"], []).append((letters[index], piece))
    return {group: pieces for group, pieces in groups.items() if len(pieces) >= 2}


def _low_pieces(pieces):
    """Prices that differ, but only at the bottom of the market (JUNK_EXALTED)."""
    return (all(piece["top"] is not None and piece["top"] <= JUNK_EXALTED for _, piece in pieces)
            and len({price for _, piece in pieces for price in piece["floors"]}) > 1)


def _prices(pieces, english):
    return ", ".join(f"at {piece['with']} with {letter}" if english else f"mit {letter} bei {piece['with']}"
                     for letter, piece in pieces)


def merged_findings(advice, letters, language):
    """{comparison: sentence} over the offers that share one ("Am Markt starten Handschuhe mit deinen 2 Mods mit A
    bei 1 Ex, mit B bei 1 Ex, mit C bei 1 Ex, alle ab 1 Ex (…)."): one sentence instead of one per offer."""
    english = language == "en"
    found = {}
    for group, pieces in _market_groups(advice, letters, language).items():
        first = pieces[0][1]
        source = _source(first["date"], min(piece["listings"] for _, piece in pieces), english)
        note = LOW_NOTE[english] if _low_pieces(pieces) else ""
        found[group] = _capital(f"{first['lead']} {_prices(pieces, english)}, {first['other']} ({source}){note}.")
    return found


def _span(low, high):
    """"1–3 Ex" of "1 Ex" and "3 Ex"; both whole where their units differ."""
    (first, _, unit), (last, _, other) = low.rpartition(" "), high.rpartition(" ")
    return low if low == high else f"{first}–{last} {unit}" if unit == other else f"{low}–{high}"


def market_line(pieces, language):
    """The tip's short line of a comparison over several offers (Fabi's choice, variant 2, 20.12.2026): at the bottom
    of the market "Am Markt liegen alle drei bei 1–3 Ex, kein echter Unterschied.", else the comparison without its
    source, which the tooltip names."""
    english = language == "en"
    if _low_pieces(pieces):
        ordered = sorted(pieces, key=lambda entry: entry[1]["floors"][0])
        span = _span(ordered[0][1]["with"], ordered[-1][1]["with"])
        many = {2: ("beide", "both"), 3: ("alle drei", "all three")}.get(len(pieces), ("alle", "all"))
        return _say(language, f"Am Markt liegen {many[0]} bei {span}, kein echter Unterschied.",
                    f"On the market {many[1]} sit at {span}, no real gap.")
    first = pieces[0][1]
    return _capital(f"{first['lead']} {_prices(pieces, english)}, {first['other']}.")


def offer_line(finding, letter, language):
    """The tip's short line of one offer's market finding: "Am Markt starten Gloves mit und ohne A bei 1 Ex." where
    the searches compared items with and without it, else its comparison; "" without one."""
    piece = (finding.get("merge") or {}).get(language)
    if not piece:
        return ""
    english = language == "en"
    subject = piece.get("subject")
    if subject:
        verb, floor, against = piece["verb"], piece["with"], piece["against"]
        if floor == against:
            return _say(language, f"Am Markt {verb} {subject} mit und ohne {letter} bei {floor}.",
                        f"On the market, {subject} {verb} at {floor} with or without {letter}.")
        return _say(language, f"Am Markt {verb} {subject} mit {letter} bei {floor}, ohne ab {against}.",
                    f"On the market, {subject} {verb} at {floor} with {letter}, from {against} without.")
    return _capital(f"{piece['lead']} {_prices([(letter, piece)], english)}, {piece['other']}.")


def poe2_class_names(category):
    """(German, English) plural of a trade category as the price rules name it; the category's own word else."""
    from poe2_price_rules import CLASS_NAMES
    word = category.partition(".")[2] or category
    return CLASS_NAMES.get(category, (word, word))


def market_findings(item, offer, hits):
    """The market findings on an offer, each with "text" (German), "text_hybrid", "text_en" and "bonus" (what it
    changes in the score: the market's weight instead of the combination's rule of thumb)."""
    offered = _offer_findings(item, offer)
    flat = _flat_findings(item, offer, hits)
    if any(not finding.get("refine") for finding in offered):
        # Searches for items like this one, with its own modifiers and this offer, say more than the price rules'
        # rise of good flats over all items of the class: one market sentence, one weight (review, 19.12.2026).
        flat = [finding for finding in flat if not finding.get("general")]
    return flat + _gain_findings(item, offer) + offered


# ---- the tip's words

def _say(language, german, english, hybrid=None):
    return english if language == "en" else (hybrid or german) if language == "hybrid" else german


ORDER = tuple(ELEMENTS)
ORDINALS = {2: ("zweite", "second"), 3: ("dritte", "third"), 4: ("vierte", "fourth"), 5: ("fünfte", "fifth")}


def _elements(hit, language):
    """"Physisch, Blitz, dazu Feuer": the kinds the item has, then the offer's."""
    def name(kind):
        return ELEMENTS[kind][0 if language == "de" else 1]

    had = [name(kind) for kind in ORDER if kind in hit.before]
    new = [name(kind) for kind in ORDER if kind in hit.after and kind not in hit.before]
    return ", ".join(had) + _say(language, ", dazu ", ", plus ") + ", ".join(new)


def combo_text(hit, letter, language):
    """What the offer does with the item's modifiers, as a sentence part: "A macht aus Double Flat ein Triple Flat
    (Physical, Lightning, dazu Fire)" in hybrid; German names the kinds without the players' English words."""
    kinds = _elements(hit, language)
    count = len(hit.after)
    ordinal = ORDINALS.get(count, (f"{count}.", f"{count}th"))
    if hit.key == "flat":
        before = COMBOS[0].names.get(len(hit.before))
        hybrid = (f"{letter} macht aus {before} ein {hit.name} ({kinds})" if before
                  else f"{letter} macht die Added Damage to Attacks zum {hit.name} ({kinds})")
        english = (f"{letter} turns {before} into {hit.name} ({kinds})" if before
                   else f"{letter} makes the added attack damage {hit.name} ({kinds})")
        return _say(language, f"{letter} bringt die {ordinal[0]} Art Zusatzschaden für Angriffe ({kinds})", english,
                    hybrid)
    if hit.key == "gain":
        return _say(language, f"{letter} wäre der {ordinal[0]} Mod „… des Schadens als extra …“ ({kinds})",
                    f"{letter} would be the {ordinal[1]} Gain as ({kinds})",
                    f"{letter} wäre das {ordinal[0]} Gain as ({kinds})")
    return _say(language, f"{letter} bringt einen weiteren Widerstand ({kinds})",
                f"{letter} adds another resistance ({kinds})", f"{letter} bringt eine weitere Resistance ({kinds})")


def _capital(text):
    return text[:1].upper() + text[1:]


def _number(value, language):
    text = f"{value:g}"
    return text if language == "en" else text.replace(".", ",")


def rank_text(place, language):
    """A tier's place in words, not "T4 von T1–T10" (Fabi, 20.12.2026: "Wer soll das bitte verstehen?"): (3, 9) is
    "3. beste von 9", the first "beste von 9", the last "schwächste von 9"."""
    index, count = place
    if index == 1:
        return _say(language, f"beste von {count}", f"best of {count}")
    if index == count:
        return _say(language, f"schwächste von {count}", f"weakest of {count}")
    suffix = {1: "st", 2: "nd", 3: "rd"}.get(index % 10 if index > 20 else index, "th")
    return _say(language, f"{index}. beste von {count}", f"{index}{suffix} best of {count}")


def roll_text(offer, language):
    """"53 (möglich 40–60)": the read roll of a modifier of one tier; "" without one."""
    if roll_share(offer) is None:
        return ""
    value, low, high = (_number(number, language) for number in (offer.rolled[0], offer.low[0], offer.high[0]))
    return _say(language, f"{value} (möglich {low}–{high})", f"{value} (range {low}–{high})")


# Names of the modifiers' themes (poe2_trade_interest.THEMES) in the tip's words: (German, English, plural in German,
# plural in English); hybrid takes the game's English words.
MOD_NAMES = {
    "light": ("Lichtradius", "Light Radius", False, False),
    "requirements": ("Attributsanforderungen", "Attribute Requirements", True, True),
    "leech": ("Absaugung", "Leech", False, False), "on_kill": ("Effekte bei Tötung", "On Kill", True, False),
    "skill_levels": ("Fertigkeitsstufen", "Skill Levels", True, True), "spirit": ("Geist", "Spirit", False, False),
    "movement": ("Bewegungsgeschwindigkeit", "Movement Speed", False, False),
    "resistance": ("Widerstand", "Resistance", False, False), "life": ("Leben", "Life", False, False),
    "mana": ("Mana", "Mana", False, False), "regen": ("Regeneration", "Regeneration", False, False),
    "energy_shield": ("Energieschild", "Energy Shield", False, False), "block": ("Blocken", "Block", False, False),
    "attack_speed": ("Angriffsgeschwindigkeit", "Attack Speed", False, False),
    "cast_speed": ("Zaubergeschwindigkeit", "Cast Speed", False, False),
    "crit": ("Kritische Treffer", "Critical Hits", True, True), "minion": ("Diener", "Minions", True, True),
    "spell": ("Zauberschaden", "Spell Damage", False, False),
    "physical": ("Physischer Schaden", "Physical Damage", False, False),
    "chaos": ("Chaosschaden", "Chaos Damage", False, False),
    "projectile": ("Projektile", "Projectiles", True, True), "accuracy": ("Treffgenauigkeit", "Accuracy", False, False),
    "attributes": ("Attribute", "Attributes", True, True), "rarity": ("Seltenheit", "Rarity", False, False),
    "flask": ("Phiolen", "Flasks", True, True), "ailment": ("Statusveränderungen", "Ailments", True, True),
    "thorns": ("Dornen", "Thorns", True, True),
}
# Themes that hold several kinds: the first word of the English line that names one.
MOD_KINDS = {
    "defence": (("evasion", ("Ausweichwert", "Evasion", False, False)), ("armour", ("Rüstung", "Armour", False, False)),
                ("deflect", ("Ablenkung", "Deflection", False, False))),
    "elemental": (("as extra", ("„als extra …“", "Gain as", False, False)),
                  ("penetrat", ("Durchdringung", "Penetration", False, False)),
                  ("fire", ("Feuerschaden", "Fire Damage", False, False)),
                  ("cold", ("Kälteschaden", "Cold Damage", False, False)),
                  ("lightning", ("Blitzschaden", "Lightning Damage", False, False)),
                  ("elemental", ("Elementarschaden", "Elemental Damage", False, False))),
}
WORTH_WORDS = {3: ("viel", "a lot"), 2: ("mittel", "some"), 1: ("wenig", "little"), 0: ("nicht", "nothing")}
LESS_WORDS = {2: ("weniger", "less"), 1: ("wenig", "little"), 0: ("nicht", "nothing")}


def mod_name(offer, language):
    """(name, plural) of the offer's modifier by its theme, "Life" in hybrid and English, "Leben" in German; None for
    a modifier of no theme."""
    from poe2_trade_interest import theme
    english = " ".join(offer.english)
    key = theme(english)
    names = MOD_NAMES.get(key)
    if key in MOD_KINDS:
        low = english.lower()
        names = next((names for word, names in MOD_KINDS[key] if word in low), None)
    if names is None:
        return None
    german = language == "de"
    return names[0 if german else 1], names[2 if german else 3]


def _counts(name, plural, language, rest):
    """"Life zählt …", "Minions count …"."""
    verb = (("zählen" if plural else "zählt") if language != "en" else ("count" if plural else "counts"))
    return f"{name} {verb} {rest}"


def class_words(category, language):
    """(„auf Helmen“, „Helme“) of an item class the price rules name (hybrid „auf Helmets“, English "on helmets");
    a class without a name "auf dieser Itemklasse"."""
    from poe2_price_rules import CLASS_NAMES
    names = CLASS_NAMES.get(category)
    if names is None:
        return _say(language, "auf dieser Itemklasse", "on this item class"), ""
    german, english = names
    if language == "de":
        # Dative plural: "Helme" → "auf Helmen", "Stiefel" → "auf Stiefeln"; "Bögen", "Klauen" stay.
        return f"auf {german if german.endswith(('n', 's')) else german + 'n'}", german
    if language == "hybrid":
        return f"auf {english}", english
    return f"on {english.lower()}", english.lower()


RES_NAMES = {"Doppel-Res": "Double Res", "Dreifach-Res": "Triple Res", "Vierfach-Res": "Quad Res"}


def combo_name(hit, language):
    """(name, plural) of a combination for the chip: "Triple Flat" in hybrid and English, "3 Arten Zusatzschaden" in
    German, which names the kinds without the players' English words."""
    count = len(hit.after)
    if hit.key == "flat":
        return (f"{count} Arten Zusatzschaden", True) if language == "de" else (hit.name, False)
    if hit.key == "gain":
        return (f"{count} Mods „als extra …“", True) if language == "de" else (hit.name, False)
    return (RES_NAMES.get(hit.name, hit.name) if language == "en" else hit.name), False


COMBO_RULES = {
    "flat": ("Mehrere Arten Zusatzschaden für Angriffe zählen zusammen mehr, eine Faustregel des Runbooks.",
             "Flat attack damage of several kinds counts more together, a rule of thumb of the Runbook.",
             "Flat-Mods mehrerer Arten zählen zusammen mehr, eine Faustregel des Runbooks."),
    "res": ("Mehrere Widerstände zählen zusammen mehr, eine Faustregel des Runbooks.",
            "Several resistances count more together, a rule of thumb of the Runbook.",
            "Mehrere Resistances zählen zusammen mehr, eine Faustregel des Runbooks."),
}


def unique_notes(steps, side, outlook, offers, language):
    """(short, full) facts of a unique's own pool beside the tip (Heart of the Well): whether a "Gain as" modifier can
    still come, as they are prefixes only. The short one is the tip's line, the full one says why in its tooltip; ()
    for other items."""
    if not outlook or not outlook[0].get("unique") or steps is None:
        return ()
    gain = COMBOS[1].pattern
    pooled = [entry for entry in outlook if any(gain.match(_english(line)) for line in entry["tiers"][0]["english"])]
    if not pooled:
        return ()
    offered = any(gain.match(_english(line)) for offer in offers for line in offer.english)
    if offered:
        return ()
    left = max(0, steps.hidden.count(side) - 1)
    name = _say(language, "Präfix", "prefix", "Prefix")
    after = (_say(language, f"danach ist noch {left} {name} verdeckt", f"{left} more {name} stays hidden after this one")
             if left else _say(language, f"danach ist kein {name} mehr verdeckt", "no prefix stays hidden after this "
                                                                                  "one"))
    short = _say(language, f"Kein Mod „… des Schadens als extra …“ dabei; {after}.",
                 f"No Gain as among them; {after}.", f"Kein Gain as dabei; {after}.")
    full = _say(language, f"Keiner der drei ist ein Mod „… des Schadens als extra …“; die gibt es nur als {name}, "
                          f"{after}.",
                f"None of them is a Gain as; those are prefixes only, {after}.",
                f"Keiner der drei ist ein Gain as; die gibt es nur als {name}, {after}.")
    return short, full


class Tip(NamedTuple):
    """The tip as the helper shows it (Fabi's choice, variant 2, 20.12.2026: „Die Zeile hier ist immer noch Mist. Wer
    soll das bitte verstehen?“): the bold `head` ("A", "Eher B", "A ist eingetragen"), the reason the tip decided by
    as a quiet `chip` beside it ("Life zählt am meisten"), at most one short `line` below, and behind the i its
    `title` and `body`: the rule the reason rests on, the market findings with their source, each offer's tier in
    words. Every word names what poe2_well_advice knows, nothing more (Fabi, 19.12.2026: no reason without data)."""
    head: str
    chip: str
    line: str
    title: str
    body: str


def _finding_text(finding, language):
    return (finding.get(f"text_{language}") or finding.get("text_en" if language == "en" else "text")
            or finding.get("text") or "").rstrip(".")


def _reason(advice, picks, best, runner):
    """What the tip decided by: "combo" (a combination that counts, by its rule of thumb or the market), "market" (a
    market finding), "worth" (the rule of thumb of what counts on the item class), "tier" or "roll" (the better tier
    or roll), "" (nothing tells the two apart)."""
    me, other = advice.judged[best], advice.judged[runner]
    if _boost(me) > max(_boost(other), 0):
        counted = (any(hit.bonus > 0 for hit in me.combos)
                   or any(finding.get("combo") and finding.get("bonus", 0) > 0 for finding in me.findings))
        return "combo" if me.combos and counted else "market"
    if me.worth > other.worth:
        return "worth"
    if me.quality > other.quality:
        return "tier" if me.place is not None else "roll" if roll_share(picks[best].offer) is not None else ""
    return ""


def _weak(judged):
    """The flat finding that takes a combination's rule of thumb away: "offer" or "item" too weak; None else."""
    return next((finding["weak"] for finding in judged.findings if finding.get("weak")), None)


def well_tip(advice, picks, outlook, letters, language, *, guessed=False, notes=None, unique=()):
    """The Tip without listings: why the best pick, in a chip and at most one short line, the rest behind the i.
    `notes`: further facts by pick ("hebt den Ausweichwert …"), `unique`: unique_notes."""
    notes = notes or {}
    if advice.best is None:
        return Tip("", "", "", "", "")
    best = advice.best
    letter = letters[best]
    me = advice.judged[best]
    single = len(picks) == 1
    order = _order(advice.judged)
    runner = order[1] if not single else None
    kind = "" if single else _reason(advice, picks, best, runner)
    on_class, plural_class = class_words(advice.category, language)
    names = [mod_name(pick.offer, language) for pick in picks]
    worths = [judged.worth for judged in advice.judged]
    if single:
        head = _say(language, f"{letter} ist eingetragen", f"{letter} is entered")
        title = _say(language, f"Was {letter} bringt", f"What {letter} brings")
    elif advice.clear:
        head, title = letter, _say(language, f"Warum {letter}?", f"Why {letter}?")
    else:
        head = _say(language, f"Eher {letter}", f"Rather {letter}")
        title = _say(language, f"Warum eher {letter}?", f"Why rather {letter}?")

    # The chip: the reason in a few words.
    chip = ""
    hit = max(me.combos, key=lambda found: found.bonus, default=None)
    weak = _weak(me)
    if kind == "combo" or single and hit is not None and _boost(me) > 0:
        chip = combo_name(hit, language)[0]
    elif hit is not None and weak and (single or kind in ("", "tier", "roll")):
        name = combo_name(hit, language)[0]
        chip = (_say(language, f"{name}, zu schwach", f"{name}, too low") if weak == "offer" else
                _say(language, f"{name} zählt nicht", f"{name} counts nothing"))
        if not single and kind:
            chip = ""
    if not chip and kind == "market":
        chip = _say(language, "am Markt teurer", "pricier on the market")
    elif not chip and kind == "worth":
        most = all(worths[best] > worths[index] for index in range(len(picks)) if index != best)
        if names[best]:
            name, plural = names[best]
            chip = _counts(name, plural, language, _say(language, "am meisten", "most") if most
                           else _say(language, "mehr", "more"))
        else:
            chip = _say(language, "zählt hier mehr", "counts more here")
    elif not chip and kind == "tier":
        chip = _say(language, "bessere Stufe", "better tier")
    elif not chip and kind == "roll":
        chip = _say(language, "besser gerollt", "rolled better")

    # The line: at most one short sentence, the first of these that has something to say.
    groups = _market_groups(advice, letters, language)
    lines = [market_line(pieces, language) for group, pieces in groups.items()
             if any(finding.get("group") == group for finding in me.findings)]
    lines += [offer_line(finding, letter, language) for finding in me.findings
              if finding.get("group") not in groups]
    if hit is not None and weak and not single and kind != "combo":
        name, plural = combo_name(hit, language)
        lines.append(_counts(name, plural, language, _say(language, "hier nicht", "nothing here")) + (
            _say(language, f", {letter} ist dafür zu schwach.", f", {letter} is too low for it.")
            if weak == "offer" else
            _say(language, ", die Zusatzschaden-Mods des Items sind dafür zu schwach.",
                 ", the item's flat modifiers are too low for it.",
                 ", die Flat-Mods des Items sind dafür zu schwach.")))
    if kind == "worth":
        better = sorted((index for index in range(len(picks)) if index != best
                         and advice.judged[index].quality > me.quality and worths[index] < worths[best]),
                        key=lambda index: index != runner)
        if better:
            other = better[0]
            what = (_say(language, "hat die bessere Stufe", "has the better tier") if advice.judged[other].place
                    else _say(language, "ist besser gerollt", "rolled better"))
            word = LESS_WORDS[min(2, worths[other])][language == "en"]
            if names[other]:
                name, plural = names[other]
                lines.append(_say(language, f"{letters[other]} {what}, ", f"{letters[other]} {what}, but ")
                             + _counts(name, plural, language, _say(language, f"{on_class} aber {word}.",
                                                                    f"{word} {on_class}.")))
            else:
                lines.append(_say(language, f"{letters[other]} {what}, zählt {on_class} aber {word}.",
                                  f"{letters[other]} {what}, but counts {word} {on_class}."))
    if unique:
        lines.append(unique[0])
    line = next((text for text in lines if text), "")

    # Behind the i: the reason in full, what it rests on, the market, each offer's tier.
    paragraphs = []
    if not single and not advice.clear:
        paragraphs.append(_say(language, "Keine Option liegt klar vorn.", "No option is clearly ahead."))
    reason = [_capital(combo_text(found, letter, language)) + "." for found in me.combos]
    if kind == "combo" and hit.key in COMBO_RULES and hit.bonus > 0:
        german, english, hybrid = COMBO_RULES[hit.key]
        reason.append(_say(language, german, english, hybrid))
    if kind in ("tier", "roll"):
        reason.append(_say(language, f"{letter} hat die bessere Stufe als {letters[runner]}.",
                           f"{letter} has a better tier than {letters[runner]}.") if kind == "tier" else
                      _say(language, f"{letter} ist besser gerollt als {letters[runner]}.",
                           f"{letter} rolled better than {letters[runner]}."))
    if kind in ("worth", "tier", "roll", "") and not single:
        weights = ", ".join(
            f"{(names[index] or (letters[index], False))[0]} {WORTH_WORDS[min(3, worths[index])][language == 'en']}"
            for index in sorted(range(len(picks)), key=lambda index: -worths[index]))
        reason.append(_say(language, f"Welche Mods {on_class} zählen, sagt eine Faustregel des Runbooks: {weights}. "
                                     f"Keine Marktpreise.",
                           f"What counts {on_class} is a rule of thumb of the Runbook: {weights}. No market prices."))
    if reason:
        paragraphs.append(" ".join(reason))
    market = [_capital(_finding_text(finding, language)) + "." for finding in me.findings
              if finding.get("group") not in groups and _finding_text(finding, language)]
    market += [sentence for group, sentence in merged_findings(advice, letters, language).items()]
    if market:
        paragraphs.append("\n".join(market))
    if unique:
        paragraphs.append(unique[1])

    def standing(index):
        judged = advice.judged[index]
        parts = [rank_text(judged.place, language) if judged.place else roll_text(picks[index].offer, language)]
        if index != best:
            parts += [combo_name(found, language)[0] for found in judged.combos]
        parts += list(notes.get(index, ()))
        text = ", ".join(part for part in parts if part)
        return f"{letters[index]}   {text}" if text else ""

    rows = [row for row in (standing(index) for index in range(len(picks))) if row]
    if rows:
        caption = (_say(language, "Stufen (T1 ist die beste):", "Tiers (T1 is the best):")
                   if any(judged.place for judged in advice.judged) else _say(language, "Gerollt:", "Rolled:"))
        paragraphs.append("\n".join([caption, *rows]))
    if not guessed and not single:
        paragraphs.append(
            _say(language, "Die Marktbelege stammen aus Trade-Recherchen; „Preise schätzen“ sucht die drei Fassungen "
                           "dieses Items.",
                 "The market notes come from trade research; \"Estimate prices\" searches this item's three "
                 "versions.")
            if any(judged.findings for judged in advice.judged) else
            _say(language, "„Preise schätzen“ prüft es mit echten Angeboten.",
                 "\"Estimate prices\" checks it against real listings."))
    return Tip(head, chip, line, title, "\n\n".join(paragraphs))
