"""The Lexicon's overviews in the HUD (night run 23.12.2026): its start page as picture tiles like the market's, the
league mechanics as large pictures with their name alone, and the entries of one kind as rows with their own picture.

Before, the start page was empty and the league list repeated "Liga-Mechaniken" under each of its nine titles, each in
another colour.
"""

import re
import tkinter as tk

from poe2_build_art import build_icon, item_art_ref
from poe2_hud_cards import activate_card, caption_label, card, card_button, column, pager, unit
from poe2_item_sheet import ItemSheet, sentences
from poe2_language import display_label
from poe2_lexicon import (GERMAN_ITEM_TYPES, GROUPS, ITEM_KINDS, MECHANICS_LABELS, NODE_KINDS, base_items,
                          display_stats, gem_tags, is_lineage_support, public_stats, web_url)
from poe2_lexicon_explain import preview_summary
from poe2_lexicon_sheet import LexiconSheet, entry_picture, entry_sign
from poe2_lexicon_ui import (FACETS, LINEAGE_LABELS, _named_entries, _tag_chips, gem_attribute_badges,
                             lexicon_entry_visual)
from poe2_market import priced_hits
from poe2_overlay_controls import FlowRow, patch_word
from poe2_preview import removed_patch
from poe2_overlay_lookup import PAGE_SIZE, lookup_alternate_title, lookup_gem_attributes, lookup_tag
from poe2_overlay_theme_art import card_color, mix_color
from poe2_round_art import disc_icon, pill_button

SUBTITLE_LIMIT = 60  # about one line beside a row's picture
WORDS_LIMIT = 120  # two lines of a row without a picture
LEAGUE_COLUMNS = 3
# (group, facet, name of the tile, its picture, its sign without one): one tile for each kind of entry.
# What the Atlas puts on a map (tools/build_map_content_lexicon.py).
MAP_CONTENT_LABELS = ("Map-Inhalte", "Map-Inhalte", "Map content")
START_TILES = (
    ("league", "", ("Liga-Mechaniken", "Liga-Mechaniken", "League mechanics"), "topics/ritual.webp", "endgame"),
    ("terms", "mechanics", MECHANICS_LABELS, "topics/precursor-fortress.webp", "learn"),
    ("terms", "", GROUPS["terms"], "topics/book-of-specialisation.webp", "book"),
    ("skills", "", GROUPS["skills"], "topics/market/UncutGems", "gem"),
    ("supports", "", ("Unterstützungen", "Support Gems", "Support gems"), "gem:Pinpoint Critical", "gem"),
    ("supports", "lineage", ("Abstammung", "Lineage Gems", "Lineage gems"), "topics/market/LineageSupportGems", "gem"),
    ("passives", "notable", ("Bedeutende Passive", "Notables", "Notables"), "topics/planner-passive.webp", "passive"),
    ("passives", "keystone", NODE_KINDS["keystone"], "node:Avatar of Fire", "passive"),
    ("items", "unique", ("Einzigartige Gegenstände", "Uniques", "Uniques"), "item:Headhunter", "inventory"),
    ("items", "base", ("Basen", "Bases", "Base items"), "item:Rawhide Boots", "inventory"),
    ("currency", "", ("Währung", "Currency", "Currency"), "topics/market/Currency", "market_currency"),
    ("items", "waystone", ITEM_KINDS["waystone"], "topics/waystones.webp", "atlas_waystone"),
    ("items", "tablet", ITEM_KINDS["tablet"], "topics/market/PrecursorTablets", "atlas_tablets"),
    ("terms", "boss", ("Bosse", "Bosse", "Bosses"), "", "boss"),
    ("terms", "content", MAP_CONTENT_LABELS, "mapcontent/atlasiconcontentmapboss", "endgame"),
    ("mods", "", GROUPS["mods"], "topics/reforging-hammer.png", "modifier"),
)


