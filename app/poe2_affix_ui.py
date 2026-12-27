"""Native, width-aware browser for the Buildschmiede affix database."""

from dataclasses import dataclass, field, replace
import re
import tkinter as tk
from urllib.parse import urlencode, urlsplit
import webbrowser

from poe2_affix_catalog import AffixFilters, INTERNAL_TAGS, QUICK_TAGS, options, search, tag_label
from poe2_farm_steps import whole_words
from poe2_language import pair_text
from poe2_lexicon import catalogue
from poe2_lexicon_ui import _item_lines
from poe2_overlay_controls import FlowRow
from poe2_overlay_lookup import QUERY_LIMIT, search_text
from poe2_overlay_theme_art import mix_color
from poe2_round_art import fold_chevron
from poe2_website_content import localized_text


CATALOG_URL = "https://buildschmiede.de/grundlagen/affixe-modifikatoren/"
RESULTS_PER_PAGE = 12
VARIANTS_PER_PAGE = 8
CHOICES_PER_PAGE = 14
FILTER_LABELS = {
    "category": ("Kategorie", "Category"),
    "profile": ("Attributprofil", "Attribute profile"),
    "base": ("Gegenstandsbasis", "Item base"),
    "database": ("Modifikatorliste", "Modifier list"),
    "pool": ("Modpool", "Mod pool"),
    "side": ("Modart", "Modifier type"),
    "tag": ("Tag", "Tag"),
    "sort": ("Sortierung", "Sort"),
}
ADVANCED_FILTERS = ("database", "pool", "side", "tag", "sort")
CATEGORY_SECTIONS = (
    (("Rüstung & Nebenhand", "Armour & off-hand"),
     ("boots", "body", "helmet", "gloves", "shield", "buckler", "focus", "quiver", "armour", "offhand", "equipment")),
    (("Einhandwaffen", "One-handed weapons"),
     ("onehand-axe", "onehand-sword", "onehand-mace", "dagger", "claw", "wand", "sceptre", "spear", "flail", "onehand")),
    (("Zweihandwaffen", "Two-handed weapons"),
     ("twohand-axe", "twohand-sword", "twohand-mace", "bow", "crossbow", "staff", "warstaff", "talisman", "traptool", "twohand")),
    (("Schmuck & Zubehör", "Jewellery & accessories"),
     ("belt", "amulet", "ring", "charms", "jewels", "coins", "life-flasks", "mana-flasks", "jewellery", "flasks")),
    (("Endgame & Mechaniken", "Endgame & mechanics"),
     ("waystones", "tablets", "relics", "corruption", "strongboxes", "shrines", "burning-monolith", "trial-sekhemas", "trial-chaos")),
    (("Liga-Mechaniken", "League mechanics"),
     ("aldur", "temple", "essence", "azmeri", "rogue-exile", "abyss", "breach", "ritual", "delirium", "expedition", "league")),
)
COLOR = re.compile(r"#[0-9a-f]{6}", re.IGNORECASE)


@dataclass
class AffixBrowser:
    filters: AffixFilters = field(default_factory=AffixFilters)
    show_advanced: bool = False
    page: int = 0
    picker: str = ""
    picker_query: str = ""
    picker_page: int = 0
    picker_group: int | None = None
    picker_all: bool = False
    current: str = ""
    variant_page: int = 0

    def set_filters(self, **changes):
        self.filters = replace(self.filters, **changes)
        self.page = self.variant_page = self.picker_page = 0
        self.current = self.picker = self.picker_query = ""
        self.picker_group = None
        self.picker_all = False


def render_affix_tool(window, parent):
    _AffixView(window, parent).draw()


def render_affix_tip(window, parent, key):
    view = _AffixView(window, parent)
    drawers = {"itemGuide": view.draw_item_guide, "affixGuide": view.draw_guide,
               "weightGuide": view.draw_weight_guide}
    drawers[key](view.root)


