"""An item copied in the game as a search of the Item-Finder: the one "Item-Finder öffnen" in its price check gives, without
the price check (Fabi, 28.12.2026: "eine Möglichkeit auch hier wieder ein Item zu importieren, falls man nicht direkt aus dem
Preis Check hierhergekommen ist")."""

from poe2_build_items import RARITY_HEADER
from poe2_item_actions import market_corruption_scope, market_trade_bases, trade_item
from poe2_item_actions_ui import TradeDialog, _ModifierControls
from poe2_item_finder import finder_data
from poe2_item_finder_own import own_search
from poe2_price_verdict import smart_selection
from poe2_price_views import VIEWS, SaleView, view_key
from poe2_pseudo_list import OwnLines, says_more


class NoSearch(ValueError):
    """str(): "empty" without an item in the text, "unique", "unknown" where the finder has no such base."""


class Flag:
    """A checkbox without a window."""

    def __init__(self, value):
        self.value = bool(value)

    def get(self):
        return self.value

    def set(self, value):
        self.value = bool(value)


class FirstChecks(OwnLines):
    """The rows of an item's price check with what is checked when it opens. The price check's own methods decide."""
    COMPUTED = TradeDialog.COMPUTED
    _build_controls, _section_of, _stand_in = TradeDialog._build_controls, TradeDialog._section_of, TradeDialog._stand_in
    _every_modifier, _take_every_modifier = TradeDialog._every_modifier, TradeDialog._take_every_modifier
    selected_modifiers, _release = TradeDialog.selected_modifiers, TradeDialog._release
    mod_list = None

    def __init__(self, app, item, raw):
        self.app, self.listing, self.raw = app, item, raw
        self.filter_rows, self.selection = [], {}
        self._build_controls()

    def _new_controls(self, row, *, side="", tier=None, total=None, covers=()):
        controls = _ModifierControls(row, Flag(row.selected), None, None, None, side=side, total=total,
                                     covers=total.covers if total else tuple(covers))
        self.filter_rows.append(controls)
        return controls

    def _check_rolls(self):
        """Only a unique goes by its rolls."""

    def _mod_lists(self):
        return ("pseudo", "base") if says_more(self.filter_rows, self.listing.rarity == "rare") else ("base",)

    def _check_every_modifier(self):
        # The Verdict and the small views choose for themselves (SaleView._build_controls).
        smart = smart_selection(self.listing) if issubclass(VIEWS[view_key(self.app)][0], SaleView) else None
        for controls in self.filter_rows if smart is not None else ():
            controls.checked.set(controls.modifier.id in smart.checked)
        TradeDialog._check_every_modifier(self)


def copied_search(app, raw):
    """The Own (poe2_item_finder_own) of an item's text, NoSearch if there is none."""
    gear = TradeDialog._copied_gear(raw or "")
    item = trade_item(gear) if gear else None
    if item is None:
        header = RARITY_HEADER.search(raw or "")
        raise NoSearch("unknown" if header and raw[header.end():].strip() else "empty")
    if item.unique or item.rarity == "unique":  # unidentified it has no name yet
        raise NoSearch("unique")
    rows = tuple((controls.modifier, controls.checked.get(), False, "") for controls in FirstChecks(app, item, raw).filter_rows)
    bases = market_trade_bases(item, "en") if item.category else ()
    own = own_search(finder_data(), item, rows, bases[0][0] if bases else "", uncorrupted=market_corruption_scope(item)[1])
    if own is None:
        raise NoSearch("unknown")
    return own
