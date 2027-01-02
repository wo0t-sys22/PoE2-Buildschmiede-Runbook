"""Native browser for the public Lexicon inside the HUD search."""

from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from functools import lru_cache
import tkinter as tk
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit
import webbrowser

from poe2_affix_catalog import INTERNAL_TAGS, tag_label
from poe2_affinities import TIER_NAMES, short_name, unique_affinities
from poe2_build_art import build_icon
from poe2_hud_icons import hud_icon
from poe2_item_sheet import PRICE_LABEL, ItemSheet
from poe2_lexicon_review import entry_needs_review
from poe2_term_cards import gem_card
from poe2_term_tooltip import tooltip_art_ref
from poe2_language import display_label, pair_text
from poe2_lexicon_explain import (AUGMENT_SLOTS, AUGMENT_SLOTS_DE, augments, compact_league_copy, compact_practice,
                                  currencies, entry_copy, guaranteed_modifiers, league_sections, preview_summary)
from poe2_lexicon import (AFFIX_SIDES, GERMAN_ITEM_TYPES, GROUPS, ITEM_KINDS, MECHANICS_LABELS, NODE_KINDS, TOPICS,
                          affix_weight, base_items, bundled_lexicon, catalogue, catalogue_version, display_stats,
                          entry_review, gem_tags, is_overview_page, is_unique_effect, league_guides, legacy_runes_by_unique,
                          lexicon_choices, lexicon_legacy, lexicon_farming, lexicon_guides, lineage_sources,
                          poe2db_item_page, public_name, public_stats, web_url)
from poe2_market import market_category_for
from poe2_ascendancies import ascendancy_relations, ascendancy_terms
from poe2_preview import (RELATION_LABELS, change_parts, change_text, changes_heading, name_key, preview_changes,
                          preview_note, preview_relations, preview_terms, removed_patch)
from poe2_overlay_controls import FlowRow, detail_action, detail_variant
from poe2_overlay_lookup import (AFFIX_TIPS, GEM_ATTRIBUTE_BADGES, catalogue_entries, editorial_entries, find_entries,
                                 lexicon_search_entries, lexicon_terms_and_items, lineage_support_entries, listed_nodes,
                                 lookup_favorite_path, lookup_gem_attributes, lookup_kind, lookup_tag,
                                 make, modifier_entries, published_terms, search_entries, website_terms)
from poe2_overlay_theme_art import mix_color
from poe2_round_art import fit_pill, fold_chevron, pill_image
from poe2_r18_features import PALETTE
from poe2_spectre import unbound_name
from poe2_website_content import localized_text


LINEAGE_LABELS = ("Abstammungs-Unterstützungen", "Lineage Supports", "Lineage Support Gems")
FACETS = {
    "terms": {"mechanics": MECHANICS_LABELS, **TOPICS},
    "supports": {"lineage": LINEAGE_LABELS},
    "passives": {key: label for key, label in NODE_KINDS.items() if key not in {"skill", "support"}},
    "items": {key: label for key, label in ITEM_KINDS.items() if key != "currency"},
    "mods": AFFIX_SIDES,
}
GROUP_ALIASES = {"mechanics": "terms", "nodes": "skills", "pools": "mods"}
NODE_GROUPS = {"skills": {"skill"}, "supports": {"support"}, "passives": FACETS["passives"].keys()}
LEAGUE_VISUALS = {
    "abyss": ("#b8d77d", "currency.preserved-rib"),
    "delirium": ("#b9aff6", "currency.potent-liquid-contempt"),
    "ritual": ("#f09baa", "currency.an-audience-with-the-king"),
    "essence": ("#83caee", "currency.essence-of-the-body"),
    "azmeri-spirit": ("#7fd6b2", "currency.wolf-idol"),
    "breach": ("#e1a0e4", "topics/breach.webp"),
    "expedition": ("#edc482", "currency.expedition-logbook"),
    "aldur": ("#8bd4dd", "currency.the-runefathers-alloy"),
    "atziri": ("#f6a08a", "currency.vaal-armourers-infuser"),
}
ABYSS_RELATED = (
    "website.desecrated-modifier", "currency.omen-of-light", "currency.omen-of-abyssal-echoes",
    "currency.preserved-rib", "currency.omen-of-the-blackblooded", "currency.preserved-collarbone",
)
TITLE_ROLE_COLORS = {
    "currency": "#edc482", "unique": "#efb287",
    "gem": "#8ad9be", "support": "#abd889",
    **{role: PALETTE[role] for role in ("rare", "magic", "quest", "life_flask", "mana_flask")},
}
LEXICON_PROSE_REFS = dict.fromkeys(("Ritual-Atlas", "Ritual Atlas", "Ritualaltar", "Ritualaltäre",
                                  "Ritualaltären", "Ritual Altar", "Ritual Altars"), "website.ritual")
# Short RC27 encounter steps. Detailed explanations and rewards are in the shared guide data.
LEAGUE_STEPS = {
    "abyss": (
        ("Gegner an Spalten besiegen", "Gegner an Fissures besiegen", "Kill monsters at the fissures"),
        ("Welle an der Grube besiegen", "Welle am Abyss Pit besiegen", "Clear the wave at the pit"),
        ("Zugang zu den Tiefen prüfen", "Zugang zu den Depths prüfen", "Check for a path to the Depths"),
    ),
    "delirium": (
        ("Durch den Spiegel laufen", "Durch den Mirror laufen", "Step through the mirror"),
        ("Dem Nebel folgen", "Dem Fog folgen", "Follow the fog"),
        ("Zum Kartenboss vorrücken", "Zum Map Boss vorrücken", "Push towards the map boss"),
    ),
    "ritual": (
        ("Gegner im Kreis besiegen", "Ritual Circle freiräumen", "Clear the ritual circle"),
        ("Altar starten und Tribut holen", "Altar starten und Tribute holen", "Start the altar and earn Tribute"),
        ("Gabe kaufen oder vormerken", "Favours kaufen oder deferren", "Buy or defer a favour"),
    ),
    "essence": (
        ("Essenzen am Kristall prüfen", "Essences am Kristall prüfen", "Read the essences on the crystal"),
        ("Monster befreien", "Rare befreien", "Release the trapped monster"),
        ("Besiegen und Essenzen holen", "Rare besiegen und looten", "Defeat it and collect essences"),
    ),
    "azmeri-spirit": (
        ("Dem Irrlicht nähern", "Dem Wisp nähern", "Approach the wisp"),
        ("Durch Gegnergruppen folgen", "Durch lebende Packs folgen", "Follow it through living packs"),
        ("Besessenen Wirt besiegen", "Besessenen Host besiegen", "Defeat the possessed host"),
    ),
    "breach": (
        ("Den Riss öffnen", "Den Breach öffnen", "Open the Breach"),
        ("Gegner besiegen, Leiste füllen", "Mit Kills die Leiste füllen", "Kill Hiveborn to fill the bar"),
        ("Bei voller Leiste zurückkehren", "Bei 100 % zum Start zurück", "Return to the start at 100%"),
    ),
    "expedition": (
        ("Markierungen prüfen", "Marker prüfen", "Read the markers"),
        ("Sprengkette über die Ziele legen", "Explosives über die Ziele legen", "Chain explosives over targets"),
        ("Sprengen und Gegner besiegen", "Sprengen und Gegner besiegen", "Detonate and clear the enemies"),
    ),
    "aldur": (
        ("Runenrezept am Relikt wählen", "Runic Recipe am Remnant wählen", "Choose a runic recipe"),
        ("Gegner-Effekte prüfen", "Monster Mods prüfen", "Review monster modifiers"),
        ("Wellen besiegen, Beute holen", "Waves besiegen, Reward holen", "Beat the waves and claim loot"),
    ),
    "atziri": (
        ("Vaal-Leuchtfeuer aufladen", "Vaal Beacons aufladen", "Charge Vaal Beacons"),
        ("Räume und Wege verbinden", "Rooms und Paths verbinden", "Connect rooms and paths"),
        ("Tempel öffnen, Ziel erreichen", "Temple öffnen, Ziel erreichen", "Enter and reach the target room"),
    ),
}
ITEM_STATS = {
    "Armour": ("Rüstung", "Armour"), "Evasion": ("Ausweichen", "Evasion"),
    "EnergyShield": ("Energieschild", "Energy Shield"), "Ward": ("Runenschutz", "Runic Ward"),
    "BlockChance": ("Blockchance", "Block chance"), "AttackRateBase": ("Angriffe/s", "Attacks/s"),
    "CritChanceBase": ("Kritchance", "Critical chance"), "ReloadTimeBase": ("Nachladezeit (s)", "Reload time (s)"),
    "duration": ("Dauer (s)", "Duration (s)"), "chargesUsed": ("Ladungen pro Nutzung", "Charges used"),
    "chargesMax": ("Max. Ladungen", "Max. charges"), "life": ("Leben", "Life"), "mana": ("Mana", "Mana"),
}
DAMAGE_TYPES = {
    "Physical": ("Physisch", "Physical"), "Fire": ("Feuer", "Fire"), "Cold": ("Kälte", "Cold"),
    "Lightning": ("Blitz", "Lightning"), "Chaos": ("Chaos", "Chaos"),
}
VARIANTS_PER_PAGE = 8
def _is_game_mechanic(record):
    return record.get("mechanic") and record["id"] not in league_guides()


@dataclass
class LexiconBrowser:
    query: str = ""
    group: str = "all"
    facet: str = ""
    variant_page: int = 0
    base: dict | None = None
    detail_overrides: dict = field(default_factory=dict)
    folds: dict = field(default_factory=dict)  # (entry's title, heading): whether that fold of its article is open

    @property
    def category(self):
        if self.group == "all" and not self.query:
            return "terms"
        return GROUP_ALIASES.get(self.group, self.group)

    def matches(self, language, website):
        if website is None:
            website = bundled_lexicon()
        group = self.category
        mechanics = self.group == "mechanics" or (group == "terms" and self.facet == "mechanics")
        # The default search may look across tabs. A selected tab or base
        # can still narrow that same query.
        if group == "all" and self.query:
            entries = lexicon_search_entries(language, website)
        elif group in {"items", "currency"}:
            _, items = lexicon_terms_and_items(language, website)
            currency = group == "currency" or self.facet == "currency"
            entries = (entry for entry in items if (entry.target["facet"] == "currency") == currency)
        elif group in NODE_GROUPS:
            entries = listed_nodes(language)
            if self.group != "nodes":
                entries = (entry for entry in entries if entry.target["facet"] in NODE_GROUPS[group])
        elif group == "mods":
            entries = modifier_entries(language, self.base)
        else:
            entries = website_terms(language, website)
            if mechanics:
                entries = (entry for entry in entries if _is_game_mechanic(entry.target["row"]))
            elif group == "league":
                entries = (entry for entry in entries if entry.target["row"]["id"] in league_guides())
        if self.facet and not mechanics:
            def facet(entry):
                if group == "terms" and self.facet in ("boss", "map", "content"):
                    kind = entry.target["row"].get("kind")
                    return "map" if entry.target["row"].get("section") == "maps" and kind != "boss" else kind
                if group == "terms":
                    return entry.target["row"].get("topic")
                if group == "supports":
                    return "lineage" if lookup_kind(entry) == "lineage" else ""
                return entry.target.get("side" if group == "mods" else "facet")
            entries = (entry for entry in entries if facet(entry) == self.facet)
        if self.query:
            return search_entries(entries, self.query, browse_scopes=True, limit=None, complete=True)
        return find_entries(entries, "", "lexicon")


