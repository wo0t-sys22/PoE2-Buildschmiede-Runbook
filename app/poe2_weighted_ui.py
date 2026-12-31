"""The way from the price check to a Weighted Sum on GGG's Trade site: a button in the foot like the crafter and "PoE2
Trade" beside it, and the words that explain it (Fabi, 27.12.2026: no second search button; 28.12.2026: as a button).
It opens the Item-Finder in small with the item in it (poe2_item_finder_mini)."""

from time import monotonic
from tkinter import ttk

from poe2_item_actions import trade_item
from poe2_item_finder import NORMAL
from poe2_item_finder_own import finder_knows
from poe2_ssf import ssf_mode
from poe2_weighted_sum import by_points, item_score, item_weights

NAME = "Weighted Sum"
FINDER_NAME = "Item-Finder", "Item-Finder", "Item Finder"
WORDS = {
    "title": ("Weighted Sum: starke Items, die wenig kosten",
              "Weighted Sum: starke Items, die wenig kosten",
              "Weighted Sum: strong items at a low price"),
    "body": (
        "Sucht Items, deren Mods zusammen so stark sind wie die auf deinem, auch wenn die Werte anders verteilt "
        "sind.\n\n"
        "Deine angehakten Mods stehen schon drin. Auf der Trade-Seite musst du angemeldet sein.\n"
        "Was dein Item wert ist, zeigt „Angebote suchen“.",
        "Sucht Items, deren Mods zusammen so stark sind wie die auf deinem, auch wenn die Werte anders verteilt "
        "sind.\n\n"
        "Deine angehakten Mods stehen schon drin. Auf der Trade-Seite musst du angemeldet sein.\n"
        "Was dein Item wert ist, zeigt „Angebote suchen“.",
        "Looks for items whose modifiers are as strong together as those on yours, even if the values differ.\n\n"
        "The modifiers you have checked are in it already. You have to be signed in on the Trade site.\n"
        "“Search listings” shows what your own item is worth."),
    "base": ("Im Item-Finder öffnen", "Im Item-Finder öffnen", "Open in the Item Finder"),
    "base_body": ("Sucht weiße Basen mit Gegenstandsstufe, Runenplätzen und Qualität wie deine. Jede Zahl kannst du dort "
                  "ändern.",
                  "Sucht weiße Bases mit Itemlevel, Runenplätzen und Qualität wie deine. Jede Zahl kannst du dort ändern.",
                  "Looks for white bases with an item level, rune sockets and quality like yours. You can change every "
                  "number there."),
    "none": ("Hake dafür mindestens einen Mod mit einer Zahl an.",
             "Hake dafür mindestens einen Mod mit einer Zahl an.",
             "Check at least one modifier with a number for this."),
    "here_only": ("DPS und Verteidigung kann die Trade-Seite nicht zusammenzählen. Hake dazu einen Mod an.",
                  "DPS und Verteidigung kann die Trade-Seite nicht zusammenzählen. Hake dazu einen Mod an.",
                  "The Trade site cannot add up DPS and defences. Check a modifier as well."),
    "points": ("Punkte", "Punkte", "Points"),
    "points_tip": ("Die besten Mods zuerst, unter den geladenen Angeboten",
                   "Die besten Mods zuerst, unter den geladenen Angeboten", "The best modifiers first, among the loaded listings"),
}


# A second press this soon belongs to a double click, not to a wish to go back or to open the form again.
DOUBLE_CLICK = .4


def weighted_tip(dialog):
    return dialog.terms(*WORDS["title"]), dialog.terms(*WORDS["body"])


def checked_rows(dialog):
    """(ids of the checked rows, those with a closed padlock, the modifiers the player added)."""
    rows = [controls for controls in dialog.filter_rows if controls.checked.get()]
    return ({controls.modifier.id for controls in rows},
            {controls.modifier.id for controls in rows if controls.saved_bounds is not None},
            tuple(controls.modifier for controls in rows if controls.added))