class _AffixView:
    def __init__(self, window, parent):
        self.window = window
        self.state = window.affix_browser
        self.language = window.app.language
        self.en = self.language == "en"
        self.catalog = catalogue()
        self.style = self.catalog.get("affixUi", {})
        self.theme = window.theme
        self.px = window.layout.px
        self.surface = parent.cget("background")
        self.root = tk.Frame(parent, bg=self.surface)
        self.root.pack(fill="x")
        # The player's own font, as on every other page (Fabi, 22.12.2026).
        self.body_font = window.ui_font(10)
        self.small_font = window.ui_font(9)
        self.button_font = window.ui_font(10, "bold")
        self.heading_font = window.ui_font(11, "bold")
        self.tag_font = window.ui_font(9, "bold")
        self.memo_filters = None
        self.available = {}
        self.results = None

    def text(self, german, english):
        return pair_text(german, english, self.language)

    def localized(self, value):
        if isinstance(value, list):
            return value[{"hybrid": 0, "de": 1, "en": 2}[self.language]]
        return localized_text(value, self.language) if isinstance(value, dict) else (value or "")

    def label(self, parent, value, *, tone="text", small=False, colors=None, color=None):
        if value:
            font = self.heading_font if tone == "gold" else self.small_font if small else self.body_font
            self.window.pack_message(parent, value, font=font, tone=tone, manual_colors=colors, body_color=color)

    def row(self, parent, *, distribute=False):
        row = FlowRow(parent, bg=parent.cget("background"), gap=self.px(4), distribute=distribute)
        row.pack(fill="x", padx=self.px(4), pady=(0, self.px(4)))
        return row

    def button(self, parent, value, action, *, active=False, color=None, quiet=False):
        """quiet is a choice among others: grey, so that only the chosen one is blue."""
        button = self.window.small_button(parent, value, action)
        button.configure(font=self.button_font)
        if quiet:
            button.configure(**self.window.quiet_colors())
        if active:
            fill = self.theme.active
            button.configure(bg=fill, fg=self.theme.text, activebackground=mix_color(fill, self.theme.text, .1),
                             highlightbackground=fill)
        elif color:
            button.configure(fg=color, activeforeground=color)
        return button

    def wide_button(self, parent, value, action, *, active=False):
        button = self.button(parent, value, action, active=active, quiet=True)
        button.configure(anchor="w", justify="left", padx=self.px(11), pady=self.px(5))
        self.wrap_button(button)
        button.pack(fill="x", padx=self.px(4), pady=(0, self.px(3)))
        return button

    def wrap_button(self, button):
        said = str(button.cget("text"))

        def fit(event):
            width = max(1, event.width - self.px(26))
            if button.winfo_pixels(button.cget("wraplength")) != width:
                button.configure(wraplength=width, text=whole_words(button, button.cget("font"), said, width))

        button.bind("<Configure>", fit)

    def tiles(self, parent, choices):
        grid = tk.Frame(parent, bg=self.surface)
        grid.pack(fill="x", padx=self.px(4), pady=(0, self.px(5)))
        grid.columnconfigure((0, 1), weight=1, uniform="affix")
        entries = tuple(choices)
        for index, (value, action, active) in enumerate(entries):
            row, column = divmod(index, 2)
            button = self.button(grid, value, action, active=active, quiet=True)
            button.configure(width=1, anchor="w", justify="left", padx=self.px(11), pady=self.px(6))
            self.wrap_button(button)
            button.grid(row=row, column=column, columnspan=2 if len(entries) == 1 else 1, sticky="nsew",
                        padx=(0, self.px(4)) if column == 0 and len(entries) > 1 else 0,
                        pady=(self.px(4) if row else 0, 0))

    def link(self, row, text, url):
        if url and urlsplit(url).scheme == "https":
            self.button(row, text, lambda: webbrowser.open(url), color=self.theme.accent)

    def disclosure(self, parent, title, render, *, expanded=False, changed=None):
        body = tk.Frame(parent, bg=self.surface)

        def toggle():
            if changed:
                changed()
                return
            if body.winfo_manager():
                body.pack_forget()
                fold_chevron(control, False, self.theme.accent)
            else:
                show()
                fold_chevron(control, True, self.theme.accent)
            self.window._schedule_targets()

        def show():
            if not body.winfo_children():
                render(body)
            body.pack(fill="x", after=control, padx=self.px(4), pady=(0, self.px(4)))

        control = self.wide_button(parent, title, toggle)
        fold_chevron(control, expanded, self.theme.accent)
        if expanded:
            show()

    def draw(self):
        for control in self.root.winfo_children():
            control.destroy()
        if self.state.filters != self.memo_filters:
            self.available = options(self.state.filters, self.language)
            self.memo_filters = self.state.filters
            self.results = None
        title = self.text("PoE 2 Affix-Datenbank", "PoE 2 affix database")
        from poe2_tools import tool_band

        tool_band(self.window, self.root, "affixes", title)
        if self.state.picker:
            self.draw_picker(self.available)
        else:
            self.draw_navigation()
            self.draw_filters(self.available)
            self.draw_results()
        self.window._schedule_targets()

    def draw_navigation(self):
        current = self.state.filters
        search_label = (self.text("Affix oder Wert suchen", "Search affixes or stats") if current.view == "affixes"
                        else self.text("Gegenstand suchen", "Search items"))
        self.window.inline_search(self.root, search_label, current.query,
                                  lambda value: self.set_filters(query=value[:QUERY_LIMIT]), compact=True)
        self.tiles(self.root, ((label, lambda view=view: self.set_view(view), current.view == view)
                              for view, label in (("affixes", self.text("Affixe", "Affixes")),
                                                  ("items", self.text("Gegenstände", "Items")))))

    def toggle(self, key):
        setattr(self.state, key, not getattr(self.state, key))
        self.draw()

    def prompt(self, title, initial, apply, *, validate=None):
        self.window._open_input_dialog(title, initial, apply, self.text("Übernehmen", "Apply"), validate=validate)

    def set_filters(self, **changes):
        self.state.set_filters(**changes)
        self.draw()
        self.scroll_top()

    def set_view(self, view):
        if view != self.state.filters.view:
            self.set_filters(**vars(AffixFilters(view=view)))

    def scroll_top(self):
        if canvas := getattr(self.window, "route_canvas", None):
            canvas.yview_moveto(0)

    def draw_filters(self, available):
        current = self.state.filters
        affixes = current.view == "affixes"
        primary = ["category"]
        if affixes:
            primary.append("base")
        elif available.get("profile") or current.profile:
            primary.append("profile")
        self.tiles(self.root, (self.filter_choice(key, available) for key in primary))

        keys = list(ADVANCED_FILTERS if affixes else ("tag", "sort"))
        if affixes and (available.get("profile") or current.profile):
            keys.insert(0, "profile")
        count = sum(bool(getattr(current, key)) for key in (*keys, "min_level", "max_level"))
        filters = self.text("Weitere Filter", "More filters")
        if count:
            filters += f" ({count})"
        filters += " ▴" if self.state.show_advanced else " ▾"
        self.tiles(self.root, (
            (filters, lambda: self.toggle("show_advanced"), False),
            (self.text("Eingaben löschen", "Reset inputs"), self.reset, False),
        ))
        if self.state.show_advanced:
            levels = ((self.level_choice("min_level", self.text("Min. Gegenstandsstufe", "Min. item level")),
                       self.level_choice("max_level", self.text("Max. Gegenstandsstufe", "Max. item level")))
                      if affixes else ())
            self.tiles(self.root, (*levels, *(self.filter_choice(key, available) for key in keys)))

    def level_choice(self, key, label):
        number = getattr(self.state.filters, key)
        caption = f"{label} · {number}" if number else label

        def edit_level():
            self.prompt(label, str(number or ""), lambda value: self.set_filters(**{key: int(value or 0)}),
                        validate=lambda value: not value or value.isascii() and value.isdecimal() and len(value) <= 3)

        return caption, edit_level, bool(number)

    def reset(self):
        current = self.state.filters
        self.state.show_advanced = False
        self.set_filters(**vars(AffixFilters(view=current.view)))

    def filter_choice(self, key, available):
        current = getattr(self.state.filters, key)
        values = dict(available.get(key, ()))
        title = self.text(*FILTER_LABELS[key])
        caption = f"{title} · {values.get(current, current)}" if current else f"{title} ▾"
        return caption, lambda: self.select_picker(key), bool(current)

    def select_picker(self, key):
        self.state.picker = key
        self.state.picker_query = ""
        self.state.picker_page = 0
        self.state.picker_group = None
        self.state.picker_all = False
        self.draw()
        self.scroll_top()

    def draw_picker(self, available):
        key = self.state.picker
        title = self.text(*FILTER_LABELS[key])
        category = key == "category"
        group = self.state.picker_group
        groups = self.category_groups(available.get(key, ())) if category else ()
        current = getattr(self.state.filters, key)
        values = [(value, label) for value, label in available.get(key, ()) if value]
        self.window.inline_search(self.root, self.text(f"{title} suchen", f"Find {title.lower()}"),
                                  self.state.picker_query, self.picker_query, compact=True)
        self.tiles(self.root, (
            (self.text("‹ Kategorien" if category and group is not None else "‹ Filter",
                       "‹ Categories" if category and group is not None else "‹ Filters"),
             lambda: self.select_picker("category" if category and group is not None else ""), False),
            (self.text("Ohne Filter", "Clear filter"), lambda: self.choose(key, ""), not current),
        ))
        words = search_text(self.state.picker_query).split()
        if words:
            aliases = self.style.get("categoryAliases", {}) if category else {}
            if group is not None:
                values = list(groups[group][1])
            values = [(value, label) for value, label in values if all(
                word in search_text(" ".join((value, label, *aliases.get(value, ())))) for word in words
            )]
        elif category and group is None:
            self.tiles(self.root, ((self.text(*heading), lambda index=index: self.select_category_group(index),
                                   any(value == current for value, _ in choices))
                                  for index, (heading, choices) in enumerate(groups) if choices))
            return
        elif group is not None:
            heading, values = groups[group]
            self.label(self.root, self.text(*heading), tone="gold")
        elif len(values) > CHOICES_PER_PAGE and not self.state.picker_all:
            if key == "tag":
                quick = dict(values)
                self.tags(self.root, (tag for tag in self.style.get("quickTags", QUICK_TAGS)[:6] if tag in quick))
            self.wide_button(self.root, self.text("Alle Optionen anzeigen", "Show all options"), self.show_picker_options)
            return
        if not values:
            self.label(self.root, self.text("Keine passende Auswahl", "No matching options"), tone="muted")
            return
        page = self.pager(self.root, self.state.picker_page, len(values), CHOICES_PER_PAGE,
                          lambda value: self.go("picker_page", value))
        self.tiles(self.root, ((label, lambda value=value: self.choose(key, value), value == current)
                              for value, label in values[page * CHOICES_PER_PAGE:(page + 1) * CHOICES_PER_PAGE]))

    @staticmethod
    def category_groups(values):
        ids = {key for _, keys in CATEGORY_SECTIONS for key in keys}
        groups = tuple((heading, tuple(pair for pair in values if pair[0] in keys)) for heading, keys in CATEGORY_SECTIONS)
        return (*groups, (("Weitere Kategorien", "More categories"), tuple(pair for pair in values if pair[0] not in ids)))

    def select_category_group(self, index):
        self.state.picker_group = index
        self.go("picker_page", 0)
        self.scroll_top()

    def show_picker_options(self):
        self.state.picker_all = True
        self.go("picker_page", 0)

    def picker_query(self, value):
        self.state.picker_query = value[:QUERY_LIMIT]
        self.go("picker_page", 0)

    def choose(self, key, value):
        reset = {"category": ("profile", "base", "database"), "profile": ("base", "database"),
                 "base": ("database",), "database": ("base",)}
        updates = dict.fromkeys(reset.get(key, ()), "")
        updates[key] = value
        self.set_filters(**updates)

    def go(self, field_name, page):
        setattr(self.state, field_name, page)
        if field_name == "page":
            self.state.current = ""
            self.state.variant_page = 0
        self.draw()
        if field_name == "page":
            self.scroll_top()

    def pager(self, parent, page, total, size, change):
        page = max(0, min(page, (total - 1) // size))
        first = page * size
        row = self.row(parent)
        tk.Label(row, text=f"{first + 1}–{min(first + size, total)} / {total}",
                 bg=row.cget("background"), fg="#c2c4c6", font=self.small_font,
                 padx=self.px(4), pady=self.px(4))
        if total > size:
            if page:
                self.button(row, self.text("Zurück", "Previous"), lambda: change(page - 1))
            if first + size < total:
                self.button(row, self.text("Weiter", "Next"), lambda: change(page + 1))
        return page

    def draw_guide(self, body):
        guide = self.catalog.get("affixGuide", {})
        self.label(body, self.localized(guide.get("summary")))
        for section in guide.get("sections", ()):
            self.label(body, self.localized(section.get("title")), tone="gold")
            for line in section.get("lines", ()):
                self.label(body, self.localized(line.get("text")))
        sources = self.row(body)
        for source in guide.get("sources", ()):
            self.link(sources, self.localized(source.get("label")), source.get("url"))
        self.link(sources, self.text("Im Web", "On the web"), CATALOG_URL + "?" + urlencode({"sprache": self.language}))

    def draw_item_guide(self, body):
        if not (guide := self.style.get("itemGuide")):
            return
        self.label(body, self.localized(guide["intro"]))
        video = f'https://www.youtube.com/watch?v={guide["video"]}'
        for index, (title, detail) in enumerate(zip(guide["facts"][::2], guide["facts"][1::2])):
            moment = guide["factTimes"][index]
            self.link(self.row(body), self.localized(title), f"{video}&t={moment}s")
            self.label(body, self.localized(detail))
        for section in guide["sections"]:
            self.link(self.row(body), self.localized(section["title"]), f'{video}&t={section["time"]}s')
            self.label(body, self.localized(section["body"]))
        for level, en, de in guide["rolls"]:
            self.label(body, f"iLvl {level} · {de if self.language == 'de' else en}")
        sources = self.row(body)
        self.link(sources, self.text("Video ansehen", "Watch the video"), video)
        for url in guide["sources"]:
            self.link(sources, self.source_name(url), url)

    def draw_weight_guide(self, body):
        if not (guide := self.style.get("weightGuide")):
            return
        self.label(body, self.localized(guide["text"]))
        self.link(self.row(body), "PoE2DB", self.localized(guide["url"]))

    def draw_results(self):
        current = self.state.filters
        if current == AffixFilters(view=current.view, sort=current.sort):
            self.window.notice_card(self.root, self.text("Suche nach einem Namen oder wähle einen Filter.",
                                                         "Search for a name or choose a filter."))
            return
        if self.results is None:
            self.results = search(current, self.language)
        if not self.results:
            self.label(self.root, self.text("Keine Treffer", "No results"), tone="muted")
            return
        page = self.pager(self.root, self.state.page, len(self.results), RESULTS_PER_PAGE,
                          lambda value: self.go("page", value))
        items = current.view == "items"
        for result in self.results[page * RESULTS_PER_PAGE:(page + 1) * RESULTS_PER_PAGE]:
            ident = result["id"]
            caption = result["title"]
            if not items:
                caption += "\n" + self.family_summary(result)
            self.disclosure(self.root, caption, lambda body, result=result: self.draw_item(body, result) if items
                            else self.draw_family(body, result), expanded=self.state.current == ident,
                            changed=lambda ident=ident: self.select_result(ident))

    def family_summary(self, family):
        level = family.get("max_level") or "—"
        weight = family.get("weight")
        total = self.text("Gewichtssumme", "Total weight")
        if weight is None:
            weight = "—"
        elif family.get("partial_weight"):
            weight = f"≥{weight}"
        group = family.get("section", "")
        return " · ".join(filter(None, (group, f'{len(family["variants"])} {self.text("Varianten", "variants")}',
                                        f"iLvl {level}", f"{total} {weight}")))

    def select_result(self, ident):
        self.state.current = "" if self.state.current == ident else ident
        self.state.variant_page = 0
        self.draw()

    def color(self, tag):
        value = self.style.get("tagColors", {}).get(tag) or self.style.get("defaultTagColor")
        return value if isinstance(value, str) and COLOR.fullmatch(value) else None

    def tag_title(self, tag):
        return tag_label(tag, self.language)

    def pick_tag(self, tag):
        self.set_filters(tag="" if self.state.filters.tag == tag else tag)

    def tags(self, body, tags):
        tags = tuple(dict.fromkeys(tag for tag in tags if tag not in INTERNAL_TAGS))
        if tags:
            row = self.row(body)
            for tag in tags:
                current = self.state.filters.tag == tag
                button = self.button(row, self.tag_title(tag), lambda tag=tag: self.pick_tag(tag),
                                     active=current, color=self.color(tag))
                button.configure(font=self.tag_font)

    def draw_family(self, body, family):
        variants = family["variants"]
        page = self.pager(body, self.state.variant_page, len(variants), VARIANTS_PER_PAGE,
                          lambda value: self.go("variant_page", value))
        for variant in variants[page * VARIANTS_PER_PAGE:(page + 1) * VARIANTS_PER_PAGE]:
            tier = str(variant.get("tier") or "")
            tier = (tier if tier.startswith("T") else f"T{tier}") if tier else "—"
            weight = variant.get("weight")
            if weight is None:
                weight = self.text("Garantiert", "Guaranteed") if variant.get("guaranteed") else "—"
            weight_label = self.text("Rollgewicht", "Roll weight")
            title = f'{tier} · iLvl {variant.get("level") or "—"} · {weight_label} {weight}'
            self.label(body, title, tone="gold")
            self.label(body, variant.get("name"), tone="muted", small=True)
            if profiles := variant.get("profiles"):
                self.label(body, " · ".join(label for label, _ in profiles), tone="muted", small=True)
            tags = variant.get("tags", ())
            colors = {self.tag_title(tag): color for tag in tags if (color := self.color(tag))}
            for line in variant.get("stats", ()):
                self.label(body, line, colors=colors)
            self.tags(body, tags)
            self.disclosure(body, self.text("Regeln", "Rules"), lambda rules, variant=variant: self.draw_rules(rules, variant))

    def draw_rules(self, body, variant):
        def rule_text(rule):
            tag, weight = rule
            eligible = self.text("rollbar", "eligible") if weight > 0 else self.text("ausgeschlossen", "excluded")
            return f"{tag} · {eligible}"

        if rule := variant.get("matching_rule"):
            self.label(body, rule_text(rule), small=True)
        if rules := variant.get("weights"):
            for rule in rules:
                self.label(body, rule_text(rule), small=True)
        else:
            if bases := variant.get("bases"):
                self.label(body, " · ".join(bases), small=True)
            if excluded := variant.get("excluded"):
                title = self.text("Ausgeschlossen", "Excluded")
                self.label(body, f"{title} · " + " · ".join(excluded), small=True)
        self.label(body, variant.get("condition"), small=True)
        self.label(body, variant["id"], tone="muted", small=True)
        if profiles := variant.get("profiles"):
            sources = self.row(body)
            for label, url in profiles:
                if url:
                    self.link(sources, label, url)
        elif source := variant.get("source"):
            self.link(self.row(body), self.source_name(source), source)

    def draw_item(self, body, result):
        item = result["item"]
        kind = item.get("kind")
        item_type = item.get("item", {}).get("type") or item.get("type", "")
        label = {"unique": self.text("Einzigartig", "Unique"), "currency": self.text("Währung", "Currency"),
                 "waystone": self.text("Wegstein", "Waystone"), "tablet": self.text("Tafel", "Tablet")}.get(kind, item_type)
        self.label(body, " · ".join(filter(None, (label, item.get("base")))), tone="muted", small=True)
        self.label(body, " · ".join(_item_lines(item, self.en, self.language == "de")), small=True)
        self.label(body, item.get("item", {}).get("implicit"))
        self.label(body, self.localized(item.get("description")))
        for line in item.get("stats", ()):
            self.label(body, line)
        if variants := item.get("variants"):
            self.label(body, self.text("Varianten", "Variants") + " · " + " · ".join(variants))
        self.tags(body, item.get("tags", ()))
        source = (item.get("sourceDe") if self.language == "de" else None) or item.get("source")
        base = item.get("base") or item.get("modBase") if kind else item.get("name")
        category = {"waystone": "waystones", "tablet": "tablets"}.get(kind, "")
        if source or base or category:
            actions = self.row(body)
            if source:
                self.link(actions, self.source_name(source), source)
            if base or category:
                label = self.text("Affixe dieser Basis", "Affixes for this base") if base else self.text(
                    "Modifikatoren der Kategorie", "Modifiers for this category")
                self.button(actions, label, lambda: self.set_filters(**{
                    **vars(AffixFilters()), "base": base or "", "category": category,
                }))

    @staticmethod
    def source_name(url):
        return "PoE2Wiki" if "poe2wiki.net" in url else "PoE2DB"
