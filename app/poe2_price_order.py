"""The order of a price check's listings: cheapest or dearest first, and by points (Fabi, 28.12.2026: "wenn man die
Richtung umdrehen will beim Preis schließen sich die Angebote und man muss neu suchen"). Mixed into the views that show
the listings in one card (poe2_price_detail.DetailMixin).

A click on "Preis" never takes the listings away. Where all of them are loaded they stand the other way round at once;
where GGG holds more, its dearest are asked for while the ones on screen stay, and a second click brings those back
without a search. What the item is worth is read from the cheapest listings, whichever way they stand (`_valued`), and
so is all another view, a what-if or the memory of the last minutes goes on with. A changed or a new search begins with
the cheapest again.
"""

from types import SimpleNamespace

from poe2_item_actions import _ranked_worth
from poe2_search_memory import memory_of
from poe2_weighted_ui import listings_by_points

TURNED = "Reihenfolge umgedreht"


class OrderMixin:
    # The listings as the search found them, cheapest first, while the dearest stand on screen (`unturned`) or are on
    # their way (`turning`).
    unturned = turning = None
    answer_words = ""
    # True while the search for the dearest starts: it takes nothing away.
    turn_starts = False
    # True while the order is written by the view itself: the search is no other one.
    ordering = False
    by_points = False
    points = {}

    def _orders(self):
        return self.text("Günstigste zuerst", "Cheapest first"), self.text("Teuerste zuerst", "Most expensive first")

    def _set_order(self, order):
        self.ordering = True
        try:
            self.price_order.set(order)
        finally:
            self.ordering = False

    def _query_changed(self, *_):
        if not self.ordering:
            super()._query_changed(*_)

    def _invalidate_results(self):
        if self.turn_starts:
            return
        self.unturned = self.turning = None
        if self.price_order.get() != (first := self._orders()[0]):
            self._set_order(first)
        super()._invalidate_results()

    # ---- cheapest or dearest first

    def _turn_order(self):
        if self.by_points:
            self._toggle_points()  # back to GGG's order by price, with the listings that are here
        elif self.request_job is not None or self.found_with is None or len(self.offers) < 2:
            return
        elif self.unturned is not None:
            self._turn_back()
        else:
            self._turn()

    def _turn(self):
        found = SimpleNamespace(offers=list(self.offers), seen=set(self.seen_offers), found_with=self.found_with,
                                cursor=self.next_cursor, total=self.found_total, rates=self.offer_rates,
                                at=self.answered_at, left_out=self.left_out, message=self.answer_words)
        self._set_order(self._orders()[1])
        if self.next_cursor is None and (self.found_total or 0) <= len(self.seen_offers):
            self.unturned = found
            self.found_with = self._criteria()
            rates = found.rates
            # Within one price the newest stays above, as GGG sends them.
            if rates:
                self.offers.sort(key=lambda row, worth=_ranked_worth(rates, True): worth(row[0]))
            else:
                self.offers.reverse()
            self._order_listings()
            self._paint_offers_head()
            return
        self.turning, self.turn_starts = found, True
        try:
            self._search_offers(reason=TURNED)
        finally:
            self.turn_starts = False
        if self.turning is not None and self.request_job is None:
            self._stay()  # refused before it was sent

    def _stay(self):
        """No answer: the listings are still there, so is their order."""
        self.offer_rates, self.turning = self.turning.rates, None
        self._set_order(self._orders()[0])
        self._paint_offers_head()

    def _turn_back(self):
        """The cheapest first again, as far as they were loaded; no search."""
        found, self.unturned = self.unturned, None
        self._set_order(self._orders()[0])
        self.offers[:], self.seen_offers = found.offers, found.seen
        self.found_with, self.next_cursor, self.found_total = found.found_with, found.cursor, found.total
        self.offer_rates, self.answered_at, self.left_out = found.rates, found.at, found.left_out
        if self.next_cursor and self.SHOW_MORE:
            self.more.pack(fill="x", pady=(self.px(5), 0))
        else:
            self.more.pack_forget()
        self._order_listings()
        self._status(found.message)
        self._offers_changed()

    def _await_offers(self, flight):
        super()._await_offers(flight)
        if self.turning is not None:
            # The listings stay, so does the line above them: the arrow alone says that more are on their way.
            self._status(self.turning.message)
            self._paint_offers_head()

    def _show_page(self, page, *args, **options):
        if self.turning is not None:
            if not page.offers:
                self._stay()
                return
            self.unturned, self.turning = self.turning, None
            self._close_preview()
            self.offers.clear()
            self.seen_offers.clear()
            for child in self.results.winfo_children():
                child.destroy()
        super()._show_page(page, *args, **options)
        # What the search itself said: a limit GGG named later is over by the time the listings come back.
        self.answer_words = self.message.cget("text")

    def _offer_error(self, *args, **options):
        if self.turning is not None:
            self._stay()
        super()._offer_error(*args, **options)

    def _search_clicked(self, reason=None):
        if self.unturned is not None and self.request_job is None:
            # "Neu suchen" asks GGG for both ends again, the cheapest first.
            if (memory := memory_of(self.app)) is not None:
                memory.forget(self.found_with, self._search_variant(self.offer_rates))
            self._turn_back()
        super()._search_clicked(reason)

    def _search_offers(self, cursor=None, reason=None):
        if cursor is None and self.unturned is not None and self.request_job is None:
            self._turn_back()  # a new search asks for the cheapest
        super()._search_offers(cursor, reason)

    # ---- what goes on with the listings takes the cheapest

    def _valued(self):
        return self.offers if self.unturned is None else self.unturned.offers

    def _keep_item(self):
        if self.unturned is None:
            super()._keep_item()

    def handover(self):
        found = self.unturned or self.turning
        if found is None:
            return super().handover()
        return SimpleNamespace(criteria=found.found_with, offers=tuple(offer for offer, _, _ in found.offers),
                               rates=found.rates, cursor=found.cursor, at=found.at, left_out=found.left_out,
                               total=found.total)

    def _search_state(self):
        state = super()._search_state()
        state.order = self._orders()[0]
        return state

    def _handed_state(self):
        state = super()._handed_state()
        if found := self.unturned or self.turning:
            state.flight, state.message = None, found.message
        return state

    def _whatif_snapshot(self):
        if self.unturned is not None:
            self._turn_back()
        return super()._whatif_snapshot()

    # ---- by points

    def _toggle_points(self):
        """The loaded listings by their modifiers' points and back to GGG's order by price; no search."""
        self.by_points = not self.by_points
        self._order_listings()
        self._paint_offers_head()

    def _order_listings(self):
        rows, self.points = list(self.offers), {}
        if self.by_points:
            league, query = self.found_with
            rates = self._exchange_rates(league) or {}

            def worth(offer):
                rate = rates.get(offer.currency)
                return rate and offer.amount * rate
            ranked = listings_by_points(self, worth)
            rows, self.points = [row for _points, row in ranked], {row[0].id: points for points, row in ranked}
        self._close_preview()
        for child in self.results.winfo_children():
            child.destroy()
        status = self.found_with[1]["query"].get("status", {}).get("option", "")
        for offer, gear, card in rows:
            self._draw_offer(offer, gear, card, status)