def gem_attribute_badges(window, parent, entry, *, tinted=True):
    """The attributes of a gem as round badges in their colours; not tinted, their plates are grey (card colours off)."""
    attributes = lookup_gem_attributes(entry)
    if not attributes:
        return None
    px, font = window.layout.px, window.ui_font(8, "bold")
    badges = tk.Frame(parent, bg=parent.cget("background"))
    for attribute in attributes:
        title, raw_color = GEM_ATTRIBUTE_BADGES[attribute]
        color = window.section_color(raw_color)
        badge = tk.Label(badges, text=title, fg=color, bg=badges.cget("bg"), padx=0, pady=0, font=font, bd=0,
                         compound="center")
        badge.fill = mix_color(window.theme.control, *((color, .16) if tinted else (window.theme.text, .1)))

        def paint(width, height, badge=badge):
            badge.pill = pill_image(badge, width, height, badge.fill)
            badge.configure(image=badge.pill)

        fit_pill(badge, font, px(6), px(1), paint).pack(side="left", padx=(0, px(2)))
    return badges


def _map_web_links(window, sheet, pages, in_map):
    """The web links of an Atlas map's page: in the map beside the map index in the HUD's foot, else on the page."""
    foot = getattr(window, "route_links", None) if in_map else None
    if not pages:
        return None
    if not isinstance(foot, tk.Misc) or not foot.winfo_exists() or getattr(window, "map_index_mode", False) is not True:
        # Under each other in the narrow HUD, beside each other in the large window.
        return sheet.links(None, pages, external=True, stacked=not getattr(window, "large_lexicon", False))
    px = window.layout.px
    row = tk.Frame(foot, bg=foot.cget("bg"))
    row.pack(side="left", anchor="n", pady=(px(4), 0))
    row.map_web_links = True
    links = sheet.links(None, pages, external=True, stacked=True, parent=row)
    if callable(place := getattr(window, "_place_route_links", None)):
        window.window.after_idle(lambda: foot.winfo_exists() and foot.winfo_manager() and place())
    return links


