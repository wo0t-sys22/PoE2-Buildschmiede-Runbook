"""Was wäre wenn in the price check (Fabi, 20.12.2026): take a modifier off the copied item, add another, search the
changed item, and go back to the item as it is. Mixed into TradeDialog, so every view has it; the item text work is
poe2_price_whatif's, the crafting suggestions poe2_price_recipes'.

- "Mod entfernen" in a modifier row's bounds panel takes its affix off the item text; a total of several affixes
  offers each. The item is read again: free slots, totals and the defence follow.
- "+ Mod hinzufügen" adds a filter row as before; it now counts as a change as well.
- A changed item shows a sand chip "Was wäre wenn" beside its name with "Original" below it, each removed affix as a
  struck-through row with "Zurückholen" in its section and each added modifier with a "neu" tag. "Original" brings
  back the item as it is, with the listings it had: no second request. A what-if is never logged as a check.
- The Verdict view offers what a craft could bring (Omen of Light on a focus): one click searches the item with
  the modifier, the card then compares the two prices with what one try costs.
"""

import tkinter as tk
from types import SimpleNamespace

from poe2_build_items import display_lines, item_card
from poe2_hud_icons import hud_icon
from poe2_item_actions import _market_roll_text, trade_item, trade_league_name
from poe2_overlay_controls import BRAND_SAND

COMPUTED = ("map", "weapon", "defence", "pseudo")
# The filter groups of modifiers an item can lose: not implicits, runes or enchantments.
EXPLICIT = ("explicit", "desecrated", "crafted", "fractured", "mutated")
# The abyss green of desecrated modifiers (poe2_price_views.CHIP_COLORS): the colour of the Omen of Light card.
DESECRATED = "#b8d77d"


