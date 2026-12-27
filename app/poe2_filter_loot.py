"""Tab "Beute anklicken" of the item filter window (Fabi's choice A, 22.12.2026): the loot large, and beside it what the
clicked drop shall look like. The same surface builds the player's own filter and adjusts the FilterBlade one
(drafts v1 and v1b): everything goes through poe2_filter_state, "Tab A, the same in both modes".

The right side shows the chosen drop (levels, "Gilt für", "Dazu", the player's changes below) or, without one, a field
that brings any item into the loot: a map hardly ever drops a Mirror. `LootTab.fetch(base, rarity)` does that for other
pages, too. `find_items`, `sample_item` and `scopes` need no window.

A click counts at once: the chosen drop takes its new look before the filter is built, the build then says the same or
why not (FilterState.overruled). "Gilt für" says whom a change is about. The change just made on a drop moves with it;
an older rule for many stays when the player turns to a single base, so "Amulets weg, but not this one" is two clicks.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
import logging
import re

from poe2_atlas_looks import fit, linespace, measure, wrap_lines
from poe2_build_import_interface_controls import photo, switch_grid
from poe2_filter_ground import STONE, FilterTab, beam, draw_label, label_size
from poe2_filter_state import (LEVEL_NAMES, PLACE_NAMES, STAYS, base_words, class_words, drop_art, item_art,
                               sample_base, words)
from poe2_hud_icons import hud_icon
from poe2_item_filter import ItemFacts, base_info, bases_of_class, defence_kind
from poe2_item_filter_build import (CURRENCY_CLASSES, DROPS, FLASK_CLASSES, GOLD, LEVELS, SCOPES, UNCUT, ItemRule,
                                    is_divine, judge, look_level, rule_hits, rules_in_order, unique_bases)
from poe2_item_filter_rules import GEAR_CLASSES, GEAR_RARITIES, class_of_base, rule_bases
from poe2_item_filter_search import FILLER, bases_of, classes_of
from poe2_market import format_price
from poe2_mod_icons import sign_icon
from poe2_money import DIVINE, EXALTED, money_word
from poe2_overlay_controls import watch
from poe2_overlay_theme_art import mix_color
from poe2_settings_catalog import fold
from poe2_sheet import Panel, SearchField

TEXT = {
    "hidden": ("{count} ausgeblendet", "{count} ausgeblendet", "{count} hidden"),
    "new_loot": ("Neue Beute", "Neue Beute", "New loot"),
    "fetch": ("Item holen", "Item holen", "Fetch an item"),
    "pick": ("Klick links ein Item an", "Klick links ein Item an", "Click an item on the left"),
    "find": ("Item in die Beute holen", "Item in die Beute holen", "Bring an item into the loot"),
    "nothing": ("Nichts gefunden", "Nichts gefunden", "Nothing found"),
    "seldom": ("Fällt selten", "Fällt selten", "Seldom drops"),
    "how": ("Wie soll es liegen?", "Wie soll es liegen?", "How should it look?"),
    "reset": ("Zurücksetzen", "Zurücksetzen", "Reset"),
    "about": ("Gilt für", "Gilt für", "Applies to"),
    "kept": ("Beste bleiben: {names}", "Top-Bases bleiben: {names}", "Top bases stay: {names}"),
    "extras": ("Dazu", "Dazu", "Extras"),
    "changes": ("Deine Änderungen", "Deine Änderungen", "Your changes"),
    "more": ("+ {count} weitere", "+ {count} weitere", "+ {count} more"),
    "only": ("Nur {name}", "Nur {name}", "Only {name}"),
    "every": ("Alle {name}", "Alle {name}", "All {name}"),
    "every_unique": ("Alle einzigartigen {name}", "Alle Unique {name}", "All unique {name}"),
    "each": ("Jede {name}", "Alle {name}", "All {name}"),  # the client's German gem classes are singular
    "class": ("Klasse {name}", "Klasse {name}", "Class {name}"),
    "gold": ("Alles Gold", "Alles Gold", "All Gold"),
    "unidentified": ("Nicht identifiziert", "unidentified", "unidentified"),
    "up_to": ("bis {price}", "bis {price}", "up to {price}"),
    "blade": ("FilterBlade", "FilterBlade", "FilterBlade"),  # at the level it gives by itself
    "blade_first": ("FilterBlade geht vor", "FilterBlade geht vor", "FilterBlade comes first"),
    "divine": ("Genau so wie bei FilterBlade. Kein Farbstil und keine Regel ändert ihn.",
               "Genau so wie bei FilterBlade. Kein Farbstil und keine Regel ändert ihn.",
               "Exactly as in FilterBlade. No colour style and no rule changes it."),
}
RARITY_NAMES = {"Normal": ("Normal", "Normal", "Normal"), "Magic": ("Magisch", "Magic", "Magic"),
                "Rare": ("Selten", "Rare", "Rare"), "Unique": ("Einzigartig", "Unique", "Unique")}
EVERY_RARITY = {"Normal": ("Alle Normalen", "Alle Normal Items", "All normal items"),
                "Magic": ("Alle Magischen", "Alle Magic Items", "All magic items"),
                "Rare": ("Alle Seltenen", "Alle Rares", "All rares")}
EXTRA_NAMES = {"sound": ("Ton", "Ton", "Sound"), "beam": ("Strahl", "Strahl", "Beam"),
               "minimap": ("Minimap", "Minimap", "Minimap")}
# What a map seldom drops, to try a filter on: (base, rarity).
SELDOM = (("Mirror of Kalandra", ""), ("Hinekora's Lock", ""), ("Perfect Exalted Orb", ""), ("Fracturing Orb", ""),
          ("Omen of Light", ""))
UNCUT_CLASSES = tuple(f"{base}s" for base in UNCUT)
LYING = {*GEAR_CLASSES, *DROPS, *FLASK_CLASSES, *UNCUT_CLASSES, "Jewels", "Waystones", "Relics"}  # what may be fetched
WITH_RARITY = {*GEAR_CLASSES, *FLASK_CLASSES, "Jewels", "Waystones", "Relics", "Tablet"}
SINGULAR = {"de": {"Bucklers", "Augment", "Tablet"}, "hybrid": {"Augment", "Tablet"},  # class names of one
            "en": {"Augment", "Omen", "Tablet"}}
FETCHED = 4  # fetched items that lie there together
FOUND = 20  # hits of the field
FEW_CHANGES = 3  # below a chosen drop; without one all of them show
PAUSE = 120  # ms after the last key
TILE, STACKED = 62, 78  # height of a level, and with the label below its word
# Letters of a level's label beside the ones on the ground: at most, at least beside its word, at least below it.
SHARE, LEAST, SMALLEST = .84, .64, .46
SIGN, ON, OFF, KNOB = "#d9dce0", "#3d6288", "#3a4047", "#f0ede7"


# ---------------------------------------------------------------------------------------------- without a window


@dataclass(frozen=True)
class Found:
    """An item the field offers."""
    title: str
    base: str
    rarity: str = ""
    detail: str = ""  # the base below a unique's own name
    art: str = ""  # English name of its picture


def sample_item(base, rarity="", area=82, tier=5):
    """An item as it drops in an area of this level: gear rare and unidentified, everything else as it always is."""
    klass, facts = class_of_base(base), {"item_level": area, "resolved": True}
    gem = re.fullmatch(r"(.+) \(Level (\d+)\)", base) if klass in UNCUT_CLASSES else None
    if gem or base in UNCUT:
        base, level = (gem[1], int(gem[2])) if gem else (base, 19)
        klass, rarity = f"{base}s", "Gem"
        facts["gem_level"] = level
    elif klass == "Waystones":
        number = re.search(r"\d+", base)
        rarity, facts["waystone_tier"] = rarity or "Normal", int(number[0]) if number else None
    elif rarity == "Unique":
        facts["identified"] = False
    elif klass in GEAR_CLASSES:
        rarity = rarity or "Rare"
        facts.update({} if rarity == "Normal" else {"identified": False, "unid_tier": tier})
    elif klass in WITH_RARITY:
        rarity = rarity or ("Rare" if klass == "Jewels" else "Magic")
        facts["identified"] = rarity == "Normal"
    else:
        rarity = "Currency" if klass in CURRENCY_CLASSES else "Normal"
    return ItemFacts(item_class=klass, base=base, rarity=rarity, **facts)


def alike(first, second):
    """The same item for the loot, whatever its tier or stack."""
    return (first.base, first.rarity, first.gem_level) == (second.base, second.rarity, second.gem_level)


@lru_cache(maxsize=1)
def _uniques():
    """[(English name, German name, base, their folded words)] of the Runbook's gear data."""
    from poe2_build_items import _gear_data

    data = _gear_data()
    return [(name, data["deNames"].get(name, name), row["base"],
             tuple(fold(text).split() for text in {name, data["deNames"].get(name, name)}))
            for name, row in data["uniques"].items() if class_of_base(row.get("base", "")) in LYING]


