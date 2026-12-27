"""What the price check views derive from the listings: the cheapest price and a selling range. Plain data, no Tk."""

from dataclasses import dataclass
import math
import re

from poe2_market import QUOTE_UNITS, WHOLE_UNITS, format_price, readable_price

# Short names of the usual price currencies; the icon beside them shows which orb it is.
SHORT_UNITS = {"Exalted Orb": ("Erhabene", "Exalted"), "Divine Orb": ("Göttliche", "Divine"),
               "Chaos Orb": ("Chaos", "Chaos"), "Orb of Annulment": ("Annullierung", "Annulment")}
# Listings within this share of the cheapest price count as priced like it.
ALIKE = .01
# The selling range runs from the cheapest listing to the fourth cheapest, within the cheaper half of the listings.
RANGE_DEPTH = 4
# How far a price may move when it becomes a whole number of a currency: the trade takes whole numbers only (Fabi's
# variant C, 20.12.2026: "1,4 Chaos" cannot be listed).
LISTABLE_LOSS = .1


# Words a short modifier name can do without, in both languages: "+26 to Strength" names "Strength".
FILLER = {"adds", "to", "total", "increased", "zu", "fügt", "bis", "hinzu", "erhöhte", "erhöhter",
          "erhöhtes", "erhöhten", "insgesamt", "gesamte", "gesamter", "gesamtes", "gesamten", "gesamtem"}
# German adjectives keep the case of "zu maximalem Mana"; on a chip they read as in a heading.
SHORTER = {"maximum": "max.", "maximalem": "max.", "maximalen": "max.", "maximaler": "max.", "maximales": "max.",
           "allen": "alle", "Elementarwiderständen": "Elementarwiderstände", "Widerständen": "Widerstände",
           "Attributen": "Attribute"}
# "12% of Armour also applies to Cold Damage": what follows the number belongs to it.
PART_OF = {"of", "des", "der", "eures", "eurer", "von", "per", "pro"}
# "+1 Meter zur Ausweichrollen-Distanz": a unit says nothing without its number either.
UNITS = {"meter", "metre", "metres", "sekunde", "sekunden", "second", "seconds"}
# What else joins the number to the name behind it: "+12 zur Stufe aller Fertigkeiten", "+12 gesamt zu Stärke".
LEADING = {"zur", "zum", "gesamt"}
JOINING = FILLER | LEADING | {"angriffen"}
NUMBER_WORD = re.compile(r"[-+]?\d+(?:[.,]\d+)?%?")
SHORT_LENGTH = 26


def short_label(text, limit=SHORT_LENGTH):
    """A modifier without its numbers and filler words, cut to `limit` characters, for chips. The
    roll range of advanced text goes, too: "+11(10-13)% to Chaos Resistance" is "Chaos Resistance"."""
    text = re.sub(r"\(-?\d[\d.,]*--?\d[\d.,]*\)", "", text)
    # "Angriffen" goes with its "Fügt" only: "Kosteneffizienz von Angriffen" needs its last word.
    plain = re.sub(r"\bFügt Angriffen\b", " ", re.sub(r"[+-]?\d+(?:[.,]\d+)?\s*%?", " ", text))
    words = [SHORTER.get(word, word) for word in plain.split()
             if word.casefold().strip("()") not in FILLER and word not in ("%", "+", "-", "–")]
    if NUMBER_WORD.match(text):
        while len(words) > 1 and words[0] in LEADING:  # "+254 zur Betäubungsschwelle", "+12 gesamt zu Stärke"
            words.pop(0)
    label = " ".join(words).rstrip(":") or text
    return label if len(label) <= limit else label[:limit - 1].rstrip() + "…"


def whole_label(text):
    """A modifier's whole name for a chip that goes on in the next line: only the number it begins with goes, and
    the filler around it. A number within the sentence stays, "Gain Deflection Rating equal to 21% of Evasion
    Rating" says nothing without it. The end stays, too ("… mit Angriffen"): only the "hinzu" of a "Fügt" that went
    goes with it."""
    words = re.sub(r"\(-?\d[\d.,]*--?\d[\d.,]*\)", "", text).split()
    number = lambda word: word in ("%", "+", "-", "–") or NUMBER_WORD.fullmatch(word)
    if len(words) > 1 and words[-2].endswith(":") and number(words[-1]):
        words.pop()
    start = next((index for index, word in enumerate(words)
                  if not number(word) and word.casefold().strip("()") not in JOINING), 0)
    # Without a number in front there is nothing to leave out: "Fügt einer Karte Abgründe hinzu" is the whole name.
    if start and (not any(map(number, words[:start])) or words[start].casefold() in PART_OF | UNITS):
        return " ".join(words)
    if start and words[0] == "Fügt" and words[-1] == "hinzu":
        words.pop()
    words = words[start:]
    # Only the words right behind the number read as in a heading, "Schaden von allen Quellen" keeps its case.
    head = next((index for index, word in enumerate(words) if word not in SHORTER), len(words))
    shown = [SHORTER[word] if index < head or word.startswith("maxim") and word in SHORTER else word
             for index, word in enumerate(words)]
    return " ".join(shown).rstrip(":") or text