def weighted_fits(dialog):
    """Whether the item has modifiers whose rolls differ and are good for the player, and the Item-Finder knows them: rare
    and magic gear, no unique, gem, currency, waystone or tablet."""
    item = dialog.listing
    return (item is not None and bool(item.category) and bool(item.base) and not item.unique
            and item.category != "map.waystone"
            and item.rarity in ("rare", "magic") and not ssf_mode(getattr(dialog.app, "prefs", None))
            and finder_knows(item.category, item.base))


def counts(dialog):
    """Whether something checked gives points at all."""
    selected, _locked, extra = checked_rows(dialog)
    return weighted_fits(dialog) and bool(item_weights(dialog.listing, selected, extra))


def base_fits(dialog):
    """Whether the item is a white base the Item-Finder can look for (Fabi, 28.12.2026: "gezielt nach Bases snipen")."""
    item = dialog.listing
    return (item is not None and bool(item.category) and bool(item.base) and not item.unique and item.rarity == NORMAL
            and item.category != "jewel" and not ssf_mode(getattr(dialog.app, "prefs", None))
            and finder_knows(item.category, item.base))


def base_tip(dialog):
    return dialog.terms(*WORDS["base"]), dialog.terms(*WORDS["base_body"])


def open_base(dialog):
    """The white base in the Item-Finder. There is nothing to add up, so its window opens at once."""
    if (kept := dialog.item_search()) is None:
        return
    dialog.app.open_item_finder(kept.search, kept.own.lost)
    dialog.close(to_game=False)


def weighted_link(dialog, footer, beside=None):
    """The button in the footer, right beside the Trade button: before `beside` (the crafter's button) where there is
    one. For a white base it leads to the Item-Finder. None for an item it does not fit."""
    if weighted_fits(dialog):
        name, act, tip = NAME, open_weighted, weighted_tip
    elif base_fits(dialog):
        name, act, tip = dialog.terms(*FINDER_NAME), open_base, base_tip
    else:
        return None
    px = dialog.px
    link = ttk.Button(footer, text=name, style="Outline.Trade.TButton", cursor="hand2", padding=(px(14), px(5)),
                      command=lambda: act(dialog))
    link.bind("<Enter>", lambda _event: dialog._tip_later(link, tip(dialog)), add="+")
    link.bind("<Leave>", lambda _event: dialog._hide_tip(), add="+")
    place = {"before": beside} if beside is not None else {}
    link.pack(side="right", padx=(0, px(8)), **place)
    return link


def open_weighted(dialog):
    """The small Item-Finder in place of the list, and with a second click the list again. Nothing is searched yet."""
    dialog._hide_tip()
    now = monotonic()
    if now - dialog.form_since < DOUBLE_CLICK:
        return
    if dialog.weighted_form is not None:
        dialog.close_weighted_form()
        dialog.form_since = now
        return
    kept = dialog.item_search()
    if kept is None or not kept.own.search.scored:
        dialog._status(dialog.terms(*WORDS["here_only" if kept and kept.own.search.totals else "none"]))
    else:
        dialog.show_weighted_form()
        dialog.form_since = monotonic()  # once it is there: building it takes a moment


def listings_by_points(dialog, worth=lambda offer: None):
    """The loaded listings for the order "Punkte": [(points, (offer, gear, card)), …], best first."""
    selected, _locked, extra = checked_rows(dialog)
    return by_points(dialog.offers, item_weights(dialog.listing, selected, extra, dialog.mod_list == "pseudo"), worth)


def points_differ(dialog):
    """Whether the loaded listings have different points, as their lines write them."""
    selected, _locked, extra = checked_rows(dialog)
    if not weighted_fits(dialog) or not (
            weights := item_weights(dialog.listing, selected, extra, dialog.mod_list == "pseudo")):
        return False
    points = (round(item_score(trade_item(gear), weights)) for _offer, gear, _card in dialog.offers)
    first = next(points, None)
    return any(each != first for each in points)


def show_by_points(dialog, status, worth=lambda offer: None):
    """Draws the loaded listings anew in the order of their points; no search. {listing's id: points}."""
    rows = listings_by_points(dialog, worth)
    dialog._close_preview()
    for child in dialog.results.winfo_children():
        child.destroy()
    for _points, (offer, gear, card) in rows:
        dialog._draw_offer(offer, gear, card, status)
    return {offer.id: points for points, (offer, _gear, _card) in rows}