def find_items(query, language="de", limit=FOUND):
    """What the words name, by its English or German name: bases, uniques, else the best bases of an item class."""
    folded, german = fold(query), language == "de"
    numbers, found = set(re.findall(r"\d+", folded)), []

    def add(title, base, rarity="", **more):
        if class_of_base(base) in LYING and not base.startswith(("Runeforged", "Runemastered")) \
                and all((old.title, old.rarity) != (title, rarity) for old in found):
            found.append(Found(title, base, rarity, **{"art": base, **more}))

    def add_base(base):
        klass = class_of_base(base)
        add(base_words(base, language), base, "Rare" if klass in GEAR_CLASSES or klass == "Jewels" else "")
        if base in unique_bases().values():
            add(base_words(base, language), base, "Unique")

    for base, _score in bases_of(folded, 120):
        if numbers <= set(re.findall(r"\d+", base)):
            add_base(base)
    typed = [word for word in folded.split() if len(word) >= 3 and word not in FILLER]
    for name, german_name, base, names in _uniques() if typed else ():
        if any(all(any(part.startswith(word) for part in parts) for word in typed) for parts in names):
            add(german_name if german else name, base, "Unique", detail=base_words(base, language), art=name)
    if not found:
        for klass in classes_of(folded)[0]:
            bases = [base for base in bases_of_class(klass) if not base.startswith("Rune")]
            for base in sorted(bases, key=lambda base: -(base_info(base)[2] or 0))[:6]:
                add_base(base)
    # What the Runbook has no picture of hardly drops any more: behind everything else.
    return sorted(found, key=lambda hit: (fold(hit.title) != folded, not item_art(hit.art)))[:limit]


def scopes(item, language="de"):
    """[(scope, words)] whom a change of this item may be about: only what makes sense for it. All currency at once
    does not, and a gem or gold has no smaller group than itself."""
    def text(key, name=""):
        return words(TEXT[key], language).format(name=name)

    klass, unique = item.item_class, item.rarity == "Unique"
    name = class_words(klass, language)
    if item.base == GOLD:
        return [("base", text("gold"))]
    if item.base in UNCUT:
        return [("base", text("each", name))]
    found = [("base", text("only", base_words(item.base, language)))]
    if klass != "Stackable Currency" and len(bases_of_class(klass)) > 1:
        single = klass in SINGULAR[language]
        found.append(("class", text("class" if single else "every_unique" if unique else "every", name)))
    if klass in GEAR_CLASSES and item.rarity in GEAR_RARITIES:
        found.append(("rarity", words(EVERY_RARITY[item.rarity], language)))
    return found