class WhatIfMixin:
    """The what-if of a TradeDialog. `whatif` is None for the item as it is, else SimpleNamespace(origin, removed,
    inserted, recipe, changed): the item as it was with its listings, the keys of its affixes taken off
    (poe2_price_whatif.Affix.key), the poe2_price_whatif.Insert modifiers it got and the crafting Suggestion it shows,
    if any."""
    whatif = None

    # ---- the state

    def _whatif_affixes(self, raw=None, listing=None):
        """The explicit affixes of an item text, worked out once per text."""
        from poe2_price_whatif import item_affixes

        raw, listing = raw or self.raw, listing or self.listing
        cached = getattr(self, "whatif_parsed", None)
        if cached is None or cached[0] != raw:
            cached = self.whatif_parsed = (raw, item_affixes(raw, listing) if raw and listing else ())
        return cached[1]

    def _whatif_snapshot(self):
        """The item as it is now, with what restores it: its text, rows and listings."""
        trial = getattr(self, "trial", None)
        if trial is not None:
            # A free affix being tried: the item as it was before the trial.
            origin = SimpleNamespace(**vars(trial.original))
        else:
            origin = SimpleNamespace(raw=self.raw, gear=self.gear, listing=self.listing, card=self.card,
                                     offers=list(self.offers), rates=self.offer_rates, cursor=self.next_cursor,
                                     total=self.found_total, at=self.answered_at, left_out=self.left_out,
                                     assessment=getattr(self, "assessment", None),
                                     selection=self.selected_modifiers(), tolerance=self._tolerance_now(),
                                     spans=self._whatif_spans(), upgrades=getattr(self, "upgrades", ()),
                                     found_with=self.found_with, state=self._search_state())
        origin.affixes = self._whatif_affixes(origin.raw, origin.listing)
        # Base, rarity and every other filter come back with it; the added modifiers are the first change.
        origin.state.rows = tuple(row for row in origin.state.rows if not row.added)
        origin.bounds = self._whatif_bounds() if trial is None else {}
        return origin

    def _whatif_spans(self):
        """Each free row's own span as typed (learned, loosened or by hand; "" for the window's)."""
        return {controls.modifier.id: controls.tolerance.get().strip() for controls in self.filter_rows
                if controls.saved_bounds is None and not controls.manual_bounds}

    def _whatif_bounds(self):
        """{(filter, text): (min, max, saved bounds)} of the rows fixed or set by hand: they stay as they were where
        the changed item keeps the same line."""
        return {(controls.modifier.id, controls.modifier.text): (controls.minimum.get(), controls.maximum.get(),
                                                                 controls.saved_bounds)
                for controls in self.filter_rows
                if not controls.added and (controls.saved_bounds is not None or controls.manual_bounds)}

    def _whatif_added(self):
        """The rows added from the affix database, to draw them again on the changed item."""
        return tuple(SimpleNamespace(side=controls.side, row=controls.modifier, checked=controls.checked.get(),
                                     bounds=(controls.minimum.get(), controls.maximum.get()),
                                     manual=controls.manual_bounds)
                     for controls in self.filter_rows if controls.added)

    def _whatif_begin(self):
        """Keep the item as it is before its first change. A free affix being tried becomes one of the changes."""
        trial = getattr(self, "trial", None)
        if self.whatif is None:
            self.whatif = SimpleNamespace(origin=self._whatif_snapshot(), removed=frozenset(), inserted=(),
                                          recipe=None, changed=None)
        if trial is not None:
            from poe2_price_whatif import GERMAN, Insert

            # Ended first: _whatif_set begins again and finds the what-if standing.
            self.trial = None
            upgrade = trial.upgrade
            german = bool(GERMAN.search(self.whatif.origin.raw or ""))
            lines = tuple((upgrade.german if german else upgrade.line).split(" / "))
            insert = Insert(upgrade.side, "explicit", upgrade.tier, lines)
            self._whatif_set(self.whatif.removed, (*self.whatif.inserted, insert))

    # What an item brings back from the crafting workbench (poe2_crafting_recheck.Recheck), until the check opens.
    back = None
    # The modifiers checked before any chosen by hand or in another view (_build_controls).
    first_checks = None

    def _unchosen(self):
        """Whether the search is still the one the check chose."""
        return self.selected_modifiers() == self.first_checks

    def _open_changed(self, change, handover=None):
        """An item back from the crafting workbench (Fabi, 28.12.2026): the item as it was copied, with the listings it
        had, and on top what changed there. Searched as an item just copied. False when it does not read as an item."""
        from poe2_price_whatif import item_affixes

        self._take_over(handover)
        # Checked as the view chooses, not by hand: then it chooses anew for the changed item.
        chosen = {} if self._unchosen() else None
        self._whatif_begin()
        if change.base:
            gear = self._copied_gear(change.base)
            listing = trade_item(gear) if gear else None
            if listing is not None:
                self.whatif.changed = SimpleNamespace(raw=change.base, listing=listing,
                                                      affixes=item_affixes(change.base, listing))
        if not self._whatif_set(change.removed, change.inserted, fresh=change.inserted, selection=chosen):
            self.whatif = None
            return False
        self._start_open_search(None)
        return True

    def _whatif_set(self, removed, inserted, *, fresh=(), recipe=None, selection=None):
        """Show the item without the `removed` affixes and with the `inserted` modifiers; `fresh` inserts start
        checked, `selection` stands in for the checks of now. False when the changed text does not read as an item."""
        from poe2_price_whatif import changed_raw, inserted_stats, row_stats

        self._whatif_begin()
        state = self.whatif
        origin, added = state.origin, self._whatif_added()
        removed, inserted = frozenset(removed), tuple(inserted)
        if not removed and not inserted and state.changed is None:
            self._whatif_restore(added)
            return True
        source = state.changed or origin
        raw = changed_raw(source.raw, source.listing, source.affixes, removed, inserted)
        gear = self._copied_gear(raw) if raw else None
        listing = trade_item(gear) if gear else None
        if listing is None:
            self.window.bell()
            return False
        selection = self.selected_modifiers() if selection is None else selection
        tolerance, spans = self._tolerance_now(), self._whatif_spans()
        bounds = {**origin.bounds, **self._whatif_bounds()}
        state.removed, state.inserted, state.recipe = removed, inserted, recipe
        if getattr(self, "trial", None) is not None:
            self.trial = None
        self._whatif_show(raw, gear, listing, item_card(gear, self.language), selection, tolerance, spans, bounds,
                          added, fresh)
        # The modifier put in stays, whatever else goes for it.
        stats = inserted_stats(inserted, listing.category)
        self._drop_beyond_limit([controls for controls in self.filter_rows if row_stats(controls.modifier.id) & stats])
        self._query_changed()
        return True

    def _whatif_restore(self, added=()):
        """The item as it is. Without added rows its listings come back as they were, without a request."""
        state = self.whatif
        if state is None:
            return
        origin = state.origin
        if getattr(self, "trial", None) is not None:
            self.trial = None
        if added:
            state.removed, state.inserted, state.recipe, state.changed = frozenset(), (), None, None
        else:
            self.whatif = None
            self.handed = origin.state
        self.mod_list = origin.state.mod_list  # its checks belong to that list
        self._whatif_show(origin.raw, origin.gear, origin.listing, origin.card, origin.selection, origin.tolerance,
                          origin.spans, origin.bounds, added)
        if added or not origin.offers:
            self._query_changed()
            return
        self._whatif_offers(origin)

    def _whatif_offers(self, origin):
        """The original's listings drawn again, as its search found them."""
        self.offer_rates = origin.rates
        for offer, gear, card in origin.offers:
            self.seen_offers.add(offer.id)
            self.offers.append((offer, gear, card))
            self._draw_offer(offer, gear, card, "securable")
        self.found_with = origin.found_with
        self.next_cursor = getattr(origin, "cursor", None)
        self.found_total = getattr(origin, "total", None)
        self.answered_at, self.left_out = getattr(origin, "at", None), getattr(origin, "left_out", False)
        if self.next_cursor and self.SHOW_MORE:
            self.more.pack(fill="x", pady=(self.px(5), 0))
        if hasattr(self, "searched"):
            self.searched = True
        if hasattr(self, "answered"):
            self.answered = self.generation
        self._status("")
        self._offers_changed()

    def _whatif_show(self, raw, gear, listing, card, selection, tolerance, spans, bounds, added, fresh=()):
        """Draw `listing` in place of the item shown, with the rows as they were chosen: checks, tolerance, spans,
        fixed bounds, added rows and the open folds."""
        opened = [fold.caption for fold in getattr(self, "folds", ()) if fold.shown]
        canvas = getattr(self, "canvas", None)
        first = canvas.yview()[0] if canvas is not None and canvas.winfo_exists() else None
        if "pseudo" not in self._mod_lists():
            # Only the item's own lines so far: a first total opens "Pseudo", as on an item just copied. Its check
            # stood in a list nobody saw (Review 28.12.2026: life added to an amulet on the bench).
            self.mod_list = None
        self.pseudo_tab = False  # the changed item's own totals decide whether there is that list
        self.listing, self.gear, self.raw, self.card = listing, gear, raw, card
        self.selection, dropped, handed = dict(selection), self._dropped_now(), self.handed is not None
        self._render_item()
        if not handed:  # the original's rows come back with their own
            self._keep_dropped(dropped)
        self._set_tolerance(tolerance)
        for controls in self.filter_rows:
            kept = bounds.get((controls.modifier.id, controls.modifier.text))
            span = spans.get(controls.modifier.id)
            controls.updating = True
            try:
                if kept is not None:
                    controls.minimum.set(kept[0])
                    controls.maximum.set(kept[1])
                    controls.saved_bounds = kept[2]
                    controls.manual_bounds = kept[2] is None
                elif span and span != controls.tolerance.get().strip():
                    controls.tolerance.set(span)
            finally:
                controls.updating = False
            if kept is None and span:
                self._set_bounds(controls)
        for entry in added:
            if any(controls.modifier.id == entry.row.id for controls in self.filter_rows):
                continue
            controls = self._new_controls(entry.row, side=entry.side, added=True)
            controls.checked.set(entry.checked)
            if entry.manual:
                self._write_bounds(controls, *entry.bounds)
                controls.manual_bounds = True
            if self.affix_sections:
                self._draw_row(controls, self.affix_sections[entry.side].rows)
        if added:
            self._render_empty_slots()
        if fresh:
            from poe2_price_whatif import inserted_stats, row_stats

            stats = inserted_stats(fresh, listing.category)
            # A checked total counts its lines already (an elemental resistance); a craft's own modifier is searched as
            # it is.
            counted = () if self.whatif is None or self.whatif.recipe else self._covered_rows()
            for controls in self.filter_rows:
                if (controls.side not in COMPUTED and row_stats(controls.modifier.id) & stats
                        and not any(controls is other for other in counted)):
                    controls.checked.set(True)
        for fold in getattr(self, "folds", ()):
            if fold.caption in opened and not fold.shown:
                fold.show(True)
        self._whatif_paint_header()
        if first is not None:
            self.window.after_idle(lambda: canvas.winfo_exists() and canvas.yview_moveto(first))

    def _whatif_settle(self):
        """After a row was added or removed: an item without any change is the original again."""
        state = self.whatif
        if state is None:
            return
        if state.removed or state.inserted or state.changed or any(controls.added for controls in self.filter_rows):
            self._whatif_paint_header()
            return
        origin = state.origin
        if self.raw != origin.raw or getattr(self, "trial", None) is not None:
            self._whatif_restore(())
            return
        # Only rows were added, and they are gone again: the window stays as it is, the original's listings come
        # back while the search is the original's again.
        self.whatif = None
        self._whatif_paint_header()
        if (origin.offers and not self.offers and self.request_job is None
                and self.selected_modifiers() == origin.selection and self._tolerance_now() == origin.tolerance):
            self._whatif_offers(origin)
        else:
            self._offers_changed()

    def _whatif_original(self):
        self._whatif_restore(())

    def _handed_item(self):
        """(item text, checked rows, listings) for the view this one hands over to: the item as it is, never the
        what-if, which only this window marks."""
        if self.whatif is None:
            return self.raw, self.selected_modifiers(), self.handover()
        return self.whatif.origin.raw, self.whatif.origin.selection, None

    # ---- removing and restoring

    def _whatif_targets(self, controls):
        """[(button text, affix keys, insert indexes)] a row can take off the item: one for a modifier, one per
        affix for a total of several (110% increased Energy Shield of a T1 and a T3 prefix)."""
        from poe2_price_whatif import row_affixes

        if (controls.side in COMPUTED or self.listing is None or self.listing.unique or not self.raw
                or controls.modifier.id.partition(".")[0] not in EXPLICIT):
            return []
        state = self.whatif
        affixes = state.origin.affixes if state else self._whatif_affixes()
        removed = state.removed if state else frozenset()
        inserted = state.inserted if state else ()
        keys, inserts = row_affixes([affix for affix in affixes if affix.key not in removed], controls.modifier,
                                    inserted, self.listing.category)
        if not keys and not inserts:
            return []
        if len(keys) + len(inserts) == 1:
            lines = (next(affix for affix in affixes if affix.key == keys[0]).lines if keys
                     else inserted[inserts[0]].lines)
            label = (self.text("Mod entfernen", "Remove modifier") if len(lines) == 1 else
                     self.text(f"Mod entfernen ({len(lines)} Zeilen)", f"Remove modifier ({len(lines)} lines)"))
            return [(label, keys, inserts)]
        by_key = {affix.key: affix for affix in affixes}
        targets = []
        for key in keys:
            affix = by_key[key]
            # "P1", as the rows' tags write it.
            side = self.text("Präfix" if affix.side == "Prefix" else "Suffix", (affix.side or "").lower())
            place = f"{affix.side[0]}{affix.tier}" if affix.side and affix.tier else side
            targets.append((self.text(f"{place} entfernen", f"Remove {place}").strip(), (key,), ()))
        for index in inserts:
            targets.append((self.text("Neuen Mod entfernen", "Remove new modifier"), (), (index,)))
        return targets

    def _whatif_remove_buttons(self, controls, parent):
        """"Mod entfernen" on a line of its own at the bottom of a row's bounds panel."""
        if controls.added:
            targets = [(self.text("Mod entfernen", "Remove modifier"), None, None)]
        else:
            targets = self._whatif_targets(controls)
        if not targets:
            return
        px = self.px
        row = tk.Frame(parent, bg=parent.cget("bg"))
        slaves = parent.pack_slaves()
        # Packed first at the bottom, so the bounds keep their line above it.
        row.pack(side="bottom", fill="x", pady=(px(8), 0), **({"before": slaves[0]} if slaves else {}))
        for label, keys, inserts in targets:
            if keys is None:
                command = (lambda: self._remove_affix(controls))
            else:
                command = (lambda keys=keys, inserts=inserts: self.window.after_idle(
                    lambda: self._whatif_remove(keys, inserts)))
            button = self._button(row, label, command)
            button.image = hud_icon(button, "trash", px(12), self.colors.text)
            button.configure(image=button.image, compound="left")
            button.pack(side="left", padx=(0, px(6)))

    def _whatif_remove(self, keys, inserts=()):
        self._whatif_begin()
        state = self.whatif
        removed = state.removed | set(keys)
        inserted = tuple(insert for index, insert in enumerate(state.inserted) if index not in inserts)
        self._whatif_set(removed, inserted)

    def _whatif_unremove(self, key):
        """A removed affix back; a modifier that took its place goes with it."""
        state = self.whatif
        if state is None:
            return
        self._whatif_set(state.removed - {key}, tuple(insert for insert in state.inserted if insert.at != key))

    # ---- marks

    def _whatif_ghosts(self):
        """Each removed affix struck through in its section, with the way back."""
        state = self.whatif
        sections = self.affix_sections
        if state is None or not sections:
            return
        px, muted = self.px, self.colors.muted
        for affix in state.origin.affixes:
            if affix.key not in state.removed:
                continue
            section = sections.get(affix.side) or sections["loose"]
            ground = section.rows.cget("bg")
            holder = tk.Frame(section.rows, bg=ground)
            holder.pack(fill="x")
            holder.whatif_ghost = affix.key
            tile = tk.Frame(holder, bg=ground)
            tile.pack(fill="x", pady=px(1))
            self._row_start(tile, None, affix.tier if affix.tier else "", section.rows)
            text = " / ".join(display_lines(affix.lines, self.language))
            caption = self._label(tile, text, color=muted)
            caption.configure(font=(self.family, self.pt(section.rows.points), "overstrike"))
            caption.grid(row=0, column=2, sticky="ew")
            self._wrap(caption)
            self._whatif_tag(tile, self.text("entfernt", "removed"), muted)
            back = self._button(tile, self.text("Zurückholen", "Restore"),
                                lambda key=affix.key: self.window.after_idle(lambda: self._whatif_unremove(key)))
            back.grid(row=0, column=3, columnspan=3, sticky="e", padx=(px(6), 0))

    def _whatif_tag(self, tile, text, color):
        """A small tag under a row's text, as "in Σ enthalten"."""
        px = self.px
        tag = self._tag(tile, text, color)
        tag.grid(row=3, column=2, sticky="w", pady=(px(1), px(1)))
        return tag

    def _whatif_mark_row(self, controls, tile):
        """A "neu" tag under a modifier the item does not have: added from the affix database or inserted."""
        if self._whatif_new(controls):
            self._whatif_tag(tile, self.text("neu", "new"), BRAND_SAND)

    def _whatif_new(self, controls):
        if controls.side in COMPUTED:
            return False
        new = controls.added
        if not new and self.whatif is not None and self.whatif.inserted:
            from poe2_price_whatif import inserted_stats, row_stats

            new = bool(row_stats(controls.modifier.id) & inserted_stats(self.whatif.inserted, self.listing.category))
        return new

    def _whatif_header(self, upper):
        """The place of the chip beside the item's name."""
        self.whatif_cell = tk.Frame(upper, bg=upper.cget("bg"))
        self.whatif_cell.grid(row=0, column=3, rowspan=2, sticky="ne", padx=(self.px(10), 0))
        self._whatif_paint_header()

    def _whatif_paint_header(self):
        """"Was wäre wenn" as a sand chip with "Original" below it while the item is changed."""
        cell = getattr(self, "whatif_cell", None)
        if cell is None or not cell.winfo_exists():
            return
        for child in cell.winfo_children():
            child.destroy()
        if self.whatif is None:
            return
        from poe2_build_import_interface_controls import Pill
        from poe2_price_views import _SaleChip

        px, ground = self.px, cell.cget("bg")
        points = getattr(self, "SMALL", 9)
        chip = _SaleChip(cell, ground=ground, px=px, font=lambda size, *style: (self.family, self.pt(size), *style),
                         points=points)
        chip.pack(anchor="e")
        chip.show(self.text("Was wäre wenn", "What if"), BRAND_SAND, "modifier")
        # Later: the button stands in the header the item is drawn anew in.
        back = Pill(cell, self.text("Original", "Original"), lambda: self.window.after_idle(self._whatif_original),
                    looks=self.looks, tone="plain", size=points, padx=8, pady=2, ground=ground)
        back.pack(anchor="e", pady=(px(4), 0))
        self.whatif_back = back

    # ---- crafting suggestions (Verdict)

    def _whatif_suggestions(self):
        """The crafting suggestions for the item as it is, worked out once per item."""
        from poe2_price_recipes import craft_suggestions

        origin = self.whatif.origin if self.whatif else None
        raw, listing = (origin.raw, origin.listing) if origin else (self.raw, self.listing)
        cached = getattr(self, "recipe_cache", None)
        if cached is None or cached[0] != raw:
            try:
                found = craft_suggestions(listing, raw) if raw and listing else ()
            except (KeyError, ValueError, TypeError):
                found = ()
            cached = self.recipe_cache = (raw, found)
        return cached[1]

    def _recipe_rates(self):
        """Today's rates of the listings or the league with the bones, the omen and the Orb of Annulment in the same
        unit; None while unknown."""
        from poe2_market import market_exchange_rates
        from poe2_price_recipes import OMEN

        league = trade_league_name(self.league.get())
        craft = getattr(self, "_craft_rates", None)
        rates = dict((craft(league) if craft else None) or self.offer_rates or self._exchange_rates(league) or {})
        market = getattr(self.app, "market", None)
        if market is None or not league or not rates.get("Divine Orb") or OMEN in rates:
            return rates or None
        try:
            state = market.get("Abyss", online=True, league=league)
            abyss = market_exchange_rates(state.snapshot, league)
        except (ValueError, AttributeError):
            abyss = {}
        if abyss.get("Divine Orb") and abyss.get(OMEN):
            rates[OMEN] = abyss[OMEN] / abyss["Divine Orb"] * rates["Divine Orb"]
        return rates

    def _draw_recipes(self):
        """The Omen of Light card below the free affix: what a new desecration could bring, a button that searches
        the item with it, and once searched what it would be worth against one try's cost."""
        anchor = getattr(self, "craft_holder", None)
        if anchor is None or not anchor.winfo_exists():
            return
        holder = getattr(self, "recipe_holder", None)
        if holder is None or not holder.winfo_exists():
            holder = self.recipe_holder = tk.Frame(anchor.master, bg=anchor.cget("bg"))
            holder.pack(fill="x", after=anchor)
        state = self.whatif
        suggestions = () if getattr(self, "trial", None) is not None else self._whatif_suggestions()
        if state is not None and state.recipe is None:
            suggestions = ()
        if state is not None and state.recipe is not None:
            suggestions = (state.recipe,)
        if not suggestions:
            self._clear_proposal(holder)
            return
        self._draw_proposal(holder, *self._recipe_text(suggestions), color=DESECRATED)

    def _recipe_text(self, suggestions):
        """(title, what it is about, paragraphs, [(button, command)]) of the Omen of Light card."""
        from poe2_price_recipes import OMEN, suggestion_text
        from poe2_price_rules import price_short
        from poe2_price_verdict import _per_divine, currency_name

        language = self.language
        first = suggestions[0]
        omen = currency_name(OMEN, language)
        title = self.terms(f"Mit {omen}", f"Mit {OMEN}", f"With {OMEN}")
        caption = "" if self.whatif is not None else self.text("ein Mod gegen einen besseren", "a modifier for a better one")
        # The roll without its range: "+16% to Fire and Chaos Resistances".
        removed = " / ".join(display_lines(map(_market_roll_text, first.removed.lines), language))
        rates = self._recipe_rates()
        per_divine = _per_divine(rates)
        cost = self._recipe_cost(first, rates)
        materials = ", ".join(currency_name(name, language) for name in first.materials)
        price = price_short(cost, language, *per_divine) if cost is not None else None
        tried = f"{price} ({materials})" if price else materials
        state = self.whatif
        if state is not None and state.recipe is not None:
            line = " / ".join(first.german if language == "de" else first.lines)
            now, before = getattr(self, "assessment", None), state.origin.assessment
            back = (self.text("Zurück zum Original", "Back to the original"), self._whatif_original)
            if now is None:
                return title, caption, [self.text(f"Das Item mit „{line}“ statt „{removed}“.",
                                           f"The item with “{line}” instead of “{removed}”."),
                                 self.text(f"Ein Versuch: {tried}.", f"One try: {tried}.")], [back]
            worth = self._range_text(now)
            text = (self.text(f"Mit „{line}“ etwa {worth}", f"With “{line}” about {worth}")
                    + (self.text(f" statt {self._range_text(before)} heute.", f" instead of {self._range_text(before)}"
                                 " now.") if before is not None else "."))
            notes = [self.text(f"Ein Versuch: {tried}.", f"One try: {tried}.")]
            gain = self._recipe_gain(now, before, rates)
            if gain is not None and cost:
                if gain <= cost:
                    notes.append(self.text("Lohnt sich nicht: Der Aufpreis ist kleiner als ein Versuch.",
                                           "Does not pay: the gain is less than one try."))
                else:
                    tries = int(gain // cost)
                    notes.append(self.text(f"Lohnt sich, wenn spätestens jeder {tries}. Versuch trifft.",
                                           f"Pays if at least one try in {tries} hits."))
            notes.append(self.terms("Wie oft der Brunnen der Seelen den Mod anbietet, nennen die Spieldaten nicht.",
                                    "Wie oft der Well of Souls den Mod anbietet, nennen die Spieldaten nicht.",
                                    "The game data does not say how often the Well of Souls offers it."))
            return title, caption, [text, " ".join(notes)], [back]
        wanted = ", ".join(f"„{' / '.join(item.german if language == 'de' else item.lines)}“"
                           if language != "en" else f"“{' / '.join(item.lines)}”" for item in suggestions)
        text = self.terms(f"Entweihen statt „{removed}“: Der Brunnen der Seelen kann {wanted} anbieten.",
                          f"Desecrate statt „{removed}“: Der Well of Souls kann {wanted} anbieten.",
                          f"Desecrate instead of “{removed}”: the Well of Souls can offer {wanted}.")
        buttons = [(self.text(f"Mit {suggestion_text(item, language)} suchen",
                              f"Search with {suggestion_text(item, language)}"),
                    lambda item=item: self._search_recipe(item)) for item in suggestions]
        return title, caption, [text, self.text(f"Ein Versuch: {tried}.", f"One try: {tried}.")], buttons

    @staticmethod
    def _recipe_cost(suggestion, rates):
        """One try in Divine Orbs, None while a material's price is unknown."""
        if not rates or not rates.get("Divine Orb") or any(not rates.get(name) for name in suggestion.materials):
            return None
        return sum(rates[name] for name in suggestion.materials) / rates["Divine Orb"]

    @staticmethod
    def _recipe_gain(now, before, rates):
        """How much more the changed item sells for fast, in Divine Orbs; None without both prices."""
        if now is None or before is None or not rates or not rates.get("Divine Orb"):
            return None
        values = []
        for found in (now, before):
            rate = rates.get(found.summary.currency)
            if not rate:
                return None
            values.append(found.low * rate / rates["Divine Orb"])
        return values[0] - values[1]

    def _search_recipe(self, suggestion):
        """The item with the modifier the craft could bring in place of the desecrated one, searched at once."""
        if self.request_job is not None:
            return
        self._whatif_begin()
        state = self.whatif
        key = suggestion.removed.key
        inserted = (*(insert for insert in state.inserted if insert.at != key), suggestion.inserted)
        if self._whatif_set(state.removed | {key}, inserted, fresh=(suggestion.inserted,), recipe=suggestion):
            self._search_offers(reason="Was wäre wenn: Omen of Light")