def _tile_art(ref, language):
    """The picture of a start tile: a topic's, or that of the gem, passive or item named after "gem:" and so on."""
    kind, separator, name = ref.partition(":")
    if not separator:
        return ref
    if kind == "item":
        return item_art_ref(name) or ""
    gems, nodes = _named_entries(language)
    if kind == "gem":
        entry = gems.get(name.casefold())
    else:
        entry = next((node for node in nodes.values() if node.target["row"].get("name") == name), None)
    return (lexicon_entry_visual(entry)[1] or "") if entry is not None else ""


def open_group(window, group="all", facet=""):
    """One of the Lexicon's lists, or its start page; Back returns to where one came from."""
    browser = window.lexicon
    if window.lookup_category == "lexicon":  # from another page _set_lookup remembers it
        window._remember_lookup()
    browser.group, browser.facet, browser.base, browser.query = group, facet, None, ""
    window._set_lookup("lexicon", query="")


def group_name(group, facet, language):
    return next((display_label(labels, language) for tile_group, tile_facet, labels, _art, _icon in START_TILES
                 if (tile_group, tile_facet) == (group, facet)),
                display_label(FACETS.get(group, {}).get(facet) or GROUPS.get(group) or LINEAGE_LABELS, language))


def _web_pill(window, parent, language, group="", query=""):
    """The way to the same list on the website, quiet at the page's end."""
    params = {"thema": group} if group in GROUPS else {}
    if query:
        params["q"] = query
    sheet = LexiconSheet(window, parent, language, None)
    sheet.links(None, [(display_label(("Im Web", "Im Web", "On the web"), language),
                        web_url(language, "lexikon-filter", **params))], external=True)


def render_start(window, parent, language):
    """The Lexicon's kinds as picture tiles, laid out like the market's categories."""
    tiles = [(display_label(labels, language), icon, None,
              lambda group=group, facet=facet: open_group(window, group, facet), _tile_art(art, language))
             for group, facet, labels, art, icon in START_TILES]
    if window.lookup_category_available("campaign"):
        # The maps have their own index with pictures.
        tiles.insert(-1, ("Maps", "atlas_waystone", None,
                          lambda: window._set_lookup("campaign", subcategory="maps"),
                          "topics/area-jungle-ruins.webp"))
    window._lookup_grid(parent, tiles, shortcuts="market-categories")
    _web_pill(window, parent, language)


def render_leagues(window, parent, entries, language):
    """The league mechanics: a card each, its picture large and its name below."""
    px, theme = window.layout.px, window.theme
    fill = card_color(theme)
    grid = tk.Frame(parent, bg=parent.cget("bg"), width=1)
    grid.pack(fill="x", pady=(px(2), px(4)))
    for index in range(LEAGUE_COLUMNS):
        grid.columnconfigure(index, weight=1, uniform="league")
    for index, entry in enumerate(entries):
        shell = card(window, grid, fill=fill, pad=7)
        line, across = divmod(index, LEAGUE_COLUMNS)
        shell.grid(row=line, column=across, sticky="nsew", padx=(px(5) if across else 0, 0),
                   pady=(px(5) if line else 0, 0))
        _, ref = lexicon_entry_visual(entry)
        image = disc_icon(shell.body, unit(window, 74), art=ref, glyph="endgame", color=theme.text,
                          ground=mix_color(fill, "#000000", .3), fill_share=.84)
        picture = tk.Label(shell.body, image=image, bg=shell.fill, bd=0)
        picture.icon = image
        picture.pack(pady=(px(2), px(5)))
        words = column(shell.body)
        words.pack(fill="x", pady=(0, px(2)))
        button = card_button(window, words, entry.title, lambda entry=entry: window._pick_lookup(entry), points=10.5)
        button.configure(anchor="center", justify="center")
        button.pack(fill="x")
        activate_card(window, shell, button)