def rule_scope(rule):
    """Whom a rule is about: the plan's says it itself, one over FilterBlade by what it names."""
    if isinstance(rule, ItemRule):
        return rule.scope
    return "base" if rule.bases else "rarity" if set(rule.classes) >= set(GEAR_CLASSES) else "class"


def layer_hits(rule, item):
    """True when a rule over the FilterBlade filter is about this item."""
    bases = rule_bases(rule)
    return (rule.enabled and bases is not None and (not bases or item.base in bases)
            and (not rule.classes or item.item_class in rule.classes)
            and (not rule.rarities or item.rarity in rule.rarities)
            and (not rule.defence or defence_kind(item.base) == rule.defence)
            and (not (rule.min_tier or rule.max_tier)
                 or (rule.min_tier or 1) <= (item.unid_tier or 0) <= (rule.max_tier or 5))
            and item.stack_size >= (rule.min_stack or 0) and (item.item_level or 0) >= (rule.min_item_level or 0))


def spared(rule, item, scope):
    """A rule over the FilterBlade filter without this item, its class or its rarity; None when nothing is left."""
    if scope == "rarity":
        left = tuple(rarity for rarity in rule.rarities if rarity != item.rarity)
        return replace(rule, rarities=left) if left else None
    if rule.bases:
        left = tuple(base for base in rule.bases if base != item.base
                     and (scope == "base" or class_of_base(base) != item.item_class))
        return replace(rule, bases=left) if left else None
    if scope == "class":
        left = tuple(klass for klass in rule.classes if klass != item.item_class)
        return replace(rule, classes=left) if left else None
    return replace(rule, exceptions=(*rule.exceptions, item.base))


# ---------------------------------------------------------------------------------------------- the tab