def render_lexicon(window, parent, *, entry=None, pick=None, map_report=False):
    """The lexicon page, or one article: `entry` shows that article outside the search (the map on the campaign
    page), `pick` then opens the entries it links to. map_report adds the report card to an Atlas map's tips (the
    campaign page while the character is in that map)."""
    language = window.app.language
    en = language == "en"
    theme = window.theme
    px = window.layout.px
    article_entry = entry or window.lookup_entry
    context_colors = _article_subject_colors(article_entry, language) if article_entry else {}

    def text(de, english):
        return pair_text(de, english, language)

    def prose(container, value, **style):
        if value:
            # Headings stay plain gold: glossary colors and underlines belong to the prose below them.
            if style.pop("heading", style.get("tone") == "gold"):
                style["plain"] = True
            elif article_entry:
                style["term_colors"] = {**context_colors, **style.get("term_colors", {})}
                style.setdefault("term_refs", LEXICON_PROSE_REFS)
                style["glossary_colors"] = True
            return window.pack_message(container, value, **style)

    # A profile card can take over the article's output for a while (ItemSheet.section).
    targets = [parent]

    @contextmanager
    def into(container):
        targets.append(container)
        try:
            yield container
        finally:
            targets.pop()

    def message(value, **style):
        return prose(targets[-1], value, **style)

    def article_title(value, summary, *, ref, **style):
        canvas = message(value, **style)

        def title_at_point(x, y):
            bounds = canvas.bbox("ink")
            if bounds and bounds[0] <= x < bounds[2] and bounds[1] <= y < bounds[3]:
                return value, (value, summary, None, ref)
            return None

        canvas.detail_at_point = title_at_point
        window.app.term_tips.register(canvas)

    def article_detail_action(label, callback, *, compact, heading=None):
        holder = parent
        if heading:
            # The switch sits at the end of its heading, so the explanation follows without a button row.
            holder = tk.Frame(parent, bg=parent.cget("background"))
            if hasattr(parent, "guide_card_color"):
                holder.guide_card_color = parent.guide_card_color
            holder.pack(fill="x")
        widget = window.small_button(holder, label, callback)
        accent = theme.accent
        icon = hud_icon(widget, "detailed" if compact else "compact", window._icon_pixels(15), accent)
        widget.configure(image=icon, compound="left", fg=accent, activeforeground=accent,
                         bg=mix_color(theme.control, accent, .18), activebackground=mix_color(theme.control, accent, .30),
                         padx=px(8), pady=px(2 if heading else 3), highlightthickness=px(1),
                         highlightbackground=mix_color(theme.edge, accent, .48), highlightcolor=accent,
                         wraplength=px(180), justify="left")
        widget.icon = icon
        if heading:
            widget.pack(side="right", padx=(px(6), px(4)))
            window.pack_message(holder, heading, tone="gold", plain=True).pack_configure(
                side="left", fill="x", expand=True)
        else:
            widget.pack(anchor="w", padx=px(4), pady=(px(1), px(6)))

    def article_badge(value, entry, accent, patch=None, status=None):
        color = window.lookup_badge_color(entry, accent)
        surface = getattr(parent, "guide_card_color", None) or parent.cget("bg")
        holder = tk.Frame(parent, bg=surface)
        holder.guide_card_color = surface
        holder.pack(anchor="w", padx=px(4), pady=(0, px(4)))
        label = tk.Label(holder, text=value, padx=px(5), pady=px(2), font=window.ui_font(8, "bold"), bd=0)
        window.style_lookup_badge(label, color)
        label.pack(side="left")
        if patch:
            window.patch_badge(holder, patch, pady=(0, 0), status=status).pack_configure(side="left", padx=(px(6), 0))

    def picture(ref):
        if image := build_icon(parent, ref, px(64)):
            label = tk.Label(parent, image=image, bg=parent.cget("background"), bd=0)
            label.icon = image
            label.pack(anchor="w", padx=px(4), pady=(0, px(4)))

    def button_art(widget, ref, size=26):
        image = build_icon(widget, ref, window._icon_pixels(size))
        if image:
            widget.configure(image=image, compound="left")
            widget.icon = image
            return image.width()
        return 0

    def row(distribute=False):
        container = targets[-1]
        controls = FlowRow(container, bg=container.cget("background"), gap=px(4), distribute=distribute)
        if hasattr(container, "guide_card_color"):
            controls.guide_card_color = container.guide_card_color
        # Rows start where the prose text starts, in a card as on the page.
        controls.pack(fill="x", padx=px(4), pady=(0, px(4)))
        return controls

    def button(container, title, action, *, active=None):
        """active: whether it is the chosen one of several; None for a button that does something."""
        widget = window.small_button(container, title, action)
        if active is False:
            widget.configure(**window.quiet_colors())
        if active:
            widget.configure(bg=theme.selection_color, fg=theme.selection_text)
        return widget

    def link(container, label, url, *, wrap=None):
        if url and urlsplit(url).scheme == "https":
            widget = button(container, label + " ↗", lambda: webbrowser.open(url))
            widget.configure(fg=theme.accent)
            if wrap:
                widget.configure(wraplength=px(wrap), justify="left")

    def pages(page, size, count, go):
        if count > size:
            from poe2_hud_cards import pager  # the round arrows of the lists
            pager(window, targets[-1], page, (count - 1) // size + 1, go).pack(fill="x", padx=px(4), pady=px(4))

    def profile():
        from poe2_lexicon_sheet import LexiconSheet  # its cards reach the overlay's base, which imports this module
        if _is_atlas_map(article_entry):
            return ItemSheet(window, parent, language, prose, into)  # Fabi's map card (18.12.2026)
        return LexiconSheet(window, parent, language, prose, into, group=article_entry.target["group"])

    if article_entry and article_entry.target["group"] == "terms" and article_entry.target["row"].get("place"):
        from poe2_place_page import render_place  # its cards reach the overlay's base, which imports this module
        render_place(window, parent, article_entry, language, prose, into, pick=pick)
        return

    if article_entry:
        _render_article(window, language, message, row, button, link, pages, picture=picture,
                        title=article_title, badge=article_badge, button_art=button_art,
                        detail_control=article_detail_action, profile=profile, entry=article_entry,
                        pick=pick, map_report=map_report)
        window._fill_hit_prices()
        return

    from poe2_lexicon_lists import render_overview  # its rows reach the overlay's base, which imports this module
    render_overview(window, parent, language)


def _localized_url(url, language):
    parts = urlsplit(url)
    if parts.hostname == "poe2db.tw":
        # German pages in German, the English client's pages in English and hybrid mode.
        prefix, separator, page = parts.path.lstrip("/").partition("/")
        if not separator or prefix not in {"de", "us", "en"}:
            return url
        return urlunsplit(parts._replace(path=f"/{'de' if language == 'de' else 'us'}/{page}"))
    if parts.hostname != "buildschmiede.de":
        return url
    params = [(key, language if key == "sprache" else value)
              for key, value in parse_qsl(parts.query, keep_blank_values=True)]
    if not any(key == "sprache" for key, _ in params):
        params.append(("sprache", language))
    return urlunsplit(parts._replace(query=urlencode(params)))


def reference_link(label, url, language):
    """A page of PoE2DB in the words of the language: the website names it in German, and beside English text stood
    "PoE2DB · Doryanis Wissenschaft"."""
    if language == "de" or "://poe2db.tw/de/" not in url or not str(label).startswith("PoE2DB · "):
        return label, url
    url = url.replace("://poe2db.tw/de/", "://poe2db.tw/us/")
    return "PoE2DB · " + unquote(urlsplit(url).path).rpartition("/")[2].replace("_", " "), url


def _page_key(name):
    """Compares a reference page name with an entry name: "Kaoms_Roots" matches "Kaom's Roots"."""
    return "".join(character for character in name.casefold() if character.isalnum())


def _link_identity(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        return None
    host = parts.hostname.removeprefix("www.")
    path = unquote(parts.path).strip("/")
    if host == "poe2db.tw":
        language, separator, article = path.partition("/")
        if separator and language in {"de", "en", "us"}:
            path = article
    query = tuple(sorted(parse_qsl(parts.query, keep_blank_values=True)))
    return host, path, query, unquote(parts.fragment)


def _league_related(guide, language, website, *, featured=False, compact=False):
    ids = [target["id"] for target in guide["tooltip_targets"]]
    if featured:
        abyss = guide["slug"] == "abyss"
        if abyss:
            ids = [ident for ident in ABYSS_RELATED if ident in ids]
        limit = (4 if abyss else 3) if compact else 6
        ids = ids[:limit]
    terms = {ident: website[ident] for ident in ids if ident in website}
    found = {entry.target["row"]["id"]: entry for entry in published_terms(language, terms)}
    for entry in catalogue_entries(language, "items"):
        ident = entry.target["row"].get("currencyId")
        if ident in ids:
            found[ident] = entry
    return [found[ident] for ident in ids if ident in found]


def _map_related(record, language, website):
    """Bosses of an Atlas map, or the maps of a boss, in the order of the entry (tools/build_map_lexicon.py)."""
    ids = record.get("related") or ()
    if record.get("section") != "maps" or not ids:
        return None, []
    found = _lineage_location_entries(ids, language, website)
    items = [found[ident] for ident in ids if ident in found]
    if record.get("kind") == "boss":
        heading = (("Map", "Map", "Map") if len(items) == 1 else ("Maps", "Maps", "Maps"))
    else:
        heading = (("Boss", "Boss", "Boss") if len(items) == 1 else ("Bosse", "Bosse", "Bosses"))
    return display_label(heading, language), items


MAP_FACTS_HEADING = ("Werte", "Werte", "Stats")
# The caption of the link from a map not in the game yet to the map the game shows instead (build_map_lexicon.py).
PLAYS_AS = ("Führt vorerst zu", "Führt vorerst zu", "Leads to for now")
# Entries of the map lexicon that carry map tips (tools/build_map_tips.py).
MAP_TIP_KINDS = ("map", "unique", "citadel")
# Paragraphs of tools/build_map_lexicon.py that the card shows elsewhere or that are no practice: the regions, an
# island's rumour and the places of a boss (facts), the German names of second layouts (the search knows them) and the flavour quote.
MAP_ECHOES = ("Auf dem Atlas in diesen Gebieten:", "Appears on the Atlas in these regions:",
              "Das Gerücht zu dieser Insel", "The island's rumour", "Eine zweite Fassung dieser Map", "The German client calls a second layout", "Kommt vor in", "Found in ")
QUOTE_MARKS = "„“”\"«»"


def _is_atlas_map(entry):
    """Whether the entry is an Atlas map, whose page is the map card (poe2_map_tips_ui)."""
    record = entry.target.get("row") or {}
    return entry.target["group"] == "terms" and record.get("section") == "maps" and record.get("kind") in MAP_TIP_KINDS


def _map_practice(record, paragraphs):
    """The practice paragraphs of an Atlas map or boss without the ones MAP_ECHOES names."""
    if record.get("section") != "maps":
        return paragraphs
    return tuple(paragraph for paragraph in paragraphs
                 if not (paragraph.startswith(MAP_ECHOES) or paragraph[:1] in QUOTE_MARKS))


def _without_tiles(paragraphs, targets):
    """The paragraphs without those that only list what the tiles of targets show ("Uniques: Ab Aeterno, …")."""
    names = {name.casefold() for _, items in targets for item in items
             for name in (item.title, item.target["row"].get("name"), item.target["row"].get("de")) if name}

    def repeats(paragraph):
        _, separator, listed = paragraph.partition(": ")
        return bool(separator) and all(name.strip().casefold() in names for name in listed.rstrip(".").split(","))

    return tuple(paragraph for paragraph in paragraphs if not repeats(paragraph))


def _map_header(window, sheet, record, language, pick, area_level=None):
    """The values of an Atlas map or boss and its bosses (or maps) as facts of the header card. False when the entry
    has none. An Atlas map's area level is the range of the Waystone tiers, or area_level of the run in it."""
    facts = _map_facts(record, language)
    heading, items = _map_related(record, language, window.app.website_lexicon())
    if not facts and not items:
        return False
    level_caption = next((localized_text(fact["label"], language) for fact in record.get("facts") or ()
                          if (fact.get("label") or {}).get("en") == "Area level"), None)
    region_caption = next((localized_text(fact["label"], language) for fact in record.get("facts") or ()
                           if (fact.get("label") or {}).get("en") == "Atlas regions"), None)
    atlas_map = record.get("kind") in MAP_TIP_KINDS
    english = {localized_text(fact.get("label"), language): (fact.get("label") or {}).get("en")
               for fact in record.get("facts") or ()}
    for caption, value in facts:
        if atlas_map and caption == level_caption:
            # Fabi (18.12.2026, Stand 2): no area level and no Waystone tier on the map card.
            continue
        if atlas_map and caption == region_caption:
            # Each region a chip under the name that says what it is and leads to its Atlas nodes.
            from poe2_map_tips_ui import region_chips
            if region_chips(window, sheet, record, None, language):
                continue
        if english.get(caption) == "Resistances":
            # Each element a chip in its colour (Fabi, 18.12.2026).
            from poe2_map_tips_ui import resist_chips
            if sheet.fact_chips(caption, [(text, color, None) for text, color in resist_chips(value)]):
                continue
        sheet.fact("meaning", value, label=caption)
    if (shown := record.get("playsAs")) and (target := _lineage_location_entries(
            [shown], language, window.app.website_lexicon()).get(shown)) is not None:
        # A map not in the game yet leads to the map the game shows instead (patch 1.0.0c): one click to its card.
        sheet.fact("meaning", target.title, action=lambda: pick(target), label=display_label(PLAYS_AS, language))
    if atlas_map:
        # The bosses follow as their own bars (render_map_tips).
        return True
    if getattr(sheet, "calm", False):
        sheet.tiles(heading, [_related_tile(item, language, pick) for item in items], place="body")
        return True
    for index, item in enumerate(items):
        link = sheet.fact("meaning", item.title, action=lambda item=item: pick(item), label="" if index else heading)
        if link is not None:
            preview = (item.title, preview_summary(item, language), None, None)
            link.detail_at_point = lambda x, y, preview=preview: (preview[0], preview)
            window.app.term_tips.register(link)
    return True


def _map_facts(record, language):
    """Stat block of an Atlas map or boss (tools/build_map_lexicon.py): [(label, value)]."""
    if record.get("section") != "maps":
        return []
    facts = [(localized_text(fact.get("label"), language), localized_text(fact.get("value"), language))
             for fact in record.get("facts") or ()]
    return [(label, value) for label, value in facts if label and value]


MAP_TARGET_HEADINGS = {"access": ("Zugang", "Zugang", "Access"), "drops": ("Besondere Drops", "Besondere Drops", "Special drops")}


def _map_targets(record, language):
    """Ways in and special drops of a boss (tools/build_map_lexicon.py) as catalogue entries: (heading, entries)."""
    if record.get("section") != "maps" or not (record.get("access") or record.get("drops")):
        return []
    entries = {}
    for entry in catalogue_entries(language, "items"):
        if entry.target["facet"] in {"unique", "currency"}:
            row = entry.target["row"]
            entries.setdefault(("currency", row["currencyId"]) if row.get("currencyId") else ("unique", row["name"]), entry)
    for entry in catalogue_entries(language, "nodes"):
        if entry.target["facet"] == "support":
            entries[("support", entry.target["ident"])] = entry
    groups = []
    for field, heading in MAP_TARGET_HEADINGS.items():
        found = [entries[key] for target in record.get(field, ()) if (key := (target["kind"], target["ref"])) in entries]
        if found:
            groups.append((display_label(heading, language), found))
    return groups


def _lineage_location_entries(ids, language, website):
    locations = {ident: website[ident] for ident in ids if ident in website}
    return {entry.target["row"]["id"]: entry for entry in published_terms(language, locations)}


def _lineage_related(target, language, website):
    lineage = lineage_sources()
    group = target["group"]
    if group == "terms" and (location := lineage.locations.get(target["row"]["id"])):
        supports = lineage_support_entries(language)
        return [(supports[drop["supportId"]], localized_text(drop.get("note"), language))
                for drop in location["drops"] if drop["supportId"] in supports]
    if group == "nodes" and target["facet"] == "support":
        drops = lineage.by_support.get(target["ident"], ())
        results = _lineage_location_entries((ident for ident, _ in drops), language, website)
        return [(results[ident], localized_text(drop.get("note"), language))
                for ident, drop in drops if ident in results]
    return []


def league_visual(slug):
    accent, icon_ref = LEAGUE_VISUALS.get(slug, (None, ""))
    if icon_ref.startswith("currency."):
        icon_ref = currencies().get(icon_ref, {}).get("imageLocal")
    return accent, icon_ref or None


def _article_subject_colors(entry, language):
    target = entry.target
    if target["group"] != "items":
        return {}
    record = target["row"]
    accent, _ = lexicon_entry_visual(entry)
    colors = {entry.title: accent or PALETTE["normal"]}
    if (base := record.get("base")) and (base_record := base_items().get(base)):
        base_name = (base_record.get("de") if language == "de" else base) or base
        colors.setdefault(base_name, PALETTE["normal"])
    return colors


@lru_cache(maxsize=2)
def _gem_art_by_name(group):
    return {row["name"].casefold(): row["icon"] for row in catalogue()[group].values() if row.get("icon")}


def lexicon_entry_visual(entry):
    """Return the offline artwork reference and its category accent."""
    target = entry.target
    group, facet = target["group"], target.get("facet")
    record = target.get("row", {})
    if group == "terms":
        if guide := league_guides().get(record.get("id")):
            accent, ref = league_visual(guide["slug"])
            return accent, record.get("imageLocal") or ref
        role = record.get("role")
    elif group == "nodes":
        role = {"skill": "gem", "support": "support"}.get(facet)
    elif group == "items":
        role = facet
    else:
        role = None
    node_id = target["ident"] if group == "nodes" and facet not in {"skill", "support"} else None
    ref = tooltip_art_ref(record, node_id=node_id)
    if not ref and group == "terms" and role in {"gem", "support"}:
        name = record["title"].get("en", "").casefold()
        ref = _gem_art_by_name("skills" if role == "gem" else "supports").get(name)
    if not ref and group == "items" and facet in {"waystone", "tablet"}:
        ref = _waystone_art() if facet == "waystone" else _tablet_art(record.get("name"))
    return TITLE_ROLE_COLORS.get(role), ref


def _waystone_art():
    from poe2_overlay_base import HUD_ICON_ART  # the base imports this module
    return HUD_ICON_ART["atlas_waystone"][0]


def _tablet_art(name):
    from poe2_tablets import load_tablets, tablet_art
    base = next((key for key, base in load_tablets()["bases"].items() if base["en"] == name), None)
    return tablet_art(base) if base else ""


def _related_tile(entry, language, pick, *, note=""):
    """A related entry as a tile of the calm sheet: its own picture, its name, what it is (or the note on how the two
    belong together) and the hover card."""
    from poe2_lexicon_sheet import entry_picture, entry_sign, kind_label
    kind = lookup_kind(entry)
    _, ref = lexicon_entry_visual(entry)
    return {"title": entry.title, "action": lambda: pick(entry), "art": ref or "", "icon": entry_sign(entry),
            "picture": entry_picture(entry),
            "subtitle": note or kind_label(kind, lookup_tag(entry, language), language),
            "preview": (entry.title, preview_summary(entry, language), None, ref)}


def _preview_subtitle(entry, language):
    target = entry.target
    if target["group"] != "terms":
        return " · ".join(entry.details)
    record = target["row"]
    if record["id"] in league_guides():
        return display_label(GROUPS["league"], language)
    if record.get("mechanic"):
        return display_label(MECHANICS_LABELS, language)
    return " · ".join(entry.details[1:])


def _modifier_tags(window, row, tags, language, *, context=(), action=None):
    px, theme = window.layout.px, window.theme
    style = catalogue().get("affixUi", {})

    def pill(text, color=None):
        label = tk.Label(row, text=text, font=window.ui_font(8), padx=px(4), pady=px(1), bd=0)
        window.style_lookup_badge(label, color or theme.text, tint=.12 if color else 0)
        if action:
            label.configure(cursor="hand2")
            label.bind("<ButtonRelease-1>", lambda event: action())

    for value in context:
        pill(value)
    for tag in tags:
        color = style.get("tagColors", {}).get(tag)
        pill(tag_label(tag, language), color if color != style.get("defaultTagColor") else None)


def _guide_url(value, language):
    if not isinstance(value, str):
        return ""
    parts = urlsplit(value)
    if parts.scheme or parts.netloc or not parts.path.startswith("/") or "\\" in value:
        return ""
    return _localized_url(urlunsplit(parts._replace(scheme="https", netloc="buildschmiede.de")), language)


GUIDE_ICONS = {"campaign": "quest", "atlas": "atlas_quests", "faq": "faq", "constructs": "endgame",
               "build": "build", "tips": "learn", "crafting-helper": "tools", "lexicon": "lookup", "league": "endgame"}


def _native_guide(window, local, label, language):
    """Runbook target of a guide link. The action carries the icon of its link row; leagues show their art."""
    action = _native_guide_action(window, local, label, language)
    if action:
        kind = local.get("kind")
        art = league_visual(local.get("id"))[1] if kind == "league" else None
        action.link_icon = GUIDE_ICONS.get(kind, ""), art or ""
    return action


def _native_guide_action(window, local, label, language):
    kind, ident = local.get("kind"), local.get("id")
    if kind == "campaign" and ident:
        if window.lookup_category_available(kind) and (area := window.campaign_area_for_layout(ident)):
            return lambda: window.open_link(("area", area))
    elif kind == "atlas" and window.lookup_category_available(kind):
        if any(ident == quest["id"] or any(ident == step["id"] for step in quest["steps"])
               for quest in window.endgame._questlines()):
            return lambda: window.open_atlas_tab("quests", ident, from_lookup=True)
    entry = None
    if kind in {"faq", "constructs"}:
        if kind == "constructs" and not ident and window.lookup_category_available(kind):
            return lambda: window._set_lookup(kind, query="")
        entry = next((entry for entry in editorial_entries(language)
                      if entry.category == kind and entry.target["id"] == ident), None)
    elif kind in {"league", "lexicon"}:
        website = window.app.website_lexicon()
        record = website.get(ident) or next((row for row in website.values() if row.get("slug") == ident), None)
        if record and (kind == "lexicon" or record["id"] in league_guides()):
            entry = next(published_terms(language, {record["id"]: record}), None)
    elif kind == "build":
        build = next((build for build in window.companion.data.get("builds", ()) if build["id"] == ident), None)
        if build:
            entry = make("builds", build["name"], build)
    elif kind == "tips" and ident in AFFIX_TIPS:
        entry = make("tips", label, ident)
    elif kind == "crafting-helper":
        entry = make("tools", label, kind)
    if entry and window.lookup_entry_available(entry):
        return lambda: window._set_lookup(entry.category, query="", entry=entry)
    return None


def _is_guide_section(url):
    """True for a website link to a guide section the Runbook maps in lexicon-guides.v1.json."""
    parts = urlsplit(url or "")
    if (parts.hostname or "").removeprefix("www.") != "buildschmiede.de" or not parts.fragment:
        return False
    sections = {(urlsplit(target.get("url") or "").path.rstrip("/"), urlsplit(target.get("url") or "").fragment)
                for target in lexicon_guides()[1].values() if isinstance(target, dict)}
    return (parts.path.rstrip("/"), parts.fragment) in sections


def _guide_links(window, ids, targets, language):
    links = []
    actions = set()
    for ident in dict.fromkeys(ids):
        if target := targets.get(ident):
            label = localized_text(target["label"], language)
            local = target.get("local") or {}
            action = _native_guide(window, local, label, language)
            url = _guide_url(target.get("url"), language)
            if label and (action or url):
                if action:
                    key = local.get("kind"), local.get("id")
                    if key in actions:
                        continue
                    actions.add(key)
                links.append((label, action, url))
    return links


def _related_guides(window, entry, language):
    record = entry.target.get("article") or entry.target.get("row") or {}
    slug = record.get("slug")
    if not slug and record.get("id", "").startswith("website."):
        fragment = urlsplit(record.get("url") or "").fragment
        slug = fragment.removeprefix("begriff-") if fragment.startswith("begriff-") else record["id"].removeprefix("website.")
    if not slug:
        return []
    terms, targets = lexicon_guides()
    return _guide_links(window, terms.get(slug, ()), targets, language)


def _farming_route(window, entry, language):
    target = entry.target
    if target["group"] != "items":
        return "", [], ""
    record = target["row"]
    key = record.get("currencyId")
    if not key and target["facet"] == "unique":
        key = "unique:" + record["name"]
    if path := lexicon_farming().get(key):
        _, targets = lexicon_guides()
        return localized_text(path["note"], language), _guide_links(window, path["guides"], targets, language), path["source"]
    return "", [], ""


LEGACY_HEADING = ("Aldurs Vermächtnis", "Aldur's Legacy", "Aldur's Legacy")


def catalogue_item_name(name, language):
    """Display name of a catalogue item: German in DE, the game's English name otherwise."""
    if language == "de":
        row = next((row for row in catalogue()["items"] if row.get("name") == name), None)
        return (row or {}).get("de") or name
    return name


@lru_cache(maxsize=3)
def _named_entries(language):
    """Skill, support and passive entries by English name, for the links between related entries."""
    gems, nodes = {}, {}
    for entry in catalogue_entries(language, "nodes"):
        row = entry.target["row"]
        if entry.target["facet"] in ("skill", "support"):
            gems.setdefault(name_key(row.get("name")), entry)
        else:
            nodes.setdefault((name_key(row.get("class")), name_key(row.get("name"))), entry)
    return gems, nodes


def _related_groups(group, facet, record):
    """Catalogue and preview relations merged by heading, catalogue first, each reference once."""
    merged = {}
    for key, refs in (*ascendancy_relations(group, facet, record), *preview_relations(group, facet, record)):
        merged.setdefault(key, []).extend(ref for ref in refs if ref not in merged.get(key, ()))
    return tuple(merged.items())


def _preview_related(entry, language):
    """The class, Ascendancy, starting point, nodes and skills an entry belongs to, as Lexicon entries by heading.

    References go by English name, so they open the catalogue entry once the game export brings it."""
    target = entry.target
    groups = _related_groups(target["group"], target.get("facet"), target.get("row", {}))
    if not groups:
        return ()
    gems, nodes = _named_entries(language)
    # A link to a class or Ascendancy opens the editorial term that took over its catalogue term.
    joined = {term["ascendancyTerm"]: term for term in bundled_lexicon().values() if term.get("ascendancyTerm")}
    terms = {**preview_terms(), **ascendancy_terms(), **joined}
    result = []
    for key, refs in groups:
        items = []
        for kind, *names in refs:
            if kind == "term":
                items.extend(published_terms(language, {names[0]: terms[names[0]]}) if names[0] in terms else ())
            elif item := (gems.get(name_key(names[0])) if kind == "gem"
                          else nodes.get((name_key(names[0]), name_key(names[1])))):
                items.append(item)
        items = [item for item in items if item.target.get("row") is not target.get("row")]
        if items:
            result.append((display_label(RELATION_LABELS[key], language), items))
    return result


def _catalogue_item(window, language, name):
    """The Lexicon's entry of an item by its English name, or None where it has none the HUD can show."""
    _, items = lexicon_terms_and_items(language, window.app.website_lexicon())
    entry = next((item for item in items if item.target.get("row", {}).get("name") == name), None)
    return entry if entry is not None and window.lookup_entry_available(entry) else None


def _open_catalogue_item(window, language, name):
    """Open another item article; the item list is built only on click."""
    def open_item():
        if (entry := _catalogue_item(window, language, name)) is not None:
            window._set_lookup(entry.category, query="", entry=entry)
    return open_item


def _unique_trade(window, name):
    """The trade site's search for a unique by its name, in the player's league. The market's lists hold no uniques, and
    the Runbook asks nothing itself here: the click opens the browser."""
    def search():
        from poe2_device_strip import trade_league
        from poe2_item_actions import market_trade_name, market_trade_url
        from poe2_trade_site import open_trade_site
        payload = {"query": {"status": {"option": "securable"}, "name": market_trade_name(name)}, "sort": {"price": "asc"}}
        open_trade_site(market_trade_url(trade_league(window.app), payload), window.app)
    return search


MARKET_PRICE_LABEL = ("Marktpreis prüfen", "Marktpreis prüfen", "Check market price")
RUNBOOK_ACTIONS_LABEL = ("Weiter im Runbook", "Weiter im Runbook", "Continue in the Runbook")
POE2DB_OVERVIEWS = frozenset(("currency", "keywords"))
WEB_ENTRY_LABEL = ("Eintrag im Web", "Eintrag im Web", "Entry on the web")


def _market_price_action(window, record, language):
    """Items the market lists link straight to their price."""
    available = getattr(window, "lookup_category_available", None)
    category = market_category_for(record.get("name"))
    if category and available and available("market"):
        return (display_label(MARKET_PRICE_LABEL, language),
                lambda: window._set_lookup("market", subcategory=category, market_query=record["name"]))
    return None


def _render_league_sections(guide, sections, language, message, *, compact, section=None, toggle=None, sheet=None):
    """Headed paragraphs in the stacked layout; in the profile every part is a card (section), and the
    first one carries the compact switch. sheet, the calm one, shows how the encounter plays out and folds the rest."""
    sections = dict(sections)
    headings = (
        ("play", ("So läuft die Begegnung ab", "So läuft die Begegnung ab", "How the encounter plays out"), "info"),
        ("purpose", ("Wann lohnt es sich?", "Wann lohnt es sich?", "When is it worth doing?"), "success"),
        ("scale", ("Aufwand und Ertrag", "Aufwand und Ertrag", "Difficulty and rewards"), "info"),
        ("rewards", ("Belohnungen", "Belohnungen", "Rewards"), "quest"),
    )
    for key, label, tone in headings:
        if not sections.get(key):
            continue
        heading = display_label(label, language)
        if sheet and key != "play":
            part = sheet.section(heading, fold=True, place="body")
        elif section:
            part = section(heading, tone=tone, toggle=toggle, compact=compact)
            toggle = None
        else:
            message(heading, tone=tone, heading=True)
            part = nullcontext()
        with part:
            if key == "play" and (sheet or not compact) and (steps := LEAGUE_STEPS.get(guide["slug"])):
                captions = [display_label(step, language) for step in steps]
                accent = LEAGUE_VISUALS[guide["slug"]][0]
                if sheet:
                    sheet.steps(captions)
                else:
                    message(" → ".join(captions), manual_colors=dict.fromkeys(captions, accent), points=10)
            for paragraph in sections[key].split("\n\n"):
                message(paragraph)


def _sheet_chips(window, entry, language, tag, accent, *, label=None):
    """Type tag, then the details (currency family, base class, modifier group), all in the badge color: an Abyss
    omen reads green, a Ritual omen pink. A league family opens its league article. A term's first detail is
    its summary, which the facts show instead. label: another word for the type tag."""
    skip = {tag, display_label(ITEM_KINDS["currency"], language)}
    color = window.lookup_badge_color(entry, accent)
    chips = [(label or tag, color, None)]
    term = entry.target["group"] == "terms"
    if term and label and label != tag:
        return chips  # what it is; the topic of its list says nothing more
    for detail in entry.details[1:] if term else entry.details:
        if detail and detail not in skip and len(detail) <= 40:
            skip.add(detail)
            action = (_native_guide(window, {"kind": "league", "id": entry.league}, detail, language)
                      if entry.league in LEAGUE_VISUALS and not term else None)
            chips.append((detail, color, action))
    return chips


def _render_article(window, language, message, row, button, link, pages, *, picture=None, title=None,
                    badge=None, button_art=None, detail_control=None, profile=None, entry=None, pick=None,
                    map_report=False):
    entry = entry or window.lookup_entry
    pick = pick or window._pick_lookup
    target = entry.target
    group = target["group"]
    record = target.get("row", {})
    en, de = language == "en", language == "de"
    default_compact = getattr(window, "guide_mode", None) == "veteran"
    kind = lookup_kind(entry)
    tag = lookup_tag(entry, language)
    # Every article uses the profile ("Steckbrief") the HUD hands in; callers without one keep the stacked layout.
    sheet = profile() if profile else None
    calm = sheet is not None and getattr(sheet, "calm", False) is True
    market_fact = None

    def card(heading, **style):
        """Profile: the following lines get a card of their own. Stacked layout: they simply follow."""
        return sheet.section(heading, **style) if sheet else nullcontext()

    def headed(heading, tone="gold"):
        """Profile: a card with this heading. Stacked layout: the heading as a line of its own."""
        if sheet:
            return sheet.section(heading, tone=tone)
        message(heading, tone=tone)
        return nullcontext()

    def text(german, english):
        return pair_text(german, english, language)

    def details(values, *, points=9):
        skip = {tag} if badge else set()
        if badge and kind == "omen":
            skip.add(display_label(ITEM_KINDS["currency"], language))
        value = " · ".join(part for part in values if part and part not in skip)
        if value:
            message(value, tone="muted", points=points)

    def lines(values):
        values = public_stats(values)
        if calm:
            # "Legacy of Mage's Legacy" stands four times on Mageblood: once with its number.
            counts = {value: values.count(value) for value in values}
            values = [f"{count}× {value}" if count > 1 else value for value, count in counts.items()]
        for value in values:
            message(value)

    def modifiers(original, german=()):
        source_lines = public_stats(original)
        translated = public_stats(german) if de else ()
        if not translated:
            lines(display_stats(source_lines, language))
        elif len(translated) == len(source_lines):
            lines(translated)
        else:
            lines(dict.fromkeys((*translated, *display_stats(source_lines, language))))

    def source(url):
        """A reference page. A page about something other than this entry names its subject."""
        parts = urlsplit(url or "")
        if parts.scheme != "https" or is_overview_page(url):
            return
        label = {"www.poe2wiki.net": "PoE2Wiki", "buildschmiede.de": "Buildschmiede", "www.pathofexile.com": "GGG",
                 "pathofexile2.com": "GGG", "web.poecdn.com": "GGG", "revealpoe2.com": "RevealPoE2",
                 "hiddenstat.gg": "Hiddenstat", "vaal.tools": "vaal.tools", "lockit.gg": "Lockit",
                 "www.youtube.com": "YouTube", "youtube.com": "YouTube"}.get(parts.hostname, "PoE2DB")
        page = unquote(parts.path).strip("/").rpartition("/")[2]
        if page and label != "GGG" and _page_key(page) != _page_key(record.get("name") or ""):
            label += " · " + page.replace("_", " ")
        links.append((label, url))

    def editorial_links(article):
        for item in article.get("links", ()):
            # Which guide sections an entry links is decided by lexicon-guides.v1.json, not by the website copy.
            if _is_guide_section(item.get("url")):
                continue
            label = item["label"]
            if isinstance(label, dict):
                label = label.get(language) or label.get("en" if en else "de")
            if label:
                links.append(reference_link(label, item["url"], language))

    def guide_links(entries):
        for label, action, guide_url in entries:
            identity = _link_identity(guide_url)
            if identity and identity in shown_links:
                continue
            if identity:
                shown_links.add(identity)
            if action:
                runbook_actions.append((label, action))
            elif guide_url:
                guide_pages.append((label, guide_url))

    def announced():
        """The 1.0 preview: what the patch notes announce for this entry, and a note on entries only it knows."""
        changes = preview_changes(group, target.get("facet"), record)
        note = preview_note(record)
        if not changes and not note:
            return
        heading = changes_heading(catalogue_version(group, target.get("facet")))
        if calm:
            sheet.changes(display_label(heading, language), display_label(note, language) if note else "",
                          [change_parts(change, language) for change in changes])
            return
        with headed(display_label(heading, language)):
            if note:
                message(display_label(note, language), tone="muted", points=9)
            for change in changes:
                message(change_text(change, language))

    # Every button of an article gathers at its end: first what opens inside the Runbook, then the web.
    runbook_actions = []
    guide_pages = []
    links = []
    shown_links = set()
    url = None
    precise_currency_link = None
    guide = league_guides().get(record.get("id")) if group == "terms" else None
    lineage = lineage_sources()
    lineage_location = lineage.locations.get(record["id"]) if group == "terms" else None
    has_lineage_drops = kind == "lineage" and target["ident"] in lineage.by_support
    related_guides = _related_guides(window, entry, language)
    summary, content = entry_copy(entry, language)
    if group == "terms":
        content = _map_practice(record, content)
        if calm:
            content = _without_tiles(content, _map_targets(record, language))
    map_header = False
    if guide:
        content = tuple(league_sections(guide, language))
        short_copy = compact_league_copy(guide, language)
    else:
        short = compact_practice(entry, language)
        short_copy = (summary, (short,)) if short else ()
    long_copy = (summary, content) if content or (guide and summary) else ()
    overrides = window.lexicon.detail_overrides
    key = lookup_favorite_path(entry) if short_copy else ()
    compact, switch = detail_variant(short_copy, long_copy, default_compact=default_compact,
                                     overrides=overrides, key=key)
    if compact and short_copy:
        summary, content = short_copy

    def toggle_detail():
        overrides[key] = not compact
        window.refresh_guide()

    action = detail_action(compact, language, toggle_detail) if switch else None
    accent, ref = lexicon_entry_visual(entry)
    if not ref and group == "terms" and record.get("kind") == "map":
        # The Waystone beside the map's name (Fabi, 18.12.2026: the game's own pictures).
        ref = _waystone_art()
    if sheet:
        if guide:
            patch = (guide["patch"], guide.get("patchStatus"))
        else:
            review = entry_review(group, target.get("facet"), record)
            patch = review if review[0] else None
            if calm and (gone := removed_patch(group, target.get("facet"), record)):
                # "1.0 Verified" on a thing that 1.0 took out of the game said the opposite.
                patch = gone, "removed"
        subtitle = None
        if language == "hybrid" and group == "terms":
            subtitle = " · ".join(name for name in dict.fromkeys(record["title"].values()) if name != entry.title)
        elif language == "hybrid" and group == "nodes" and unbound_name(record.get("de")) != entry.title:
            subtitle = unbound_name(record.get("de"))
        if calm:
            from poe2_lexicon_sheet import kind_label
        chips = _sheet_chips(window, entry, language, tag, accent,
                             label=kind_label(kind, tag, language) if calm else None)
        atlas_map = _is_atlas_map(entry)
        if atlas_map:
            # Fabi (18.12.2026, Stand 2): under the name what kind of place it is; its regions follow as chips.
            subtitle, chips, patch = " · ".join(filter(None, (subtitle, tag))), [], None
        picture = None
        if group == "terms" and record.get("kind") == "boss":
            # The boss's screenshot, round as on the map card (Fabi, 18.12.2026).
            from poe2_map_tips_ui import boss_picture
            picture = lambda master, size: boss_picture(master, record, size)  # noqa: E731
        # The Waystone of an Atlas map a little larger (Fabi, 18.12.2026).
        badges = {}
        if calm and lookup_gem_attributes(entry):
            badges["badges"] = lambda chips: gem_attribute_badges(window, chips, entry, tinted=False)
        header_card = sheet.header(entry.title, ref, accent, chips, patch, subtitle=subtitle or None, picture=picture,
                                   art_scale=1.08 if atlas_map else 1.0, **badges)
        if atlas_map:
            from poe2_map_tips_ui import map_banner
            map_banner(window, header_card, record.get("id"))
    elif title:
        title(entry.title, summary, ref=ref, body_color=accent)
    else:
        message(entry.title, body_color=accent)
    if ref and picture and not sheet:
        picture(ref)
    if badge and not sheet:
        if guide:
            badge(tag, entry, accent, guide["patch"], guide.get("patchStatus"))
        elif (review := entry_review(group, target.get("facet"), record))[0]:
            badge(tag, entry, accent, *review)
        else:
            badge(tag, entry, accent)
    if group == "terms":
        # In the map (map_report) the card knows the area level of the run from the client log.
        live_level = None
        if map_report and record.get("kind") in MAP_TIP_KINDS:
            from poe2_map_tips_ui import live_area_level
            live_level = live_area_level()
        if sheet and (map_header := _map_header(window, sheet, record, language, pick, live_level)):
            # The map's tips come right under its values; the summary would only repeat them.
            if record.get("kind") in MAP_TIP_KINDS:
                # The tips module reaches the overlay base, which imports this module.
                from poe2_map_tips_ui import render_map_tips
                _, related = _map_related(record, language, window.app.website_lexicon())
                bosses = [(item, lambda item=item: pick(item)) for item in related
                          if (item.target.get("row") or {}).get("kind") == "boss"]
                render_map_tips(window, sheet, record["id"], report=map_report, area_level=live_level, record=record,
                                bosses=bosses)
        elif sheet:
            sheet.fact("overview" if guide else "meaning", summary)
        else:
            if not badge:
                subtitle = _preview_subtitle(entry, language)
                if guide:
                    subtitle += " · Patch " + guide["patch"]
                details((subtitle,))
            if language == "hybrid":
                titles = [name for name in dict.fromkeys(record["title"].values()) if name != entry.title]
                message(" · ".join(titles), tone="muted", points=10)
            if summary:
                message(summary)
        announced()
        if guide:
            url = web_url(language, "begriff-" + guide["slug"], thema="league")
        else:
            editorial_links(record)
            url = record.get("url")
    elif group == "nodes":
        passive = calm and target["facet"] not in {"skill", "support"}
        if sheet:
            if not passive:
                sheet.fact("effect", summary)
            market_fact = _market_price_action(window, record, language)
        else:
            details(entry.details)
            if language == "hybrid" and record.get("de") != entry.title:
                message(record.get("de"), tone="muted", points=10)
            if summary:
                message(summary)
            if market := _market_price_action(window, record, language):
                runbook_actions.append(market)
        announced()
        stats = record.get("statsHybrid") if language == "hybrid" else None
        family = record.get("family")
        if family == record["name"]:
            family = None
        elif family:
            family = (record.get("familyDe") if de else None) or family
        weapon = record.get("weapon") or ""
        type_tags = {"support", "lineage", "unterstützung", "abstammung"} if target["facet"] == "support" else set()
        traits = ", ".join(tag for tag in gem_tags(record) if tag.casefold() not in type_tags)
        traits_de = ", ".join(tag for tag in gem_tags(record, "tagsDe") if tag.casefold() not in type_tags)
        if calm:
            # A passive's lines are what it does and lead; a skill's kinds and weapon follow as chips.
            with sheet.main():
                modifiers(stats or record.get("stats", ()), record.get("statsDe", ()))
            if passive:
                sheet.fact("effect", summary)
            weapons = [(GERMAN_ITEM_TYPES.get(name, name) if de else name)
                       for name in map(str.strip, weapon.split(",")) if name]
            if weapons:
                sheet.fact("meaning", ", ".join(weapons), label=text("Waffe", "Weapon"))
            sheet.fact("family", family)
        with nullcontext() if calm else card(text("Werte", "Stats")):
            if calm:
                sheet.tags(_tag_chips((traits_de if de else "") or traits, traits, language))
                weapon = traits = traits_de = ""
                if not passive:
                    # The numbers of the game's own card, which only the tooltip of the same gem showed.
                    game_card = gem_card(target.get("ident"), record, language)
                    sheet.game_lines(text("Werte", "Stats"), game_card.lines if game_card else ())
            else:
                modifiers(stats or record.get("stats", ()), record.get("statsDe", ()))
            if family and not sheet:
                message(text("Familie", "Family") + " · " + family, tone="muted", points=10)
            if de:
                weapons = [GERMAN_ITEM_TYPES.get(name.strip(), name.strip()) for name in weapon.split(",")]
                message(", ".join(filter(None, weapons)))
                message(traits_de or traits)
            else:
                lines([traits, weapon])
        positions = sum(target["positions"].values()) if target["positions"] else 0
        if calm:
            if positions:
                sheet.fact("positions", str(positions), label=text("Im Passivbaum", "In the passive tree"))
            if market_fact:
                sheet.price(entry, market_fact[1])
        elif sheet:
            sheet.fact("family", family)
            if positions:
                sheet.fact("positions", text(f"{positions} im Passivbaum", f"{positions} in the passive tree"))
            if market_fact:
                sheet.fact("market", display_label(PRICE_LABEL, language), action=market_fact[1])
        elif positions:
            message(text("Positionen im Passivbaum", "Positions in the passive tree") + f" · {positions}",
                    tone="muted", points=10)
        source(record.get("source"))
        for extra in record.get("sources", ()):
            source(extra)
        if kind == "lineage":
            url = web_url(language, "support-" + target["ident"], thema="supports")
        elif target["facet"] != "support" and not record.get("preview"):
            fragment = ("skill-" if target["facet"] == "skill" else "passiv-") + target["ident"]
            url = web_url(language, fragment)
    elif group == "items":
        currency = target["facet"] == "currency"
        base_name = record.get("base")
        base_record = base_items().get(base_name) if base_name else None
        if de:
            base_name = (base_record or {}).get("de") or record.get("baseDe") or base_name
        # Pale Sovereign's Demand: the pop-up to build one's own stands at the top of the card (Fabi, 19.12.2026).
        affinity_tiers = unique_affinities(record.get("name")) if kind == "unique" else ()
        build_label = text("Selbst zusammenstellen", "Build your own")
        if sheet:
            sheet.fact("effect" if currency else "overview", summary)
            # The bases of eleven uniques (Agnar, Hiltless …) have no entry of their own: no button that leads nowhere.
            leads_on = calm and base_record and _catalogue_item(window, language, base_record["name"])
            sheet.fact("base", base_name, **({"action": _open_catalogue_item(window, language, base_record["name"])}
                                             if leads_on else {}))
            if affinity_tiers:
                sheet.fact("build", build_label, action=lambda: _open_affinities(window, record["name"]),
                           label=text("Affinitäten", "Affinities"))
            market_fact = _market_price_action(window, record, language)
        else:
            details((*entry.details, base_name), points=10)
            if summary:
                message(summary)
            if affinity_tiers:
                button(row(), build_label + " ›", lambda: _open_affinities(window, record["name"]))
            if market := _market_price_action(window, record, language):
                runbook_actions.append(market)
        announced()
        if calm:
            inks = catalogue().get("affixUi", {}).get("tagColors", {})
            sheet.chips([(caption, value, inks.get(kind_of), None)
                         for caption, value, kind_of in _item_values(record, en, de)])
        else:
            with card(text("Werte", "Stats")):
                lines(_item_lines(record, en, de))
        item_modifiers = (record.get("item", {}).get("implicit") or "", *record.get("stats", ()),
                          *record.get("variants", ()))
        if kind == "unique" and public_stats(item_modifiers) and not sheet:
            message(text("Modifikatoren", "Modifiers"), tone="gold")
        with card(text("Modifikatoren", "Modifiers")):
            modifiers(item_modifiers)
        if affinity_tiers:
            # Which affinities each line can grant: one fold per tier, closed, its affinities as chips that open the
            # pop-up with that one (Fabi, 19.12.2026: no wall of text; the bonuses are in the pop-up).
            with card(text("Affinitäten", "Affinities")):
                for tier, info, rows in affinity_tiers:
                    _affinity_fold(window, sheet, row, button, record["name"], tier, info, rows, text)
        if currency and calm:
            with card(text("Wirkung je Ausrüstung", "Effect by gear")):
                for names, effects in _gear_effects(record, de):
                    sheet.slots(names, text("Fassungsgebunden", "Socket-bound") if effects.get("bound") else "")
                    modifiers(effects.get("en", ()), effects.get("de", ()))
        with nullcontext() if calm else card(text("Wirkung je Ausrüstung", "Effect by gear")):
            for slot, effects in augments().get(record["currencyId"], {}).items() if currency and not calm else ():
                label_en = AUGMENT_SLOTS.get(slot, slot)
                label = (AUGMENT_SLOTS_DE.get(label_en) or GERMAN_ITEM_TYPES.get(label_en, label_en)) if de else label_en
                # The gear label names the slot; it is no glossary term of its own.
                message(label, tone="muted", points=10, heading=True)
                modifiers(effects.get("en", ()), effects.get("de", ()))
                if effects.get("bound"):
                    message(text("Fassungsgebunden", "Socket-bound"), tone="muted", points=9)
        with card(text("Garantierter Modifikator je Ausrüstung", "Guaranteed modifier by gear")):
            for (label_de, label_en), en_lines, de_lines in guaranteed_modifiers(record) if currency else ():
                if calm:
                    sheet.slots((label_de if de else label_en,))
                else:
                    message(label_de if de else label_en, tone="muted", points=10, heading=True)
                modifiers(en_lines, de_lines)
        if currency and (legacy := lexicon_legacy().get(record.get("currencyId"))):
            unique = catalogue_item_name(legacy["unique"], language)
            with headed(display_label(LEGACY_HEADING, language)):
                message(display_label((
                    f"Stammt von {unique}. Seit 1.0 ist die Rune fassungsgebunden und passt nicht in {unique} selbst.",
                    f"Stammt von {unique}. Seit 1.0 ist die Rune fassungsgebunden und passt nicht in {unique} selbst.",
                    f"Comes from {unique}. Since 1.0 the rune is socket-bound and cannot be socketed into {unique} itself.",
                ), language))
                if note := localized_text(legacy.get("note"), language):
                    message(note)
            open_unique = _open_catalogue_item(window, language, legacy["unique"])
            open_unique.link_icon = "inventory", tooltip_art_ref({"name": legacy["unique"], "kind": "unique"}) or ""
            runbook_actions.append((unique, open_unique))
        if kind == "unique" and (legacy := legacy_runes_by_unique().get(record.get("name"))):
            rune_row = currencies().get(legacy["currencyId"], {})
            rune = (rune_row.get("de") if de else None) or rune_row.get("name") or legacy["currencyId"]
            name = (record.get("de") if de else None) or record["name"]
            with headed(display_label(LEGACY_HEADING, language)):
                message(display_label((
                    f"Aus {name} lässt sich die Rune {rune} herstellen. Seit 1.0 passt sie nicht in {name} selbst.",
                    f"Aus {name} lässt sich die Rune {rune} herstellen. Seit 1.0 passt sie nicht in {name} selbst.",
                    f"{name} can be turned into the rune {rune}. Since 1.0 it cannot be socketed into {name} itself.",
                ), language))
                for effects in augments().get(legacy["currencyId"], {}).values():
                    modifiers(effects.get("en", ()), effects.get("de", ()))
            open_rune = _open_catalogue_item(window, language, rune_row.get("name"))
            open_rune.link_icon = "market_rune", rune_row.get("imageLocal") or ""
            runbook_actions.append((rune, open_rune))
        if kind == "unique" and (choices := lexicon_choices().get(record.get("name"))):
            heading = localized_text(choices["heading"], language)
            with (sheet.section(heading, fold=True, place="body", chips=(str(len(choices["choices"])),)) if calm
                  else headed(heading)):
                message(localized_text(choices["note"], language), tone="muted", points=9)
                for choice in choices["choices"]:
                    # Mage's Legacies carry a name each; Morior Invictus rolls plain modifiers.
                    if name := choice.get("de" if de else "en"):
                        message(name, tone="muted", points=10, heading=True)
                    message(choice["effect"]["de" if de else "en"])
        # The item's own reference pages lead; pages about where to find it follow.
        source(poe2db_item_page(record.get("name")))
        source((record.get("sourceDe") if de else None) or record.get("source"))
        farm_note, farm_links, farm_source = _farming_route(window, entry, language)
        if farm_note and sheet:
            sheet.fact("source", farm_note)
        elif farm_note:
            message(text("Wo finde ich das?", "Where to find it"), tone="gold")
            for paragraph in farm_note.split("\n\n"):
                message(paragraph)
        if calm and market_fact:
            sheet.price(entry, market_fact[1])
        elif calm and kind == "unique" and window.lookup_category_available("market"):
            sheet.trade(_unique_trade(window, record["name"]))
        elif sheet and market_fact:
            sheet.fact("market", display_label(PRICE_LABEL, language), action=market_fact[1])
        if farm_note:
            if farm_links:
                guide_links(farm_links)
            source(farm_source)
        if article := target.get("article"):
            editorial_links(article)
            url = article.get("url")
        source_url = (record.get("sourceDe") if de else None) or record.get("source")
        item_page = next((page for page in (poe2db_item_page(record.get("name")), source_url)
                          if page and not is_overview_page(page)), None)
        if currency and item_page:
            precise_currency_link = _link_identity(item_page)
        base = record if record.get("kind") in {None, "tablet", "waystone"} else base_items().get(record.get("base"))
        if base:
            def show_affixes():
                browser = window.lexicon
                window._remember_lookup()
                browser.group, browser.facet, browser.query, browser.base = "mods", "", "", base
                window._set_lookup()
            show_affixes.link_icon = "modifier", ""
            runbook_actions.append((text("Passende Affixe", "Applicable affixes"), show_affixes))
        if currency and not url and record.get("currencyId"):
            url = web_url(language, "lexikon-filter", thema="currency", currency=record["currencyId"])
        elif not currency and not record.get("preview"):
            url = web_url(language, "lexikon-filter", thema="items", item=record["name"])
    else:
        if sheet:
            sheet.fact("overview", summary)
        else:
            details(entry.details, points=10)
            if summary:
                message(summary)
        variants = target["rows"]
        if calm:
            # The best tier first: the last page hid what one looks for.
            variants = sorted(variants, key=lambda variant: -((variant.level if group == "pools" else variant["level"]) or 0))
        base = window.lexicon.base if window.lexicon.category == "mods" else None
        page = min(window.lexicon.variant_page, (len(variants) - 1) // VARIANTS_PER_PAGE)
        start = page * VARIANTS_PER_PAGE
        shared = ()
        if calm:
            kinds = [list(variant.tags if group == "pools" else variant["tags"]) for variant in variants]
            shared = [tag for tag in kinds[0] if tag != "default" and all(tag in tags for tags in kinds)] if kinds else ()
            sheet.tags(_tag_chips(shared, shared, language))
        with card(text("Varianten", "Variants")):
            for variant in variants[start:start + VARIANTS_PER_PAGE]:
                if group == "pools":
                    tier, level = variant.tier, variant.level
                    names_en, names_de = variant.names_en, variant.names_de
                    stats_en, stats_de = variant.stats_en, variant.stats_de
                    weight, tags = variant.weight, variant.tags
                    names = (names_de or names_en) if de else (names_en or names_de)
                    name = " / ".join(names)
                    # 1 and 0 only say that it can roll, not how often.
                    known = type(weight) is int and weight > 1
                    suffix = text(f" · Rollgewicht {weight}", f" · Roll weight {weight}") if known else ""
                else:
                    tier, level = variant.get("tier"), variant["level"]
                    source_name = public_name(variant["name"], variant["id"])
                    name = (variant.get("de") or source_name) if de else source_name
                    stats_en, stats_de = variant["stats"], variant.get("statsDe", ())
                    tags = tuple(tag for tag in variant["tags"] if tag != "default")
                    weight = affix_weight(variant, base) if base else None
                    suffix = text(f" · Rollgewicht {weight}", f" · Roll weight {weight}") if type(weight) is int else ""
                    source(variant.get("source"))
                level_label = display_label((f"Gegenstandsstufe {level}", f"Itemlevel {level}", f"Item level {level}"),
                                            language)
                if group == "affixes" and is_unique_effect(variant):
                    origin = text("Einzigartiger Gegenstand", "Unique item")
                    level_label = origin if level == 1 else f"{origin} · {level_label}"
                tier_label = str(tier) if tier and str(tier).startswith("T") else f"T{tier}" if tier else ""
                if calm:
                    with sheet.variant(name, (tier_label, level_label, suffix.removeprefix(" · ")),
                                       _tag_chips([tag for tag in tags if tag not in shared], (), language)):
                        modifiers(stats_en or stats_de, stats_de)
                    continue
                label = " · ".join(filter(None, (name, tier_label, level_label)))
                message(label + suffix, tone="gold", points=10)
                modifiers(stats_en or stats_de, stats_de)
                if tags:
                    _modifier_tags(window, row(), tags, language)
            def go(page):
                window.lexicon.variant_page = page
                window.refresh_guide()
            pages(page, VARIANTS_PER_PAGE, len(variants), go)
        source(target.get("url"))
        url = web_url(language, "affix-katalog")
    has_explanation = content and not guide and (not lineage_location or record.get("article"))
    explanation = text("Erklärung & Praxis", "Explanation & examples") if has_explanation else None
    if sheet:
        if has_explanation:
            sheet.practice(content, action, compact=compact, review=entry_needs_review(entry))
    elif detail_control and action and (has_explanation or guide):
        detail_control(*action, compact=compact, heading=explanation)
    elif explanation:
        message(explanation, tone="gold")
    if has_explanation and not sheet:
        for paragraph in content:
            message(paragraph)
    if guide:
        _render_league_sections(guide, content, language, message, compact=compact,
                                section=sheet.section if sheet else None, toggle=action if sheet else None,
                                sheet=sheet if calm else None)
        if guide["slug"] == "delirium":
            show_constructs = lambda: window._set_lookup("constructs", query="")  # noqa: E731
            show_constructs.link_icon = "endgame", ""
            runbook_actions.append((text("Konstrukt-Fundorte", "Construct maps"), show_constructs))
        related = _league_related(guide, language, window.app.website_lexicon(), featured=True, compact=compact)
        if related and calm:
            sheet.tiles(text("Im Lexikon nachschlagen", "Explore in the glossary"),
                        [_related_tile(item, language, pick) for item in related])
        elif related:
            with headed(text("Im Lexikon nachschlagen", "Explore in the glossary")):
                controls = row()
                for item in related:
                    widget = button(controls, item.title, lambda item=item: pick(item))
                    ref = tooltip_art_ref(item.target["row"])
                    if button_art:
                        button_art(widget, ref, 22)
                        widget.configure(wraplength=window.layout.px(150), fg=window.theme.accent)
                    preview = (item.title, preview_summary(item, language), None, ref)
                    widget.detail_at_point = lambda x, y, preview=preview: (preview[0], preview)
                    window.app.term_tips.register(widget)
    facts = _map_facts(record, language) if group == "terms" else []
    if facts and not map_header:
        with headed(display_label(MAP_FACTS_HEADING, language)):
            for label, value in facts:
                message(f"{label}: {value}")
    map_heading, map_items = (_map_related(record, language, window.app.website_lexicon())
                              if group == "terms" and not map_header else (None, []))
    if map_items:
        with headed(map_heading):
            controls = row()
            for item in map_items:
                widget = button(controls, item.title, lambda item=item: pick(item))
                widget.configure(fg=window.theme.accent, wraplength=window.layout.px(220), justify="left")
                preview = (item.title, preview_summary(item, language), None, None)
                widget.detail_at_point = lambda x, y, preview=preview: (preview[0], preview)
                window.app.term_tips.register(widget)
    if calm:
        for heading, items in (*(_map_targets(record, language) if group == "terms" else ()),
                               *_preview_related(entry, language)):
            sheet.tiles(heading, [_related_tile(item, language, pick) for item in items])
    for heading, items in (_map_targets(record, language) if group == "terms" and not calm else ()):
        with headed(heading):
            controls = row()
            for item in items:
                widget = button(controls, item.title, lambda item=item: pick(item))
                widget.configure(fg=window.theme.accent, wraplength=window.layout.px(220), justify="left")
                if button_art:
                    _, ref = lexicon_entry_visual(item)
                    button_art(widget, ref, 22)
    for heading, items in () if calm else _preview_related(entry, language):
        with headed(heading):
            controls = row()
            for item in items:
                widget = button(controls, item.title, lambda item=item: pick(item))
                widget.configure(fg=window.theme.accent, wraplength=window.layout.px(150), justify="left")
                ref = tooltip_art_ref(item.target["row"])
                if button_art:
                    button_art(widget, ref, 22)
                tip = (item.title, preview_summary(item, language), None, ref)
                widget.detail_at_point = lambda x, y, tip=tip: (tip[0], tip)
                window.app.term_tips.register(widget)
    website = window.app.website_lexicon() if lineage_location or has_lineage_drops else {}
    related = _lineage_related(target, language, website) if website else []
    if related:
        headline = (display_label(LINEAGE_LABELS, language) if lineage_location
                    else text("Fundorte", "Drop locations"))
        if calm:
            sheet.tiles(headline, [_related_tile(item, language, pick, note=note) for item, note in related])
        with nullcontext() if calm else headed(headline):
            controls = None
            for item, note in () if calm else related:
                if controls is None:
                    controls = row()
                widget = button(controls, item.title, lambda item=item: pick(item))
                widget.configure(fg=window.theme.accent, wraplength=window.layout.px(220), justify="left")
                if button_art:
                    _, ref = lexicon_entry_visual(item)
                    button_art(widget, ref, 22)
                if note:
                    message(note)
                    controls = None
    if lineage_location and (slugs := lineage_location.get("related")):
        available = {item["slug"]: ident for ident, item in lineage.locations.items()}
        ids = [available[slug] for slug in slugs if slug in available]
        locations = _lineage_location_entries(ids, language, website)
        if locations and calm:
            sheet.tiles(text("Passende Orte", "Related locations"),
                        [_related_tile(item, language, pick) for item in locations.values()])
        elif locations:
            with headed(text("Passende Orte", "Related locations")):
                controls = row()
                for item in locations.values():
                    widget = button(controls, item.title, lambda item=item: pick(item))
                    widget.configure(fg=window.theme.accent, wraplength=window.layout.px(220), justify="left")
    if related_guides:
        guide_links(related_guides)
    if url:
        links.insert(0, (display_label(WEB_ENTRY_LABEL, language), url))
    own_page, references = [], []
    for position, (name, page_url) in enumerate(links):
        page_url = _localized_url(page_url, language)
        identity = _link_identity(page_url)
        if not identity or identity in shown_links:
            continue
        # PoE2DB overview pages (Currency, Keywords) give way to the item's own PoE2DB page.
        if (precise_currency_link and precise_currency_link[0] == "poe2db.tw"
                and precise_currency_link[1].casefold() not in POE2DB_OVERVIEWS
                and identity[0] == "poe2db.tw" and identity[1].casefold() in POE2DB_OVERVIEWS):
            continue
        (own_page if url and not position else references).append((name, page_url))
        shown_links.add(identity)
    # The entry's own web page leads, guides follow, then the reference databases.
    pages_on_web = own_page + guide_pages + references
    profiles = target.get("profiles", ())
    if calm:
        sheet.full_text()
    if sheet:
        sheet.close_facts()  # an item base has no fact in its header card: no empty rule either
        sheet.links(display_label(RUNBOOK_ACTIONS_LABEL, language), dict(runbook_actions).items())
        if group == "terms" and record.get("section") == "maps" and record.get("kind") in MAP_TIP_KINDS:
            # An Atlas map (Fabi, 18.12.2026): no "Mehr im Web" over "Eintrag im Web", the links under each other;
            # in the map they stand in the HUD's foot on the left of the map index, like the hideout's buttons.
            _map_web_links(window, sheet, pages_on_web, map_report)
        else:
            # No "Mehr im Web" over "Eintrag im Web" (Fabi, 18.12.2026): the links say where they lead.
            sheet.links(None, pages_on_web, external=True)
    elif runbook_actions:
        message(display_label(RUNBOOK_ACTIONS_LABEL, language), tone="gold")
        controls = row()
        for name, callback in dict(runbook_actions).items():
            widget = button(controls, name, callback)
            widget.configure(fg=window.theme.accent, wraplength=window.layout.px(220), justify="left")
    if pages_on_web and not sheet:
        controls = row()
        for name, page_url in pages_on_web:
            link(controls, name, page_url, wrap=220)
    if len(profiles) > 1:
        count = len(profiles)
        label = text(f"Profile & Quellen ({count})", f"Profiles & sources ({count})")
        if calm:
            with sheet.section(label, fold=True) as surface:
                sheet.pages(surface.sheet_body, profiles)
            return

        def toggle_profiles():
            if profile_links.winfo_manager():
                profile_links.pack_forget()
                fold_chevron(toggle, False, window.theme.accent)
            else:
                profile_links.pack(fill="x", padx=window.layout.px(4), pady=(0, window.layout.px(4)))
                fold_chevron(toggle, True, window.theme.accent)

        toggle = button(row(), label, toggle_profiles)
        toggle.configure(fg=window.theme.accent)
        fold_chevron(toggle, False, window.theme.accent)
        profile_links = row()
        profile_links.pack_forget()
        for profile, source_url in profiles:
            link(profile_links, profile, source_url, wrap=180)


def _gear_effects(record, de):
    """What a rune does by gear, [(names of the gear, effects)]; gear with the same effect shares one entry."""
    merged = {}
    for slot, effects in augments().get(record["currencyId"], {}).items():
        name = AUGMENT_SLOTS.get(slot, slot)
        if de:
            name = AUGMENT_SLOTS_DE.get(name) or GERMAN_ITEM_TYPES.get(name, name)
        merged.setdefault((tuple(effects.get("en", ())), bool(effects.get("bound"))), ([], effects))[0].append(name)
    return list(merged.values())


def _open_affinities(window, name, choose=None):
    # The pop-up module reaches the item filter's widgets; it loads on the first click.
    from poe2_affinity_ui import open_popup

    open_popup(window.app, name, choose=choose)


def _affinity_fold(window, sheet, row, button, name, tier, info, rows, text):
    """"Lesser Affinity · 1 von 19" as a closed fold; open, its affinities as round chips."""
    accent = window.theme.accent
    count = info["granted"].replace("-", "–")
    toggle = button(row(), f"{TIER_NAMES[tier]} · {count} {text('von', 'of')} {len(rows)}", lambda: flip())
    toggle.configure(fg=window.theme.text, activeforeground=window.theme.text, bd=0, relief="flat",
                     highlightthickness=0)
    fold_chevron(toggle, False, accent)
    chips = row()
    for affinity in rows:
        action = lambda ident=affinity["id"]: _open_affinities(window, name, ident)  # noqa: E731
        if sheet:
            sheet._chip(chips, short_name(affinity), window.theme.text, action)
        else:
            button(chips, short_name(affinity), action)
    padding = chips.pack_info()
    chips.pack_forget()
    toggle.affinity_chips, toggle.affinity_tier = chips, tier

    def flip():
        if chips.winfo_manager():
            chips.pack_forget()
            fold_chevron(toggle, False, accent)
        else:
            chips.pack(fill="x", padx=padding.get("padx", 0), pady=padding.get("pady", 0), after=toggle.master)
            fold_chevron(toggle, True, accent)


ELEMENTS = {"fire", "cold", "lightning", "chaos"}


def _tag_chips(tags, english, language):
    """[(label, ink)] for the kinds a gem or an affix belongs to. Only the elements keep the game's colours: with one
    for every kind nothing stood out."""
    colors = catalogue().get("affixUi", {}).get("tagColors", {})
    if isinstance(tags, str):
        shown = [tag.strip() for tag in tags.split(",") if tag.strip()]
        keys = [tag.strip().casefold() for tag in english.split(",") if tag.strip()]
        pairs = zip(shown, keys if len(keys) == len(shown) else [""] * len(shown))
    else:
        pairs = ((tag_label(tag, language), tag) for tag in tags if tag not in INTERNAL_TAGS)
    return [(label, colors.get(key) if key in ELEMENTS else None) for label, key in pairs]


REQUIREMENTS = {"str": ("Stärke", "Strength"), "dex": ("Geschick", "Dexterity"), "int": ("Intelligenz", "Intelligence")}


def _item_values(record, en, de):
    """The item's numbers as (caption, value, kind of damage or "")."""
    values = record.get("item", {})
    requirements = values.get("req", {})
    if level := requirements.get("level"):
        yield "Level" if en else "Stufe", str(level), ""
    for key, labels in REQUIREMENTS.items():
        if amount := requirements.get(key):
            yield labels[not de], str(amount), ""
    for field in ("armour", "weapon", "charm", "flask"):
        stats = values.get(field, {})
        for key, labels in ITEM_STATS.items():
            if key in stats:
                suffix = "%" if key in {"BlockChance", "CritChanceBase"} else ""
                number = str(stats[key]) if en else str(stats[key]).replace(".", ",")
                yield labels[not de], f"{number}{suffix}", ""
        for key, labels in DAMAGE_TYPES.items():
            if key + "Min" in stats and key + "Max" in stats:
                yield labels[not de], f"{stats[key + 'Min']}–{stats[key + 'Max']}", key.casefold()
    if area_level := record.get("areaLevel"):
        yield "Area level" if en else "Gebietsstufe", str(area_level), ""
    if map_tier := record.get("mapTier"):
        yield "Tier" if en else "Wegsteinstufe" if de else "Waystone Tier", str(map_tier), ""


def _item_lines(record, en, de):
    """The same numbers as lines; an attribute's amount goes before its name."""
    attributes = {labels[not de] for labels in REQUIREMENTS.values()}
    for caption, value, _kind in _item_values(record, en, de):
        yield f"{value} {caption}" if caption in attributes else f"{caption} {value}"