def _facet_row(window, parent, group, facets, chosen, language, pick, *, base=None, clear=None):
    """The kinds one can narrow a list to, as pills: grey, the chosen one blue."""
    px, theme = window.layout.px, window.theme
    row = FlowRow(parent, bg=parent.cget("bg"), gap=px(5))
    row.pack(fill="x", padx=px(2), pady=(px(2), px(6)))
    ground = parent.cget("bg")

    def pill(label, action, active):
        button = window.small_button(row, label, action)
        ink = theme.text
        fill = theme.active if active else mix_color(theme.control, theme.text, .06)
        button.configure(fg=ink, activeforeground=ink, font=window.ui_font(9, "bold"))
        pill_button(button, fill, hover=mix_color(fill, theme.text, .1), padx=px(10), pady=px(4))
        button.configure(bg=ground, activebackground=ground)
        button.facet_active = active

    if base:
        pill(base + " ×", clear, True)
    for facet in facets:
        # The start tile's word where there is one: "Uniques", not "Einzigartige Gegenstände".
        pill(group_name(group, facet, language), lambda facet=facet: pick(facet), facet == chosen)
    return row


def _short(text, limit=SUBTITLE_LIMIT):
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:") + " …"


def entry_note(entry, language):
    """One quiet line that tells an entry from its neighbours: the base of a unique, a passive's first line, a gem's
    kinds, what a term means. Never the name of the list itself."""
    target, row = entry.target, entry.target.get("row", {})
    group, facet = target["group"], target.get("facet")
    if group == "nodes":
        if facet in {"skill", "support"}:
            tags = (gem_tags(row, "tagsDe") if language == "de" else ()) or gem_tags(row)
            if is_lineage_support(row):
                tags = [tag for tag in tags if tag not in {"Lineage", "Abstammung"}]  # stands above the list
            return " · ".join(tags[:3])
        stats = (row.get("statsHybrid") if language == "hybrid" else row.get("statsDe") if language == "de" else ())
        lines = public_stats(stats or ()) or display_stats(public_stats(row.get("stats", ())), language)
        return _short(next(iter(lines), ""))
    if group == "items":
        if facet == "unique" and row.get("base"):
            base = base_items().get(row["base"], {})
            return (base.get("de") if language == "de" else None) or row["base"]
        tag = lookup_tag(entry, language)
        known = {tag, display_label(ITEM_KINDS["currency"], language), display_label(ITEM_KINDS[facet], language)}
        parts = [part for part in entry.details if part and part not in known]
        return " · ".join(GERMAN_ITEM_TYPES.get(part, part) if language == "de" else part for part in parts)
    if group == "terms":
        return _first_sentence(entry, language)
    return ""


def _gone(entry, language):
    """"Entfernt" for a thing 1.0 took out of the game."""
    target = entry.target
    return patch_word("removed", language) if removed_patch(target["group"], target.get("facet"), target.get("row") or {}) else ""


def _first_sentence(entry, language, limit=SUBTITLE_LIMIT):
    return _short(next(iter(sentences(preview_summary(entry, language) or "")), ""), limit)


def _affix_row(window, parent, entry, language, alternate):
    """An affix: its line, and what it rolls on and its kinds as small chips."""
    px, theme = window.layout.px, window.theme
    shell = card(window, parent, fill=card_color(theme), pad=7)
    shell.pack(fill="x", pady=(0, px(4)))
    words = column(shell.body)
    words.pack(fill="x", padx=px(3))
    title = card_button(window, words, "\n".join(filter(None, (entry.title, alternate))),
                        lambda: window._pick_lookup(entry), points=10)
    title.pack(fill="x")
    row = FlowRow(shell.body, bg=shell.fill, gap=px(4))
    row.guide_card_color = shell.fill
    row.pack(fill="x", padx=px(3), pady=(px(4), 0))
    tags = entry.target.get("tags") or ()
    dim = mix_color(theme.text, shell.fill, .35)
    chips = ItemSheet(window, parent, language, None)
    for label, ink in (*((detail, None) for detail in entry.details if detail), *_tag_chips(tags, tags, language)):
        chips._chip(row, label, ink or dim, plain=True)
    activate_card(window, shell, title)
    return shell