class LootTab(FilterTab):
    def build(self):
        px, colors = self.owner.px, self.owner.palette
        self.fetched = {"build": [], "adjust": []}  # (base, rarity, tier) the player brought into the loot
        self.kept = {}  # mode: the chosen item, found again after each build
        self.scope = ""  # whom the next change is about, once the player said so
        self.made = ""  # id of the rule made since the drop was chosen: it moves with "Gilt für"
        self.holding = False  # a change is under way: drawn once, at its end
        self.query, self.job, self.found, self.images = "", None, [], {}
        self.frame.rowconfigure(0, weight=1)
        self.frame.columnconfigure(0, weight=990, uniform="half")
        self.frame.columnconfigure(1, weight=442, uniform="half")
        self.loot = self.ground(head=self.head, on_pick=self.pick)
        self.loot.grid(row=0, column=0, sticky="nsew", padx=(0, px(14)))
        self.side = Panel(self.frame, self.owner, self.content)
        self.side.grid(row=0, column=1, sticky="nsew")
        self.panels.append(self.side)
        self.build_finder(colors)

    def build_finder(self, colors):
        """The field above the right side while no drop is chosen."""
        field = self.field = SearchField(self.side.body, self.owner.looks, self.w(TEXT["find"]), ground=colors.card,
                                         on_clear=self.clear_search)
        watch(field, field.query, lambda *_: self.search_later())
        field.bind("<Escape>", lambda _event: self.clear_search(), add="+")
        field.bind("<Return>", lambda _event: self.take_first(), add="+")
        field.bind("<Destroy>", lambda _event: self.stop_search(), add="+")

    # What lies there --------------------------------------------------------------------------------------------

    def head(self):
        state, language = self.state, self.owner.language
        # Only what lies on this ground: a small window has no room for every drop.
        hidden = sum(not self.loot.drops[index].shown for index in self.loot.places)
        shown = ("campaign", "early", "late") + (("currency",) if state.place == "currency" else ())
        places = [(key, words(PLACE_NAMES[key], language)) for key in shown]
        return ({"segments": places, "chosen": state.place, "command": state.set_place},
                {"text": self.w(TEXT["hidden"], count=hidden), "sign": "eye_off", "side": "right"} if hidden else None,
                {"text": self.w(TEXT["fetch"]), "sign": "lookup", "side": "right", "command": self.open_finder},
                {"text": self.w(TEXT["new_loot"]), "sign": "refresh", "side": "right", "command": self.new_loot})

    def judged(self, item):
        built = self.state.built
        return built.judge(item) if hasattr(built, "judge") else judge(built, item)

    def samples(self):
        """The fetched items as they drop where the loot lies."""
        area = self.state.built.settings.area_level
        return [sample_item(base, rarity, area, tier) for base, rarity, tier in self.fetched[self.state.mode]]

    def gather(self):
        """Lay the fetched items into the state's loot, and find the chosen drop again: a build brings only its own
        sample."""
        state, result = self.state, self.state.result
        if result is None or result.built is None:
            return
        for item in self.samples():
            if not any(alike(drop.item, item) for drop in result.drops):
                result.drops = (*result.drops, self.judged(item))
        kept = self.kept.get(state.mode)
        if state.index is None and kept is not None:
            state.index = next((index for index, drop in enumerate(result.drops) if drop.item == kept), None)
            self.kept[state.mode] = state.picked.item if state.picked else None

    def show_loot(self, ground):
        mine = self.samples() if self.state.built is not None else ()
        ground.musts = frozenset(index for index, drop in enumerate(self.state.drops) if index == self.state.index
                                 or any(alike(drop.item, item) for item in mine))
        super().show_loot(ground)

    def pick(self, index):
        """A click on a drop chooses it, a second one lets it go."""
        self.state.pick(None if index == self.state.index else index)

    def new_loot(self):
        self.fetched[self.state.mode].clear()
        self.kept.pop(self.state.mode, None)
        self.state.new_loot()

    def fetch(self, base, rarity="", tier=5):
        """Bring an item into the loot and choose it; one that lies there already is only chosen."""
        state, result = self.state, self.state.result
        if result is None or result.built is None:
            return
        item, mine = sample_item(base, rarity, result.built.settings.area_level, tier), self.fetched[state.mode]
        if not any(alike(drop.item, item) for drop in result.drops):
            if len(mine) >= FETCHED:
                oldest = self.samples()[0]
                del mine[0]
                result.drops = tuple(drop for drop in result.drops if not alike(drop.item, oldest))
            mine.append((base, rarity, tier))
            self.gather()
        self.clear_search()
        state.pick(next(index for index, drop in enumerate(result.drops) if alike(drop.item, item)))
        self.owner.window.focus_set()  # Ctrl+Z is the filter's again

    # The field --------------------------------------------------------------------------------------------------

    def open_finder(self):
        self.state.pick(None)
        self.field.focus_search()

    def search_later(self):
        self.stop_search()
        self.job = self.frame.after(PAUSE, self.run_search)

    def stop_search(self):
        if self.job is not None:
            self.frame.after_cancel(self.job)
            self.job = None

    def run_search(self):
        self.stop_search()
        query = self.field.query.get().strip()
        if query != self.query:
            self.query, self.found = query, find_items(query, self.owner.language) if query else []
            self.side.draw()
            self.side.top()

    def clear_search(self):
        if self.field.query.get():
            self.field.query.set("")
        self.run_search()

    def take_first(self):
        self.run_search()
        if self.found:
            self.fetch(self.found[0].base, self.found[0].rarity)

    # Changing ---------------------------------------------------------------------------------------------------

    def rule(self):
        return self.state.rule_of(self.state.picked)

    def rule_art(self, rule):
        """The picture of a change: a rule for a class of gear shows a usual base of it, in both modes the same."""
        base = self.state.rule_base(rule)
        if not isinstance(rule, ItemRule) and rule_scope(rule) == "class" and rule.classes[:1] and \
                rule.classes[0] in GEAR_CLASSES:
            base = sample_base(rule.classes[0])
        return item_art(base)

    def scope_now(self):
        """Whom the panel speaks of: what the player clicked, else the rule at work, else a class for gear (one base
        of thirty is seldom meant) and the item alone for everything else."""
        item, rule = self.state.picked.item, self.rule()
        offered = [scope for scope, _words in scopes(item)]
        wanted = self.scope or (rule_scope(rule) if rule is not None else "class" if item.item_class in GEAR_CLASSES
                                and item.rarity in GEAR_RARITIES else "base")
        return wanted if wanted in offered else "base"

    def set_scope(self, scope):
        """Another group for the change at hand. Without a rule, or for an exception from an older one, it only says
        whom the next click is about."""
        rule, now = self.rule(), self.scope_now()
        if scope == now:
            return
        if rule is not None and (rule.id == self.made or SCOPES.index(scope) > SCOPES.index(rule_scope(rule))):
            extras = {key: getattr(rule, key, None) for key in EXTRA_NAMES} if self.state.has_extras else {}
            self.lay(self.state.level_of(self.state.picked), scope, extras, moved=rule)
            return
        self.scope = scope
        self.side.draw()

    def own_look(self, level, scope):
        """How the drop lies by itself, where this level means no more than taking its change back; else None. What
        shall be gone stays a change: the answers may bring it back."""
        rule = self.rule()
        look = self.state.own_look(self.state.picked) if rule is not None and rule_scope(rule) == scope else None
        return look if look is not None and look.shown and look_level(look) == level != rule.level else None

    def looks(self, drop):
        """{level: Label} of the tiles: the chosen one looks as the drop does now, with its own extras."""
        looks, scope = self.state.levels(drop), self.scope_now()
        looks.update({level: look for level in LEVELS if (look := self.own_look(level, scope)) is not None})
        return {**looks, self.state.level_of(drop): drop.look}

    def set_extra(self, key):
        """Sound, beam or minimap icon on or off; the other two stay as they show."""
        look = self.state.picked.look
        extras = {"sound": bool(look.sound), "beam": bool(look.beam), "minimap": bool(look.icon)}
        self.lay(self.state.level_of(self.state.picked), None, {**extras, key: not extras[key]})

    def lay(self, level, scope=None, extras=None, moved=None):
        """The chosen drop, its class or its rarity lies like this from now on: one step back. A rule that would
        decide about the drop before this one gives way."""
        state, drop = self.state, self.state.picked
        scope, extras = scope or self.scope_now(), extras or {}
        own = self.own_look(level, scope) if not extras and moved is None else None
        self.holding = True
        try:
            if own is not None:
                rule, made = self.rule(), ""
                state.change(lambda plan: plan.drop(rule.id))
            else:
                change = self._change_plan if state.mode == "build" else self._change_rules
                made = change(drop, level, scope, extras, moved)
        except (OSError, ValueError) as error:
            logging.exception("Itemfilter: Änderung nicht geschrieben.")
            self.owner.say_trouble(error)
            return
        finally:
            self.holding = False
        if made is not None:
            self.scope, self.made = scope, made
            self.preview(drop, level, extras, made, own)
        self.changed("loot")

    def preview(self, drop, level, extras, made, own=None):
        """The new look on the ground while the filter is still being built beside the window."""
        state, result = self.state, self.state.result
        if result.ticket == state.wanted or state.picked is not drop:
            return
        look = own or state.levels(drop, **extras).get(level, drop.look)
        result.drops = tuple(replace(each, look=look, level=level, why="rule" if made else "source", rule=made)
                             if each is drop else each for each in result.drops)

    def _change_plan(self, drop, level, scope, extras, moved):
        """The rule's id, None when it says what one already does."""
        item, old = drop.item, self.rule()
        rule = self.state.plan_rule_for(item, scope, level)
        if rule is None:
            return None
        rule = replace(rule, **extras)

        def same(other):
            return other.level == level and all(getattr(other, key) == getattr(rule, key) for key in EXTRA_NAMES)

        if old is not None and moved is None and old.key() == rule.key() and same(old):
            return None

        def edit(plan):
            if moved is not None:
                plan.drop(moved.id)
            plan.put(rule)
            for before in rules_in_order(plan):
                if before is rule:
                    break
                if not rule_hits(before, item) or same(before) and (scope, before.scope) != ("class", "base"):
                    continue
                own = item.base if before.scope == "base" else item.item_class
                names = tuple(name for name in before.names if name != own)
                if names and names != before.names:
                    before.names = names  # the rule goes on for its other bases or classes
                else:
                    plan.drop(before.id)

        self.state.change(edit)
        return rule.id

    def _change_rules(self, drop, level, scope, _extras, moved):
        """The same over the FilterBlade filter; "" where its own look needs no rule."""
        state, item, layer = self.state, drop.item, self.state.owner.layer
        before = list(layer.rules)
        if not state.set_level(drop, level, scope):
            return None
        made = next((rule for rule in layer.rules if all(rule is not old for old in before)), None)
        # Without a rule of its own, "normal" is what FilterBlade does: a wider rule leaves the item alone.
        alone = made is None
        left = []
        for rule in layer.rules:
            if rule is moved:
                continue
            if rule is not made and layer_hits(rule, item):
                if scope != "base" and rule.bases:
                    rule = spared(rule, item, "base")
                elif alone:
                    rule = spared(rule, item, scope)
            if rule is not None:
                left.append(rule)
        if len(left) != len(layer.rules) or any(rule is not old for rule, old in zip(left, layer.rules)):
            state.owner.set_rules(left)
            state.rules_changed()
        return made.id if made is not None else ""

    def guarded(self, change, rule):
        """Switch a change or take it back; what went wrong is said in words."""
        try:
            change(rule)
        except (OSError, ValueError) as error:
            logging.exception("Itemfilter: Änderung nicht geschrieben.")
            self.owner.say_trouble(error)

    def open_rule(self, rule):
        """An item a change is about, into the loot."""
        base = self.state.rule_base(rule)
        if class_of_base(base) in LYING or base in UNCUT:
            rarity = "" if not rule.rarities or "Rare" in rule.rarities else rule.rarities[0]
            self.fetch(base, rarity, rule.max_tier or 5)

    # The right side ---------------------------------------------------------------------------------------------

    def content(self, sheet, width):
        drop = self.state.picked
        if drop is None:
            return self.overview(sheet, width)
        y = self.item_head(sheet, width, drop) + self.owner.px(14)
        if self.state.locked(drop):
            return self.stays(sheet, y, width, drop)
        y = self.levels(sheet, y, width, drop) + self.owner.px(14)
        y = self.heading(sheet, y, self.w(TEXT["about"]))
        now = self.scope_now()
        y = self.pills(sheet, y, width, [
            {"text": text, "on": scope == now, "command": lambda scope=scope: self.set_scope(scope)}
            for scope, text in scopes(drop.item, self.owner.language)])
        rule = self.rule()
        if kept := self.state.kept_by(rule) if rule is not None else ():
            names = [base_words(base, self.owner.language) for base in kept]
            text = ", ".join(names[:2]) + (f" +{len(names) - 2}" if len(names) > 2 else "")
            y = sheet.chips(0, width, y + self.owner.px(8),
                            [{"text": self.w(TEXT["kept"], names=text), "tone": "good"}])
        if self.state.has_extras:
            y = self.heading(sheet, y + self.owner.px(14), self.w(TEXT["extras"]))
            y = self.pills(sheet, y, width, self.extras(drop))
        return self.changes(sheet, y + self.owner.px(20), width, FEW_CHANGES)

    def heading(self, sheet, y, text):
        return sheet.words(0, y, text, 14, "bold") + self.owner.px(8)

    def item_head(self, sheet, width, drop):
        px, colors, item = self.owner.px, self.owner.palette, drop.item
        size = px(92 if width >= px(340) else 72)
        sheet.paint.disc(size / 2, size / 2, size, colors.field, over=colors.card)
        sheet.art(drop_art(drop), size / 2, size / 2, size * .76)
        cross, left = px(30), size + px(16)
        sheet.paint.disc(width - cross / 2, cross / 2, cross, colors.field, over=colors.card, tags=("close",))
        sheet.paint.image(sign_icon(sheet, "close", px(15), colors.muted), width - cross / 2, cross / 2,
                          tags=("close",))
        sheet.click("close", lambda: self.state.pick(None))
        name, room = drop.name(self.owner.language), width - left - cross - px(8)
        points = 17
        while points > 12 and len(wrap_lines(sheet, self.owner.font(points, "bold"), name, room)) > 2:
            points -= 1
        font, chips = self.owner.font(points, "bold"), self.item_chips(drop)
        lines = min(3, len(wrap_lines(sheet, font, name, room)))
        tall = lines * round(linespace(sheet, font) * 1.1) + (px(6) + px(28) if chips else 0)
        y = sheet.words(left, max(0, (size - tall) / 2), name, points, "bold", width=room, limit=3) + px(6)
        return max(size, sheet.chips(left, width, y, chips, size=11, height=28, gap=6))

    def item_chips(self, drop):
        """Rarity, tier and worth of a drop. "Normal" is the name of a level here, so a normal item has no chip."""
        item, state, chips = drop.item, self.state, []
        if item.rarity in ("Magic", "Rare") and item.item_class in WITH_RARITY or item.rarity == "Unique":
            chips.append({"text": self.w(RARITY_NAMES[item.rarity])})
        if not item.identified:
            tier = f" · T{item.unid_tier}" if item.unid_tier else ""
            chips.append({"text": self.w(TEXT["unidentified"]) + tier})
        if worth := self.worth(item):
            chips.append({"text": worth})
        if state.mode == "adjust" and not state.locked(drop) and (where := state.overruled(drop)):
            from poe2_item_filter_ui import text

            chips.append({"text": self.w(TEXT["blade_first"]), "tone": "bad",
                          "tip": ("", text("still_styled", self.owner.language, where=where))})
        # Without any the class of the item, unless its name says that already.
        return chips or ([] if item.base in UNCUT else [{"text": class_words(item.item_class, self.owner.language)}])

    def worth(self, item):
        """The price of what lies there, for the currency's picture (poe2_money); "" without one."""
        prices = self.state.built.prices
        price = prices.of_item(item)
        if price is None:
            return ""
        price *= max(1, item.stack_size)
        unit = DIVINE if prices.divine and price >= prices.divine and not is_divine(item) else EXALTED
        number = format_price(price / (prices.divine if unit == DIVINE else 1), self.owner.language, unit)
        text = f"{number} {money_word(unit)}"
        return self.w(TEXT["up_to"], price=text) if item.rarity == "Unique" else text  # its dearest unique

    def stays(self, sheet, y, width, drop):
        """What no rule may touch: the label as the game draws it, and why nothing is to choose here."""
        px, look, middle = self.owner.px, drop.look, width / 2
        name = drop.name(self.owner.language)
        size = self.letters(sheet, name, [look], width - px(32), 1.0)[0] * look.size
        name = self.cut(sheet, name, look, size, width - px(32))
        label, picture, light = label_size(sheet, px, name, size)[1], px(66), px(96)
        bottom = y + px(14) + light + label + px(8) + picture + px(16)
        sheet.paint.box(0, y, width, bottom, px(16), STONE)
        top = y + px(14) + light
        if look.beam:
            from poe2_item_filter_ui import BEAMS

            sheet.paint.image(beam(sheet, BEAMS.get(look.beam[0], BEAMS["White"]), px(56), light), middle, top, "s")
        draw_label(sheet, px, middle, top, name, look, size=size)
        sheet.art(drop_art(drop), middle, top + label + px(8) + picture / 2, picture)
        chip = {"text": self.w(STAYS), "sign": "locked",
                "tip": ("", self.w(TEXT["divine"])) if is_divine(drop.item) else None}
        left = (width - sheet.chip_size(chip, 13)) / 2
        sheet.chip(left, bottom + px(34), chip.pop("text"), size=13, height=40, **chip)
        return bottom + px(54)

    # The four levels --------------------------------------------------------------------------------------------

    def letters(self, sheet, name, looks, room, share=SHARE, least=SMALLEST):
        """(share of their letters all these labels get, whether they fit then)."""
        while True:
            wide = max(label_size(sheet, self.owner.px, name, look.size * share, look.shown)[0] for look in looks)
            if wide <= room or share <= least:
                return share, wide <= room
            share = max(least, share - .04)

    def levels(self, sheet, y, width, drop):
        px, state, language = self.owner.px, self.state, self.owner.language
        chosen, looks, rule = state.level_of(drop), self.looks(drop), self.rule()
        # Whatever FilterBlade shows, "Normal" leaves it so.
        plain = "" if state.mode == "build" else "hide" if state.plain_level(drop) == "hide" else "normal"
        order = [level for level in LEVELS if level in looks]
        head = self.owner.font(14, "bold")
        middle = y + linespace(sheet, head) * .55
        if rule is not None:
            self.reset(sheet, width, middle, width - measure(sheet, head, self.w(TEXT["how"])) - px(12), rule)
        y = self.heading(sheet, y, self.w(TEXT["how"]))
        font, name = self.owner.font(13, "bold"), drop.name(language)
        mark = measure(sheet, self.owner.font(9), self.w(TEXT["blade"])) if plain else 0
        left = px(16) + max(mark, *(measure(sheet, font, words(LEVEL_NAMES[level], language)) for level in order)) \
            + px(12)
        right = width - px(16) - px(54)
        share, fits = self.letters(sheet, name, looks.values(), right - left, least=LEAST)
        box = left, right
        if not fits:  # a long name goes below the word, over the whole width
            box = px(12), width - px(12)
            share, whole = self.letters(sheet, name, looks.values(), box[1] - box[0])
            if not whole and " (" in name:  # the panel's head has the gem's level, too
                name = name[:name.rindex(" (")]
                share, _whole = self.letters(sheet, name, looks.values(), box[1] - box[0])
        for level in order:
            self.level(sheet, y, width, level, looks[level], level == chosen, name, share, box, not fits,
                       level == plain)
            y += px(TILE if fits else STACKED) + px(8)
        return y - px(8)

    def level(self, sheet, y, width, level, look, chosen, name, share, box, stacked, plain=False):
        px, colors, tag = self.owner.px, self.owner.palette, f"level:{level}"
        tall = px(STACKED if stacked else TILE)
        fill = colors.tones["selected"][0] if chosen else colors.field
        sheet.paint.box(0, y, width, y + tall, px(14), fill, over=colors.card, tags=(tag,))
        line = y + px(19) if stacked else y + tall / 2
        text = words(LEVEL_NAMES[level], self.owner.language)
        sheet.said.append(text)
        font = self.owner.font(13, "bold")
        sheet.create_text(px(16), round(line - (px(9) if plain and not stacked else 0)), text=text, anchor="w",
                          fill=colors.text, tags=(tag,), font=font)
        if plain:  # what FilterBlade does by itself
            beside = px(16) + measure(sheet, font, text) + px(10) if stacked else px(16)
            sheet.said.append(self.w(TEXT["blade"]))
            sheet.create_text(round(beside), round(line if stacked else line + px(12)), text=self.w(TEXT["blade"]),
                              anchor="w", fill=mix_color(colors.text, fill, .35), tags=(tag,), font=self.owner.font(9))
        x = width - px(16) - px(10)
        for sign, there in (("beam", look.beam), ("sound", look.sound)):
            if there and look.shown:
                sheet.paint.image(hud_icon(sheet, sign, px(20), SIGN), x, line, tags=(tag,))
            x -= px(28)
        size = look.size * share
        high = label_size(sheet, px, name, size, look.shown)[1]
        middle, name = y + px(52) if stacked else line, self.cut(sheet, name, look, size, box[1] - box[0])
        draw_label(sheet, px, (box[0] + box[1]) / 2, middle - high / 2, name, look, ground=fill, tags=(tag,), size=size)
        sheet.click(tag, lambda: self.lay(level))

    def cut(self, sheet, name, look, size, room):
        """The name as it is, or its beginning where even the smallest letters are too wide."""
        while len(name) > 4 and label_size(sheet, self.owner.px, name, size, look.shown)[0] > room:
            name = name[:-2].rstrip(" …") + "…"
        return name

    def reset(self, sheet, right, middle, room, rule):
        """Take the change that decides here back; only its sign where a small window has no room for the word."""
        px, chip = self.owner.px, {"text": self.w(TEXT["reset"]), "sign": "undo"}

        def back():
            self.guarded(self.state.take_back, rule)

        width = sheet.chip_size(chip, 11)
        if width <= room:
            sheet.chip(right - width, middle, chip["text"], sign="undo", size=11, height=30, command=back)
            return
        colors, tags = self.owner.palette, ("reset",)
        sheet.paint.disc(right - px(15), middle, px(30), colors.field, over=colors.card, tags=tags)
        sheet.paint.image(sign_icon(sheet, "undo", px(16), colors.text), right - px(15), middle, tags=tags)
        sheet.click("reset", back)

    # Pills ------------------------------------------------------------------------------------------------------

    def extras(self, drop):
        """Sound, beam and minimap icon as switches; what is hidden has none."""
        from poe2_item_filter_ui import BEAMS, SHAPES

        look, signs = drop.look, {"sound": "sound", "beam": "beam"}
        on = {"sound": look.sound, "beam": look.beam, "minimap": look.icon}
        shape = (SHAPES.get(look.icon[2], "●"), BEAMS.get(look.icon[1], BEAMS["White"])) if look.icon else ("◆", "")
        return [{"text": self.w(names), "on": bool(on[key]) and look.shown, "sign": signs.get(key, ""),
                 "shape": shape if key == "minimap" else None, "dim": not look.shown,
                 "command": (lambda key=key: self.set_extra(key)) if look.shown else None}
                for key, names in EXTRA_NAMES.items()]

    def pills(self, sheet, y, width, entries, height=42, gap=8):
        """Round switches, blue when on: in one row where slightly smaller letters do it, else in several; returns the
        bottom."""
        px, colors, x = self.owner.px, self.owner.palette, 0

        def edges(entry):
            return 2 * px(15) + (px(27) if entry.get("sign") or entry.get("shape") else 0)

        def together(points):
            font = self.owner.font(points, "bold")
            return sum(measure(sheet, font, entry["text"]) + edges(entry) + px(gap) for entry in entries) - px(gap)

        letters = next((points for points in (12, 11) if together(points) <= width), 12)
        for entry in entries:
            marked, points, extra = entry.get("sign") or entry.get("shape"), letters, edges(entry)
            while points > 9 and measure(sheet, self.owner.font(points, "bold"), entry["text"]) + extra > width:
                points -= 1
            font = self.owner.font(points, "bold")
            text = fit(sheet, font, entry["text"], width - extra)
            wide = measure(sheet, font, text) + extra
            if x and x + wide > width:
                x, y = 0, y + px(height + gap)
            tag, middle = f"pill:{entry['text']}", y + px(height) / 2
            tags = (tag,)
            fill = colors.tones["selected"][0] if entry["on"] else colors.field
            ink = colors.muted if entry.get("dim") else colors.text
            sheet.paint.box(x, y, x + wide, y + px(height), px(height) / 2, fill, over=colors.card, tags=tags)
            left = x + px(15)
            if entry.get("sign"):
                sheet.paint.image(hud_icon(sheet, entry["sign"], px(20), ink), left + px(10), middle, tags=tags)
            elif entry.get("shape"):
                sign, color = entry["shape"]
                sheet.create_text(round(left + px(9)), round(middle), text=sign, font=self.owner.font(14, "bold"),
                                  fill=color if entry["on"] and color else colors.muted, tags=tags)
            sheet.said.append(entry["text"])
            sheet.create_text(round(left + (px(27) if marked else 0)), round(middle), text=text, anchor="w", fill=ink,
                              font=font, tags=tags)
            if entry.get("command"):
                sheet.click(tag, entry["command"])
            x += wide + px(gap)
        return y + px(height)

    # Rows -------------------------------------------------------------------------------------------------------

    def row(self, sheet, y, width, tag, art, title, chips=(), right=0, *, dim=False, command=None):
        """An item in a line: its picture, its name, chips below; `right` stays free. Returns (bottom, middle)."""
        px, colors, tags = self.owner.px, self.owner.palette, (tag,)
        tall = px(70 if chips else 54)
        middle, left = y + tall / 2, px(66)
        sheet.paint.box(0, y, width, y + tall, px(14), colors.field, over=colors.card, tags=tags)
        sheet.art(art, px(34), middle, px(44), shade=.5 if dim else 1.0, tags=tags)
        points, room = 13, width - left - right - px(14)
        while points > 10 and measure(sheet, self.owner.font(points, "bold"), title) > room:
            points -= 1
        font, line = self.owner.font(points, "bold"), y + px(22) if chips else middle
        sheet.said.append(title)
        sheet.create_text(left, round(line), text=fit(sheet, font, title, room), anchor="w", font=font, tags=tags,
                          fill=colors.muted if dim else colors.text)
        if chips:
            sheet.chips(left, left + room, y + px(38), chips, size=10, height=24, gap=6, over=colors.field)
        if command:
            sheet.click(tag, command)
        return y + tall, middle

    def changes(self, sheet, y, width, limit=0):
        """The player's rules, newest first, each with its switch; one that is off can go for good."""
        px, state = self.owner.px, self.state
        rules = state.rules()
        if not rules:
            return y - px(20)
        y = self.heading(sheet, y, self.w(TEXT["changes"]))
        for rule in rules[:limit or len(rules)]:
            tag = f"rule:{rule.id}"
            y, middle = self.row(sheet, y, width, tag, self.rule_art(rule), state.rule_title(rule),
                                 right=px(68 if rule.enabled else 100), dim=not rule.enabled,
                                 command=lambda rule=rule: self.open_rule(rule))
            switch = f"switch:{rule.id}"
            sheet.paint.image(self.switch(rule.enabled), width - px(40), middle, tags=(switch,))
            sheet.click(switch, lambda rule=rule: self.guarded(state.toggle, rule))
            if not rule.enabled:
                cross = f"drop:{rule.id}"
                fill = self.owner.palette.field
                sheet.paint.disc(width - px(86), middle, px(30), fill, over=fill, tags=(cross,))
                sheet.paint.image(sign_icon(sheet, "close", px(15), self.owner.palette.muted), width - px(86), middle,
                                  tags=(cross,))
                sheet.click(cross, lambda rule=rule: self.guarded(state.take_back, rule))
            y += px(8)
        if limit and len(rules) > limit:
            sheet.chip(0, y + px(18), self.w(TEXT["more"], count=len(rules) - limit), size=12, height=36,
                       command=lambda: state.pick(None))
            y += px(44)
        return y

    def switch(self, on):
        key = "switch", on
        if key not in self.images:
            px, fill = self.owner.px, self.owner.palette.field
            self.images[key] = photo(self.frame, switch_grid(px(48), px(27), ON if on else OFF,
                                                             KNOB if on else mix_color(KNOB, fill, .35), fill, on))
        return self.images[key]

    def overview(self, sheet, width):
        """Without a chosen drop: what the field finds, else the player's changes and a few things that seldom drop."""
        px, colors, language = self.owner.px, self.owner.palette, self.owner.language
        if self.query:
            y = 0
            for number, hit in enumerate(self.found):
                chips = [{"text": self.w(RARITY_NAMES[hit.rarity])}] if hit.rarity else []
                chips += [{"text": hit.detail}] if hit.detail else []
                art = item_art(hit.art) or item_art(hit.base, class_of_base(hit.base))
                y = self.offer(sheet, y, width, f"hit:{number}", art, hit.title, chips, hit.base, hit.rarity)
            return y or sheet.words(width / 2, px(40), self.w(TEXT["nothing"]), 13, fill=colors.muted, align="center",
                                    width=width)
        if self.state.built is None:  # no FilterBlade filter to adjust: the ground says so
            return self.changes(sheet, 0, width)
        y = sheet.words(0, px(4), self.w(TEXT["pick"]), 13, fill=colors.muted, width=width) + px(18)
        y = self.changes(sheet, y, width) + px(16)
        y = self.heading(sheet, y, self.w(TEXT["seldom"]))
        for base, rarity in SELDOM:
            if base_info(base):
                worth = self.worth(sample_item(base, rarity))
                y = self.offer(sheet, y, width, f"seldom:{base}", item_art(base), base_words(base, language),
                               [{"text": worth}] if worth else [], base, rarity)
        return y

    def offer(self, sheet, y, width, tag, art, title, chips, base, rarity):
        """A row that brings its item into the loot."""
        px = self.owner.px
        bottom, middle = self.row(sheet, y, width, tag, art, title, chips, px(40),
                                  command=lambda: self.fetch(base, rarity))
        sheet.paint.image(sign_icon(sheet, "plus", px(20), self.owner.palette.muted), width - px(28), middle,
                          tags=(tag,))
        return bottom + px(8)

    # News -------------------------------------------------------------------------------------------------------

    def changed(self, what):
        if self.holding:
            return
        state, mode = self.state, self.state.mode
        if what in ("pick", "show") and (what == "pick" or state.picked):
            self.kept[mode] = state.picked.item if state.picked else None
        if what in ("pick", "show", "plan"):  # another drop, or a step that did not come from here
            self.scope = self.made = ""
        self.gather()
        there = bool(self.field.winfo_manager())
        if there != (state.picked is None):
            if there:
                self.field.pack_forget()
            else:
                self.field.pack(side="top", fill="x", padx=self.owner.px(10), pady=(0, self.owner.px(12)),
                                before=self.side.scroll.frame)
        self.side.draw()
        if what in ("pick", "show"):
            self.side.top()
        if what != "saved":
            self.show_loot(self.loot)