def unit_label(currency, language):
    """The short name of a currency: German only in German, Hybrid names it as the game does in English."""
    names = SHORT_UNITS.get(currency)
    return names[language != "de"] if names else currency


def price_text(value, language, unit=None):
    """A price of `unit` as the HUD's market prices write it (poe2_market.format_price, Fabi 20.12.2026: the price
    check follows the HUD, "0,0034 [Divine]" reads "<0,1"): Exalted and Chaos Orbs whole, any other currency with
    one decimal. Without a unit, as the windows outside the price check still write it: whole numbers from 10, one
    decimal below, two below 1; below 0.1 two digits that are not zero, so a scroll worth 0.0126 Exalted Orbs reads
    0.013 instead of 0.01."""
    if unit is not None:
        return format_price(value, language, unit)
    if value >= 10:
        text = f"{round(value):d}"
    elif value >= 1:
        text = f"{round(value, 1):g}"
    elif value >= .1 or value <= 0:
        text = f"{round(value, 2):g}"
    else:
        text = f"{value:.{1 - math.floor(math.log10(value))}f}".rstrip("0")
    return text.replace(".", ",") if language != "en" else text


@dataclass(frozen=True)
class PriceSummary:
    """The listings' prices in the currency of the cheapest one; with exchange rates an Exalted price worth a Chaos
    Orb or more in Chaos Orbs (poe2_market.readable_price, Fabi 19.12.2026: "21 Chaos", not "300 Ex"). `values`
    holds each listing's price in list order, None where it cannot be compared (another currency without exchange
    rates)."""
    count: int
    amount: float
    currency: str
    alike: int
    values: tuple

    @property
    def known(self):
        return sorted(value for value in self.values if value is not None)

    def sell_range(self):
        """(low, high): quick sale at the cheapest price, patient sale at the fourth cheapest; with few listings
        within the cheaper half, so one expensive listing does not stretch the range."""
        known = self.known
        if not known:
            return None
        return known[0], known[min(RANGE_DEPTH, (len(known) + 1) // 2) - 1]

    def next_price(self):
        """The first price above the cheapest one, None if all match."""
        return next((value for value in self.known if value > self.known[0] * (1 + ALIKE)), None)


def _rate(rates, currency):
    value = (rates or {}).get(currency)
    return float(value) if type(value) in (int, float) and value > 0 else None


def _amounts(value, currency, rates):
    """(amount, currency) of a price of `value` `currency` in each of Divine, Chaos and Exalted Orbs and its own
    currency that `rates` knows, the most valuable first; without its own rate only as it is."""
    own = _rate(rates, currency)
    units = [currency]
    if own:
        units = sorted(dict.fromkeys((*(unit for unit in QUOTE_UNITS if _rate(rates, unit)), currency)),
                       key=lambda unit: -_rate(rates, unit))
    return [(value if unit == currency else value * own / _rate(rates, unit), unit) for unit in units]


def shown_price(value, currency, rates=None, *, loss=LISTABLE_LOSS):
    """(amount, currency) a converted price reads in (Fabi, 20.12.2026): as poe2_market.readable_unit the most
    valuable of Divine, Chaos and Exalted Orbs and its own currency the price is worth at least one of, but only where
    its number as format_price writes it (whole, or one decimal in Divine Orbs) lies within `loss` of the price.
    1,43 Chaos Orbs read "10 [Exalted]", not "1 [Chaos]"; 1,5 Divine Orbs stay. Below every such number the least
    valuable, as it is: 0,3 Exalted Orbs read "<1"."""
    amounts = _amounts(value, currency, rates)
    for amount, unit in amounts:
        step = 1 if unit in WHOLE_UNITS else .1
        shown = math.floor(amount / step + .5) * step
        if amount >= 1 and abs(shown - amount) <= loss * amount:
            return amount, unit
    return amounts[-1]


def shown_quote(quote):
    """A market quote (poe2_market.MarketQuote) in the currency it reads in as the HUD writes prices (shown_price):
    10 Exalted Orbs as "10 [Exalted]", not as 1,43 Chaos Orbs, "1 [Chaos]" (Fabi, 20.12.2026)."""
    if not quote.values:
        return quote.priced_in(None)
    auto = quote.priced_in(None)
    rates = {unit: 1 / value for unit, value in quote.values if value}
    return quote.priced_in(shown_price(auto.value, auto.unit, rates)[1])


def count_text(value, language):
    """How many of an item one orb buys, "310" or "2,5": whole from 10 on, one decimal below, as format_price writes
    Chaos and Divine Orbs."""
    return format_price(value, language, "Chaos Orb" if value >= 10 else "Divine Orb")


def shown_text(value, currency, rates, language):
    """(text, currency) of shown_price: "10", "Exalted Orb"."""
    amount, unit = shown_price(value, currency, rates)
    return price_text(amount, language, unit), unit


def listable_price(value, currency, rates=None, *, loss=LISTABLE_LOSS):
    """(whole number, currency) a player lists a price of `value` `currency` for (Fabi's variant C, 20.12.2026): in
    the most valuable of Divine, Chaos and Exalted Orbs and the price's own currency whose nearest whole number lies
    within `loss` of the price. With 1 Chaos Orb at 7 Exalted Orbs, 1.4 Chaos Orbs list for 10 Exalted Orbs (1 Chaos
    Orb would lose 29 %), 2 Chaos Orbs stay 2 and 1.5 Divine Orbs list in Chaos Orbs. Below every such number the
    least valuable of them, at least 1: an item worth 0.3 Exalted Orbs lists for 1. Without exchange rates the price
    keeps its currency. `rates` holds each currency's value in any one unit, as market_exchange_rates gives it."""
    amounts = _amounts(value, currency, rates)
    for amount, unit in amounts:
        whole = math.floor(amount + .5)
        if whole >= 1 and abs(whole - amount) <= loss * amount:
            return whole, unit
    amount, unit = amounts[-1]
    return max(1, math.floor(amount + .5)), unit


def sale_prices(low, high, currency, rates=None):
    """("Schnell weg", "Mit Geduld") of a selling range from `low` to `high` `currency`, each as a player lists it
    (listable_price): the first from the cheapest comparable listing, the second from the top of the range. The second
    is None where it would not list for more than the first, as with a single listing; both may differ in currency."""
    quick, patient = listable_price(low, currency, rates), listable_price(high, currency, rates)

    def worth(price):
        return price[0] * (_rate(rates, price[1]) or 1)

    return (quick, patient) if worth(patient) > worth(quick) * (1 + 1e-9) else (quick, None)


def sale_range(quick, patient):
    """The two prices of sale_prices as the old range with the same whole numbers (option "Spanne", Fabi,
    20.12.2026): (number, currency) parts, one "10–14" where both list in one currency, "10" and "2" where they do not
    ("10 [Exalted] – 2 [Chaos]"), the quick price alone without a patient one."""
    if patient is None:
        return ((str(quick[0]), quick[1]),)
    if patient[1] == quick[1]:
        return ((f"{quick[0]}–{patient[0]}", quick[1]),)
    return ((str(quick[0]), quick[1]), (str(patient[0]), patient[1]))


def listed_text(price, language):
    """"10 Erhabene": a listable price with its currency's short name, which the prose shows as the currency's
    picture."""
    amount, currency = price
    return f"{amount} {unit_label(currency, language)}"


def summarize_prices(prices, rates=None):
    """A PriceSummary of (amount, currency) per listing, or None without a usable price.

    With exchange rates all listings in a currency with a rate compare, and the summary names them in the unit the
    cheapest one reads best in (readable_price); without them only those in the first listing's currency, as
    listed."""
    prices = [(float(amount), currency) for amount, currency in prices
              if type(amount) in (int, float) and amount > 0 and currency]
    if not prices:
        return None
    worth = [amount * rate if (rate := _rate(rates, currency)) else None for amount, currency in prices]
    if any(value is not None for value in worth):
        cheapest = min((index for index, value in enumerate(worth) if value is not None), key=worth.__getitem__)
        amount, currency = readable_price(*prices[cheapest], rates)
        unit = worth[cheapest] / amount
        # A listing in the summary's own currency keeps its amount as listed, without rounding errors.
        values = tuple(None if value is None else listed if kind == currency else value / unit
                       for value, (listed, kind) in zip(worth, prices))
    else:
        currency = prices[0][1]
        values = tuple(amount if unit == currency else None for amount, unit in prices)
        amount = min(value for value in values if value is not None)
    alike = sum(value is not None and value <= amount * (1 + ALIKE) for value in values)
    return PriceSummary(len(prices), amount, currency, alike, values)