def _word_row(window, parent, entry, language, alternate):
    """A term without a picture: its name and what it means, instead of the same sign on every row."""
    px = window.layout.px
    shell = card(window, parent, fill=card_color(window.theme), pad=7)
    shell.pack(fill="x", pady=(0, px(4)))
    words = column(shell.body)
    words.pack(fill="x", padx=px(3))
    title = card_button(window, words, entry.title, lambda: window._pick_lookup(entry), points=10.5)
    title.pack(fill="x")
    for line in filter(None, (alternate, _first_sentence(entry, language, WORDS_LIMIT))):
        caption_label(window, words, line, fill=shell.fill, points=9).pack(fill="x")
    activate_card(window, shell, title)
    return shell


def render_list(window, parent, language):
    """The entries of the chosen kind: what one can narrow them to, a page of rows and the pager."""
    browser, px = window.lexicon, window.layout.px
    category = browser.category
    website = window.app.website_lexicon()
    matches = browser.matches(language, website)
    if category == "league" and not browser.query:
        render_leagues(window, parent, matches, language)
        _web_pill(window, parent, language, "league")
        return
    art, icon = next(((art, icon) for group, facet, _labels, art, icon in START_TILES
                      if (group, facet) == (browser.group, browser.facet)), ("", "book"))
    window.section_heading_band(parent, group_name(browser.group, browser.facet, language), icon,
                                art=_tile_art(art, language))

    def set_facet(facet):
        browser.facet = "" if browser.facet == facet else facet
        window._set_lookup()

    def clear_base():
        browser.base = None
        window._lookup_back()

    facets = FACETS.get(category) or {} if browser.facet not in ("boss", "content") else {}
    base = browser.base if category == "mods" else None
    if facets or base:
        _facet_row(window, parent, category, facets, browser.facet, language, set_facet,
                   base=(base.get("de") or base["name"] if language == "de" else base["name"]) if base else None,
                   clear=clear_base)
    if not matches:
        window.pack_message(parent, display_label(("Keine Treffer", "Keine Treffer", "No results"), language), tone="muted")
        return
    if browser.facet == "waystone":
        # By tier: by name the tenth would follow the first.
        matches = sorted(matches, key=lambda entry: [int(number) for number in re.findall(r"\d+", entry.title)])
    pages = (len(matches) - 1) // PAGE_SIZE + 1
    page = min(window.lookup_page, pages - 1)
    for entry in priced_hits(matches[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]):
        alternate = lookup_alternate_title(entry, language) if browser.query else ""
        if entry.target["group"] in {"pools", "affixes"}:
            _affix_row(window, parent, entry, language, alternate)
            continue
        _, ref = lexicon_entry_visual(entry)
        picture, size = entry_picture(entry), window._icon_pixels(36)
        image = picture(parent, size) if picture else None
        if image is None and not ref and entry.target["group"] == "terms":
            _word_row(window, parent, entry, language, alternate)
            continue
        if image is None and ref and build_icon(parent, ref, size):
            image = disc_icon(parent, size, art=ref, ground=mix_color(window.theme.control, "#000000", .3), fill_share=.84)
        row, _ = window.lookup_row(parent, entry.title, lambda entry=entry: window._pick_lookup(entry),
                                   entry_sign(entry), window.theme.text, image=image,
                                   subtitle=" · ".join(filter(None, (alternate, _gone(entry, language),
                                                                     entry_note(entry, language)))), disc=36)
        window._watch_hit_price(row, entry)
        if lookup_gem_attributes(entry):
            gem_attribute_badges(window, row, entry, tinted=False).grid(row=0, column=2, rowspan=2, sticky="e",
                                                                       padx=(px(2), px(4)))
    window._fill_hit_prices()
    if pages > 1:
        steps = pager(window, parent, page, pages, lambda page: window._set_lookup(page=page))
        start = page * PAGE_SIZE
        steps.place_label.configure(text=f"{start + 1}–{min(start + PAGE_SIZE, len(matches))} / {len(matches)}")
        steps.pack(fill="x", pady=(px(4), px(2)))
    _web_pill(window, parent, language, category, browser.query)


def render_overview(window, parent, language):
    browser = window.lexicon
    if browser.group == "all" and not browser.query and not browser.base:
        render_start(window, parent, language)
    else:
        render_list(window, parent, language)
