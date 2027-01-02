"""What the tabs of the item filter window share: the plan or the FilterBlade rules at hand, the filter they give, the
sample loot, undo and saving. No Tk (Fabi, 22.12.2026: "Reiter: A, C, D · Start: C").

The window (poe2_filter_window) keeps one `FilterState`; its tabs only read it and call it:

    state.mode                    "build" (Selber bauen, a Plan) or "adjust" (the rules over the FilterBlade filter)
    state.plan                    the Plan; change it only through state.change
    state.built                   the filter of the last build (Built, or Adjusted over FilterBlade); None before the first
    state.drops                   the sample loot (Drop); drops[0] is the Divine Orb
    state.ready, state.error      False until the first loot is there; what went wrong, "" otherwise

    state.change(edit, key="")    edit(plan) changes the plan; saved, built anew, kept for undo. Changes in a row with
                                  the same key are one step back (a slider while it is held)
    state.new_loot()              other sample drops
    state.set_place(place)        where the loot lies; in "build" the answer to the first question
    state.undo(), state.can_undo()
    state.settle()                the held slider is let go: the next change is a step of its own

Tab A, the same in both modes, so one surface serves both (draft v1b):

    state.picked                  the chosen drop of the loot or None; state.pick(index)
    state.locked(drop)            the Divine Orb and quest items: no rule may touch them
    state.level_of(drop)          "loud", "normal", "quiet" or "hide" as it lies now; over FilterBlade "normal" is what
                                  FilterBlade does by itself, state.plain_level(drop) how loud that is
    state.levels(drop)            {level: Label} what each level would look like; over FilterBlade a level that looks
                                  just like "normal" is left out
    state.own_look(drop)          the Label without the rule that decides about it, where that one can simply go
    state.set_level(drop, level, scope="base", **extras)   extras: sound, beam, minimap (only state.has_extras)
    state.rules()                 the player's rules, newest first: ItemRule or poe2_item_filter_rules.Rule
    state.rule_of(drop)           the rule that decides about a drop, None without one
    state.overruled(drop)         where FilterBlade decides before the player's rule for the drop, "" otherwise
    state.rule_title(rule), state.rule_base(rule)          its words, a base for its picture
    state.toggle(rule), state.take_back(rule)

Tab D works on the plan alone: state.settings (Settings with every open value worked out), state.price_count(), and
state.change(lambda plan: ...) with plan.min_price and plan.switches (poe2_item_filter_build).

Every change calls `changed(what)`: "plan" at once (words, tiles), "loot" when the new labels are there, "saved" after
writing. The build runs beside the Tk thread when the window gives `later` (its after); without it everything is done
at once, for tests and tools.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, replace
import logging
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

from poe2_item_filter import active_filter, base_info, bases_of_class, defence_kind, german_class, parse_filter
from poe2_item_filter_build import (AREA_LEVELS, LEVEL_STYLES, LEVELS, PLAN_FILE, QUEST_CLASSES, WRITTEN, ItemRule,
                                    Looks, Plan, Prices, SourceView, best_to_keep, build, is_divine, is_filterblade,
                                    judge, kind_of, label_of, look_level, pick_base, plan_path, price_count, roll_loot,
                                    rule_for, rule_hits, same_filter, trade_prices, worn_from_loadout, write_plan)
from poe2_item_filter_rules import (ARMOUR_CLASSES, GEAR_CLASSES, GEAR_RARITIES, PALETTES, RARITY_CLASSES,
                                    SECTION_NUMBER, Rule, class_of_base, defence_label, describe_rule, explain,
                                    language_index, look_actions, look_block, look_ladder, rule_example, style_rank,
                                    without_rules)
from poe2_item_filter_styles import DEFAULT_STYLE, style_edits

MODES = ("build", "adjust")
# Fabi, 24.12.2026: "Selber bauen" stays out until he has tried it further, only the filter of FilterBlade can be adjusted.
# False hides the mode in the window, leaves the player's saved plan alone and no longer renews the file built from it.
OWN_FILTER = False
POLL = 25  # ms between looks at a build that runs beside the Tk thread
HISTORY = 60  # steps back

PLACE_NAMES = {"campaign": ("Kampagne", "Kampagne", "Campaign"), "early": ("Frühe Maps", "Frühe Maps", "Early maps"),
               "late": ("Späte Maps", "Späte Maps", "Late maps"),
               "currency": ("Nur Währung", "Nur Currency", "Currency only")}
AMOUNT_NAMES = {"all": ("Alles", "Alles", "Everything"), "much": ("Viel", "Viel", "Much"),
                "medium": ("Mittel", "Mittel", "Medium"), "little": ("Wenig", "Wenig", "Little"),
                "expensive": ("Nur Teures", "Nur Teures", "Only valuable")}
LEVEL_NAMES = {"loud": ("Auffällig", "Auffällig", "Prominent"), "normal": ("Normal", "Normal", "Normal"),
               "quiet": ("Leise", "Leise", "Quiet"), "hide": ("Weg", "Weg", "Gone")}
# The end of a rule's title: "Amulets leise", "Wands weg".
LEVEL_WORDS = {"loud": ("auffällig", "auffällig", "prominent"), "normal": ("normal", "normal", "normal"),
               "quiet": ("leise", "leise", "quiet"), "hide": ("weg", "weg", "gone")}
FILTER_NAME = ("Mein Filter", "Mein Filter", "My filter")  # until the player gives it another
LOCKED = ("Die Datei mit deinen Antworten ist gesperrt. Schließ das Fenster und öffne es neu.",
          "Die Datei mit deinen Antworten ist gesperrt. Schließ das Fenster und öffne es neu.",
          "The file with your answers is locked. Close the window and open it again.")
STAYS = ("Bleibt immer so", "Bleibt immer so", "Always stays this way")  # the Divine Orb and quest items
SAMPLES = {"Daggers": "Cinquedea", "Bows": "Gemini Bow", "Crossbows": "Gemini Crossbow", "Two Hand Swords":
           "Regalia Longsword", "Two Hand Maces": "Fanatic Greathammer", "Rings": "Sapphire Ring",
           "Amulets": "Stellar Amulet", "Belts": "Heavy Belt", "Wands": "Siphoning Wand", "Boots": "Drakeskin Boots",
           "ev": "Slipstrike Vest", "es": "Feathered Raiment"}


def words(names, language):
    """One of the (de, hybrid, en) words above."""
    return names[language_index(language)]


def class_words(klass, language):
    """An item class as the game names it: German for the German view, English for the others."""
    return german_class(klass) if language == "de" else klass


def base_words(base, language):
    info = base_info(base)
    return info[0] if info and language == "de" else base


def item_art(name, klass=""):
    """The Runbook's picture of a base, unique or currency by its English name, "" without one. With its class, a
    piece of gear without a picture of its own shows one of its kind."""
    if name.startswith("Waystone"):
        return "topics/waystones.webp"
    name, ref = name.split(" (Level ")[0], ""
    try:
        from poe2_build_art import item_art_ref

        ref = item_art_ref(name)  # by its name of now, no key of the catalogue
    except Exception:  # noqa: BLE001 - a missing picture pack leaves the disc empty
        logging.debug("Itemfilter: Bild fehlt.", exc_info=True)
    if not ref:
        try:
            from poe2_market import market_unit_art

            ref = market_unit_art(name)
        except Exception:  # noqa: BLE001
            logging.debug("Itemfilter: Bild fehlt.", exc_info=True)
    return ref or (item_art(sample_base(klass)) if klass in GEAR_CLASSES else "")


def sample_base(key):
    """A base that stands for an item class or an armour type (poe2_item_filter_rules.DEFENCES) in a tile."""
    known = SAMPLES.get(key, "")
    if known and item_art(known):
        return known
    classes = (key,) if key in GEAR_CLASSES else ("Body Armours",)
    found = [base for klass in classes for base in bases_of_class(klass)
             if not base.startswith(("Runeforged", "Runemastered"))
             and (key in GEAR_CLASSES or defence_kind(base) == key)]
    found.sort(key=lambda base: -(base_info(base)[2] or 0))
    return next((base for base in found if item_art(base)), found[0] if found else "")


# ---------------------------------------------------------------------------------------------- rules


def plan_rule(rule):
    """The rule of the plan that does what a rule of the search asks for (poe2_item_filter_search.Hit.rule): the one
    place where a wish such as "Daggers weg" becomes an ItemRule. What the wish keeps (keep_bases, exceptions) stays,
    so what the search says about the best bases holds here as well. None when nothing is left to do."""
    kept = tuple(sorted({*rule.keep_bases, *rule.exceptions}))
    scope, names = "base", rule.bases
    if not rule.bases and rule.defence:
        names = [base for klass in rule.classes for base in bases_of_class(klass) if defence_kind(base) == rule.defence]
    elif not rule.bases:
        scope, names = "class", rule.classes
    if scope == "base":
        names, kept = [base for base in names if base not in kept], ()
    if not names:
        return None
    return ItemRule(scope=scope, names=tuple(dict.fromkeys(names)), rarities=tuple(rule.rarities), keep=kept,
                    level="hide" if rule.kind == "hide" else "normal", min_tier=rule.min_tier, max_tier=rule.max_tier)


def plan_rule_words(rule, language):
    """What a rule of the plan is about, in few words: "Daggers", "Slipstrike Vest", "Armour/Evasion"."""
    index = language_index(language)
    if rule.scope == "rarity":
        what = {"Normal": ("Normale", "Normal", "Normal"), "Magic": ("Magische", "Magic", "Magic"),
                "Rare": ("Seltene", "Rare", "Rare")}
        return ", ".join(what[rarity][index] for rarity in rule.rarities if rarity in what)
    if rule.scope == "class":
        shown = [class_words(name, language) for name in rule.names]
    else:
        classes = list(dict.fromkeys(class_of_base(name) for name in rule.names))
        kinds = {defence_kind(name) for name in rule.names}
        if len(rule.names) <= 3:
            shown = list(dict.fromkeys(base_words(name, language) for name in rule.names))
        elif len(classes) > 1 and len(kinds) == 1 and all(klass in ARMOUR_CLASSES for klass in classes):
            shown = [defence_label(kinds.pop(), language)]
        else:
            shown = [class_words(klass, language) for klass in classes]
    text = ", ".join(shown[:2]) + (f" +{len(shown) - 2}" if len(shown) > 2 else "")
    if rule.min_tier and rule.min_tier == rule.max_tier:
        text += f" T{rule.min_tier}"
    elif rule.min_tier and rule.max_tier:
        text += f" T{rule.min_tier}–T{rule.max_tier}"
    elif rule.min_tier or rule.max_tier:
        word = ("ab", "ab", "from") if rule.min_tier else ("bis", "bis", "up to")
        text += f" {word[index]} T{rule.min_tier or rule.max_tier}"
    return text


def label_from(lines, item, decorators=()):
    """The label a list of action lines gives (Looks.level, Looks.style), over what Continue blocks set before."""
    block = parse_filter("Show\n" + "".join(f"\t{line}\n" for line in lines)).blocks[0]
    return label_of(SimpleNamespace(decorators=decorators, block=block, shown=True), item)


class Adjusted:
    """The FilterBlade filter with the player's rules, in the shape `judge` and `roll_loot` read a Built in."""

    def __init__(self, document, plain, place, prices, source=None, palette=""):
        self.document, self.plain = document, plain  # with the rules; FilterBlade's own in the same colours
        self.source = source if source is not None else plain  # FilterBlade's own as it is, and what the colours change
        self.edits = style_edits(self.source, palette)
        self.plan = Plan(place=place)
        self.settings = SimpleNamespace(place=place, area_level=AREA_LEVELS[place])
        self.prices = prices
        self.builder = SimpleNamespace(rules=(), source=self.source)

    def verdict(self, item, area_level=None):
        return SourceView.of(self.document).verdict(item, area_level or self.settings.area_level)

    def judge(self, item):
        drop = judge(self, item)
        block = self.verdict(item).block
        if block is not None and block.runbook and block.type_path in ("runbook->hide", "runbook->show",
                                                                       "runbook->style"):
            drop = replace(drop, why="rule", rule=block.tier)
        return drop

    def loot(self, seed):
        return [self.judge(drop.item) for drop in roll_loot(self, seed)]


@dataclass
class _Result:
    ticket: int
    mode: str
    built: object = None
    drops: tuple = ()
    source: object = None  # the FilterSource below, None for the Runbook's own
    saved: bool = False
    error: str = ""


class FilterState:
    """The one state of the window; see the module text."""

    def __init__(self, owner, *, changed=None, later=None):
        self.owner = owner  # poe2_item_filter_ui.ItemFilter: folder, sources, documents, the layer of rules
        self.changed, self.later = changed or (lambda _what: None), later
        self.path = Path(owner.layer_path).with_name(PLAN_FILE)
        self.plan = Plan.load(self.path, aside=True) if OWN_FILTER else Plan()
        # "locked": nothing may be written over a file nobody could read; "broken": it lies aside as `aside`.
        self.trouble, self.aside = self.plan.trouble, self.plan.aside
        self.fresh = self.trouble != "locked" and not self.path.exists()
        if self.fresh:
            self.plan.name = words(FILTER_NAME, self.language)
        self.mode = "build" if OWN_FILTER else "adjust"
        self.sample_place = "late"  # where the loot of "adjust" lies
        self.seeds = dict.fromkeys(MODES, 1)
        self.results, self.index = {}, None
        self.history = {mode: [] for mode in MODES}
        self.last_key = ""
        self.wanted, self.running, self.box, self.closed = 0, False, [], False
        self.sources, self.prices, self.base = [], Prices(), {}
        self.worn = None  # (name, gear) of the player's build, read once
        self.turn = owner.turn  # which of the player's filters the rules at hand belong to (ItemFilter.follow)
        self.ruleless = None  # (the Built, a view of its text without the player's rules), for own_look

    # -------------------------------------------------------------------------------------- what the tabs read

    @property
    def language(self):
        return self.owner.language

    @property
    def result(self):
        return self.results.get(self.mode)

    @property
    def ready(self):
        return bool(self.result and self.result.drops)

    @property
    def built(self):
        return self.result.built if self.result else None

    @property
    def drops(self):
        return self.result.drops if self.result else ()

    @property
    def error(self):
        return self.result.error if self.result else ""

    @property
    def settings(self):
        """The plan's settings with every open value worked out (poe2_item_filter_build.Settings)."""
        result = self.results.get("build")
        return result.built.settings if result and result.built is not None else None

    @property
    def place(self):
        return self.plan.place if self.mode == "build" else self.sample_place

    def price_count(self):
        """(shown, priced) of the plan's filter."""
        result = self.results.get("build")
        return price_count(result.built) if result and result.built is not None else (0, 0)

    def source(self):
        """The FilterBlade filter below: what the plan goes over, or what the rules adjust."""
        if self.mode == "adjust":
            return self.owner.source(self.sources)
        result = self.results.get("build")  # the build picks it: that reads the candidates
        return result.source if result is not None else None

    # -------------------------------------------------------------------------------------- building

    def refresh(self):
        """Read the game folder and the prices again and build anew: at the start, and when the window comes back."""
        if self.trouble == "locked" and not self.history["build"]:
            plan = Plan.load(self.path)
            if not plan.trouble:
                self.plan, self.trouble = plan, ""
        if self.mode == "adjust":
            self.owner.follow(again=True)
            self.keep_up()
        self.sources = self.owner.sources()
        self.prices = None  # read with the next build, beside the Tk thread
        self.rebuild()

    def keep_up(self):
        """Another filter is at hand: the steps back belong to the one before."""
        if self.turn != self.owner.turn:
            self.turn, self.index = self.owner.turn, None
            self.history["adjust"].clear()

    def rebuild(self):
        self.wanted += 1
        if self.later is None:
            self._take(self._work(self._job()))
        elif not self.running:
            self._start()

    def _job(self):
        return SimpleNamespace(ticket=self.wanted, mode=self.mode, plan=Plan.from_dict(self.plan.dump()),
                               place=self.sample_place, seed=self.seeds[self.mode], palette=self.owner.layer.palette)

    def _start(self):
        from poe2_overlay_controls import guard_tk_finalizers

        guard_tk_finalizers()  # the garbage collector may run in the worker
        job, box = self._job(), []
        self.running, self.box = True, box
        Thread(target=lambda: box.append(self._work(job)), name="item-filter-build", daemon=True).start()
        self.later(POLL, self._poll)

    def _poll(self):
        if self.closed:
            return
        if not self.box:
            self.later(POLL, self._poll)
            return
        result, self.running = self.box.pop(), False
        if result.ticket != self.wanted:
            self._start()  # something changed meanwhile; what is ready shows until the next one is
        self._take(result)

    def _take(self, result):
        before = self.results.get(result.mode)
        self.results[result.mode] = result
        if result.mode == self.mode:
            if before is None or [drop.item for drop in before.drops] != [drop.item for drop in result.drops]:
                self.index = None
            self.changed("loot")

    def _work(self, job):
        """A build with its loot; runs beside the Tk thread and touches no widget."""
        try:
            if self.prices is None:
                self.prices = trade_prices(self.path.parent, self.owner.app)
            if job.mode == "adjust":
                return self._adjusted(job)
            source, built = self._build(job.plan)
            return _Result(job.ticket, job.mode, built, tuple(roll_loot(built, job.seed)), source,
                           self._is_saved(job.plan, built))
        except Exception as error:  # noqa: BLE001 - the window says what is wrong
            logging.exception("Itemfilter: Vorschau fehlgeschlagen.")
            return _Result(job.ticket, job.mode, error=str(error) or type(error).__name__)

    def _build(self, plan):
        source = self._base(plan)
        return source, build(plan, self.owner.document(source), self.prices or Prices(),
                             source_name=source.name if source is not None else "")

    def _base(self, plan):
        """pick_base, asked once per choice and state of the folder: it reads every candidate."""
        key = (plan.source, tuple((source.key, source.updated, source.active) for source in self.sources))
        if key not in self.base:
            by_path = {source.path: source for source in self.sources}
            self.base = {key: pick_base(plan, self.sources, lambda path: self.owner.document(by_path[path]))}
        return self.base[key]

    def _adjusted(self, job):
        source = self.owner.source(self.sources)
        document = self.owner.effective(source)
        if document is None:
            return _Result(job.ticket, job.mode, source=source)
        adjusted = Adjusted(document, without_rules(document), job.place, self.prices or Prices(),
                            self.owner.document(source), job.palette)
        return _Result(job.ticket, job.mode, adjusted, tuple(adjusted.loot(job.seed)), source, True)

    @staticmethod
    def _is_saved(plan, built):
        try:
            return bool(plan.written) and same_filter(Path(plan.written).read_text(encoding="utf-8"), built.text)
        except (OSError, ValueError):
            return False

    # -------------------------------------------------------------------------------------- changing

    def set_mode(self, mode):
        if mode != self.mode:
            self.mode, self.index = mode, None
            self.rebuild()
            self.changed("plan")

    def change(self, edit, key=""):
        """edit(plan): save it, keep the plan before for undo and build anew."""
        before = self.plan.dump()
        edit(self.plan)
        if self.plan.dump() == before:
            return False
        if not key or key != self.last_key:
            self._remember("build", before)
        self.last_key = key
        self._save()
        self.rebuild()
        self.changed("plan")
        return True

    def settle(self):
        """The slider is let go: the next change is a step of its own."""
        self.last_key = ""

    def _save(self):
        if self.trouble == "locked":
            return  # the window has said so
        try:
            self.plan.save(self.path)
        except OSError:
            logging.warning("Itemfilter: Bauplan nicht gespeichert.", exc_info=True)

    def _remember(self, mode, entry):
        self.history[mode].append(entry)
        del self.history[mode][:-HISTORY]

    def remember_rules(self):
        """Keep the FilterBlade rules as they are, before a change of them."""
        layer = self.owner.layer
        entry = {"rules": [rule.dump() for rule in layer.rules], "palette": layer.palette, "settled": layer.settled}
        if not self.history["adjust"] or self.history["adjust"][-1] != entry:
            self._remember("adjust", entry)

    def check_game(self):
        try:
            self.owner.check_game()
        except OSError:
            self.sources = self.owner.sources()
            self.keep_up()
            self.rules_changed()
            raise

    @contextmanager
    def layer_step(self):
        """A change over the FilterBlade filter that can be taken back. Where the filter cannot be written nothing has
        changed: else the next click on something else would write it unasked. Has the player chosen another filter in the
        game meanwhile, the step ends before it begins."""
        self.check_game()
        layer, steps = self.owner.layer, list(self.history["adjust"])
        rules, enabled, palette = list(layer.rules), [rule.enabled for rule in layer.rules], layer.palette
        self.remember_rules()
        try:
            yield layer
        except Exception:
            layer.rules, layer.palette, self.history["adjust"] = rules, palette, steps
            for rule, on in zip(rules, enabled):
                rule.enabled = on
            raise

    def rules_changed(self):
        """The rules over the FilterBlade filter changed (the window's other pages, the pop-up)."""
        if self.mode == "adjust":
            self.rebuild()
        self.changed("plan")

    def can_undo(self):
        return bool(self.history[self.mode])

    def undo(self):
        """One step back, in either mode; False without one."""
        if not self.can_undo():
            return False
        if self.mode == "adjust":
            self.check_game()
        entry = self.history[self.mode][-1]
        self.last_key = ""
        if self.mode == "build":
            kept = {name: getattr(self.plan, name) for name in WRITTEN}
            self.plan = replace(Plan.from_dict(entry), **kept)
            self._save()
        else:
            layer = self.owner.layer
            before = layer.palette, layer.settled
            layer.palette, layer.settled = entry["palette"], entry["settled"]
            try:
                self.owner.set_rules([Rule.load(rule) for rule in entry["rules"]])
            except Exception:
                layer.palette, layer.settled = before  # the step is still there to take back
                raise
        self.history[self.mode].pop()
        self.rebuild()
        self.changed("plan")
        return True

    def new_loot(self):
        self.seeds[self.mode] += 1
        self.rebuild()

    def set_place(self, place):
        if self.mode == "build":
            return self.change(lambda plan: setattr(plan, "place", place))
        if place != self.sample_place:
            self.sample_place = place
            self.rebuild()
            self.changed("plan")
        return True

    @property
    def standing_alone(self):
        """Whether the plan has no FilterBlade filter below: then there is no "Wie FilterBlade" either."""
        return self.mode == "build" and self.result is not None and not self.error and self.source() is None

    @property
    def palette(self):
        """The colour set at work. A filter of the Runbook's own is Duo until the player says otherwise."""
        chosen = self.plan.palette if self.mode == "build" else self.owner.layer.palette
        return chosen or (DEFAULT_STYLE if self.standing_alone else "")

    def palettes(self):
        """{key: Palette} on offer."""
        return {key: palette for key, palette in PALETTES.items() if key or not self.standing_alone}

    def palette_reach(self):
        """How far a colour set reaches in the filter below: "all", "some" or "none" of it. The sets go by the names
        FilterBlade gives its styles; a filter by someone else has few of them or none."""
        source = self.source()
        document = self.owner.document(source) if source is not None else None
        if document is None:
            return "all"
        edits = style_edits(document, DEFAULT_STYLE)
        return "none" if not edits.styled else "some" if edits.unknown > edits.styled else "all"

    def set_palette(self, key):
        if key == self.palette:
            return False
        if self.mode == "build":
            return self.change(lambda plan: setattr(plan, "palette", key))
        with self.layer_step() as layer:
            layer.palette = key
            if self.source() is not None:
                self.owner.write()
            else:  # it waits for the first filter
                layer.save(self.owner.layer_path)
        self.rules_changed()
        return True

    def palette_labels(self, key):
        """[(English base, Label)] of a few items in a colour set, for its tile; the Divine Orb is the same in all."""
        source = self.source()
        document = self.owner.document(source) if source is not None else None
        looks = Looks(document if document is not None and is_filterblade(document) else None, key)
        divine = [(drop.item.base, drop.look) for drop in self.drops[:1]]
        return [*divine, *((name, label_from(looks.style(style), SimpleNamespace(rarity=rarity)))
                           for name, style, rarity in (("Chaos Orb", "currency_b", "Currency"),
                                                       ("Stellar Amulet", "gear_tieredjewellery", "Rare"),
                                                       ("Waystone (Tier 15)", "maps_regularhigh", "Normal")))]

    # -------------------------------------------------------------------------------------- the player's gear

    def build_gear(self):
        """(name of the build, {"weapons", "defences", "jewellery"}) of the guide the player follows, None without
        one or when it names no gear."""
        if self.worn is None:
            self.worn = self._read_gear() or ()
        return self.worn or None

    def _read_gear(self):
        guide = getattr(self.owner.app, "current", None)
        try:
            from poe2_build_loadout import stage_loadout

            build, stage = guide._hideout_build(guide._hideout_level())
            if stage is None:
                return None
            worn = worn_from_loadout(stage_loadout(stage, "en"))
            return (str(build.get("name") or "Build"), worn) if any(worn.values()) else None
        except (AttributeError, KeyError, TypeError, ValueError, OSError):
            return None

    def take_build(self):
        """The second question answered from the build guide."""
        gear = self.build_gear()
        if gear is None:
            return False

        def edit(plan):
            for key, value in gear[1].items():
                setattr(plan, key, value)
            plan.from_build = gear[0]

        return self.change(edit)

    def start(self):
        """The first time the window opens the player's build answers the second question by itself."""
        if self.fresh and self.build_gear():
            name, worn = self.build_gear()
            self.plan = replace(self.plan, from_build=name, **worn)
        self.refresh()

    # -------------------------------------------------------------------------------------- tab A, both modes

    @property
    def has_extras(self):
        """Whether set_level takes sound, beam and minimap: the rules over FilterBlade borrow whole looks."""
        return self.mode == "build"

    @property
    def picked(self):
        return self.drops[self.index] if self.index is not None and self.index < len(self.drops) else None

    def pick(self, index):
        self.index = index
        self.changed("pick")

    @staticmethod
    def locked(drop):
        return is_divine(drop.item) or drop.item.item_class in QUEST_CLASSES

    def level_of(self, drop):
        if self.mode == "build" or not drop.shown:
            return drop.level
        rule = self.rule_of(drop)
        return self._rule_level(rule) if rule is not None and rule.kind == "style" else "normal"

    def plain_level(self, drop):
        """The level of the FilterBlade filter alone, for the chip "FilterBlade: Normal"."""
        if self.mode == "build":
            return ""
        verdict = SourceView.of(self.built.plain).verdict(drop.item, self.built.settings.area_level)
        return look_level(label_of(verdict, drop.item))

    def levels(self, drop, **extras):
        """What each level looks like on this drop; the labels of the four tiles."""
        item, found = drop.item, {}
        if self.mode == "build":
            looks, kind = self.built.builder.looks, kind_of(item.item_class, item.rarity, item.base)
            for level in LEVELS[:3]:
                found[level] = label_from(looks.level(kind, level, **extras)[1], item)
        else:
            verdict = SourceView.of(self.built.plain).verdict(item, self.built.settings.area_level)
            before = [each for each in verdict.decorators if each.section < SECTION_NUMBER]  # what a rule lies over
            if verdict.shown is not False:
                found["normal"] = label_of(verdict, item)
            for level in LEVELS[:3]:
                rule = self._level_rule(item, level, "base") if level not in found else None
                lines = look_actions(self.built.source, rule, self.built.edits) if rule is not None else None
                if lines:
                    found[level] = label_from(lines, item, before)
            for level in ("loud", "quiet"):
                if level in found and found[level] == found.get("normal"):
                    del found[level]
        found["hide"] = replace(found.get("quiet", drop.look), shown=False)
        return found

    def own_look(self, drop):
        """How a drop of the plan would lie without the rule that decides about it; None where nothing decides, or
        where the rule is about more names or another one would take over."""
        rule = self.rule_of(drop) if self.mode == "build" else None
        if rule is None or len(rule.names) > 1 or [hit for hit in self.plan.rules
                                                   if hit.enabled and rule_hits(hit, drop.item)] != [rule]:
            return None
        built = self.built
        if self.ruleless is None or self.ruleless[0] is not built:
            document = built.document
            self.ruleless = built, SourceView(replace(document, blocks=[
                block for block in document.blocks if not block.type_path.startswith("runbook->rule")]))
        return label_of(self.ruleless[1].verdict(drop.item, built.settings.area_level), drop.item)

    def _blocks(self, item):
        """{level: the FilterBlade block whose look it borrows}: "normal" is FilterBlade's own for the item, or that of
        its kind where FilterBlade hides it; without the style of a level the end of the kind's ladder."""
        plain = self.built.source
        verdict = SourceView.of(plain).verdict(item, self.built.settings.area_level)
        own = verdict.block if verdict.shown is not False else None
        styles = LEVEL_STYLES[kind_of(item.item_class, item.rarity, item.base)]
        loud, normal, quiet = (look_block(plain, Rule("", kind="style", style=style)) for style in styles)
        if loud is None or quiet is None:
            steps = [step.block for step in look_ladder(plain, own, styles[1]) if step.block is not None
                     and not step.key.startswith("like:")]
            loud, quiet = loud or (steps[-1] if steps else None), quiet or (steps[0] if steps else None)
        return {"loud": loud, "normal": own or normal or quiet, "quiet": quiet}

    @staticmethod
    def _rule_level(rule):
        """The level a style rule comes to; the pop-up borrows looks this window does not offer."""
        if rule.level:
            return rule.level
        if rule.like or rule.shift:
            return "loud" if rule.like or rule.shift > 0 else "quiet"
        for styles in LEVEL_STYLES.values():
            if rule.style in (styles[0], styles[2]):
                return "loud" if rule.style == styles[0] else "quiet"
        return "loud" if style_rank(rule.style)[1] >= 4 else "normal"

    def overruled(self, drop):
        """Where FilterBlade decides about a drop before the player's rule for it can (exotic bases), "" when it does
        not: the window then says why nothing changes."""
        if self.mode == "build" or drop.why == "rule":
            return ""
        item = drop.item
        meant = any(rule.enabled and (item.base in rule.bases or not rule.bases and item.item_class in rule.classes
                                      and not rule.defence and item.base not in rule.keep_bases)
                    and (not rule.rarities or item.rarity in rule.rarities) for rule in self.owner.layer.rules)
        block = self.built.verdict(item).block if meant else None
        return explain(block, self.language)[1] if block is not None and block.section < SECTION_NUMBER else ""

    def set_level(self, drop, level, scope="base", **extras):
        """How the drop, its class or its rarity shall lie from now on."""
        if self.locked(drop):
            return False
        if self.mode == "build":
            rule = self.plan_rule_for(drop.item, scope, level)
            if rule is None:
                return False
            rule = replace(rule, **extras)
            return self.change(lambda plan: plan.put(rule), key=f"level:{rule.key()}:{level}" if extras else "")
        return self._set_layer_level(drop.item, level, scope)

    def plan_rule_for(self, item, scope, level):
        """rule_for over the FilterBlade filter at hand: a class that goes leaves its best bases."""
        rule = rule_for(item, scope, level)
        if rule is None or scope != "class" or level != "hide":
            return rule
        source = self.source()
        keep, drop = best_to_keep(item, self.owner.document(source) if source is not None else None)
        return replace(rule, keep=keep, drop=drop)

    @staticmethod
    def kept_by(rule):
        """The best bases a class rule leaves alone."""
        return rule.keep if isinstance(rule, ItemRule) else rule.keep_bases

    @staticmethod
    def _about(item, scope):
        """An empty rule over FilterBlade for this item, its class or its rarity."""
        gear = item.item_class in GEAR_CLASSES or item.item_class in RARITY_CLASSES and item.rarity in GEAR_RARITIES
        rarities = ("Unique",) if item.rarity == "Unique" else GEAR_RARITIES if gear else ()
        if scope == "rarity":
            return Rule("", classes=GEAR_CLASSES, rarities=(item.rarity,), endgame=False)
        if scope == "class":
            return Rule("", classes=(item.item_class,), rarities=rarities, endgame=False)
        return Rule("", bases=(item.base,), rarities=rarities, endgame=False)

    def _level_rule(self, item, level, scope):
        """The rule over FilterBlade that lays an item like this; None where no look of the filter does."""
        rule = self._about(item, scope)
        if level == "hide":
            keep, drop = best_to_keep(item, self.built.source) if scope == "class" else ((), ())
            return replace(rule, kind="hide", keep_bases=keep, drop_bases=drop)
        block = self._blocks(item).get(level)
        if level == "normal":  # what FilterBlade hides comes back in the look of its kind
            return replace(rule, kind="show", style=block.style if block is not None else "")
        if block is None:
            return None
        return replace(rule, kind="style", style=block.style, look=f"{block.type_path}|{block.tier}", level=level)

    def _set_layer_level(self, item, level, scope):
        own = SourceView.of(self.built.plain).verdict(item, self.built.settings.area_level)
        rule = None
        if level != "normal" or own.shown is False:  # FilterBlade's own look needs no rule
            rule = self._level_rule(item, level, scope)
            if rule is None:
                return False
        about = self._about(item, scope)
        with self.layer_step() as layer:
            rules = [old for old in layer.rules if (old.classes, old.bases, old.rarities, old.defence, old.min_stack)
                     != (about.classes, about.bases, about.rarities, "", None)]
            self.owner.set_rules(rules + ([rule] if rule is not None else []))
        self.rules_changed()
        return True

    def rules(self):
        rules = self.plan.rules if self.mode == "build" else self.owner.layer.rules
        return list(reversed(rules))

    def rule_of(self, drop):
        return next((rule for rule in self.rules() if drop.why == "rule" and rule.id == drop.rule), None)

    def rule_title(self, rule):
        """"Amulets leise", "Wands weg"."""
        if isinstance(rule, ItemRule):
            return f"{plan_rule_words(rule, self.language)} {words(LEVEL_WORDS[rule.level], self.language)}"
        level = {"hide": "hide", "show": "normal"}.get(rule.kind) or self._rule_level(rule)
        return f"{describe_rule(rule, self.language)} {words(LEVEL_WORDS[level], self.language)}"

    def rule_base(self, rule):
        """A base the rule is about, for its picture."""
        if isinstance(rule, ItemRule):
            if rule.scope == "rarity":
                return "Slipstrike Vest"
            if rule.scope == "class":
                return sample_base(rule.names[0]) if rule.names[0] in GEAR_CLASSES else rule.names[0]
            return next((name for name in rule.names if item_art(name)), rule.names[0])
        example = rule_example(rule)
        return example.base if example is not None else ""

    def rule_example(self, rule):
        """A base the rule of a hit is about that can lie among the loot: of a class without gear its best one."""
        base = self.rule_base(rule)
        if base_info(base) or not isinstance(rule, ItemRule) or rule.scope != "class":
            return base
        found = sorted(bases_of_class(rule.names[0]), key=lambda name: -(base_info(name)[2] or 0))
        return next((name for name in found if item_art(name)), found[0] if found else base)

    def toggle(self, rule):
        if self.mode == "build":
            return self.change(lambda plan: setattr(next(old for old in plan.rules if old.id == rule.id), "enabled",
                                                    not rule.enabled))
        with self.layer_step():
            rule.enabled = not rule.enabled
            self.owner.write()
        self.rules_changed()
        return True

    def take_back(self, rule):
        if self.mode == "build":
            return self.change(lambda plan: plan.drop(rule.id))
        with self.layer_step():
            self.owner.remove_rule(rule)
        self.rules_changed()
        return True

    # -------------------------------------------------------------------------------------- saving

    def file_name(self):
        """The name the game lists the filter under: the file written, else the one to be written."""
        if self.mode == "adjust":
            source = self.owner.source(self.sources)
            return self.owner.in_game()[0] or (f"{source.name} (Runbook)" if source is not None else "")
        if self.plan.written:
            return Path(self.plan.written).stem
        folder = self.owner.folder()
        return plan_path(folder, self.plan.name, self.plan).stem if folder is not None else self.plan.name

    def saved(self):
        """Whether the file in the game folder is the filter shown."""
        if self.mode == "adjust":
            target = self.owner.target()
            return target is not None and (target.in_place or bool(self.owner.layer.written))
        return bool(self.plan.written and self.result and self.result.saved)

    @property
    def in_place(self):
        """Whether the rules go into the filter itself, a local one."""
        target = self.owner.target() if self.mode == "adjust" else None
        return target is not None and target.in_place

    def in_game(self):
        """Whether the game has chosen this filter."""
        if self.mode == "adjust":
            return self.owner.in_game()[1]
        written = self.plan.written
        return bool(written) and active_filter(self.owner.folder()) in (Path(written).stem, Path(written).name)

    def rename(self, name):
        """Another name for the plan's filter; the file of the old name stays where it is. The name of the filter with
        the FilterBlade rules is taken: both are the Runbook's, so one would overwrite the other."""
        name = " ".join(name.split())
        if not name:
            return False
        taken = Path(self.owner.layer.written).stem if self.owner.layer.written else ""
        if name.casefold() == taken.casefold() or name.casefold().endswith("(runbook)"):
            name += " 2"

        def edit(plan):
            plan.name, plan.written = name, ""

        return self.change(edit)

    def choose_source(self, key):
        """The FilterBlade filter below the plan; "own" for the Runbook's own look."""
        return self.change(lambda plan: setattr(plan, "source", key))

    def write(self):
        """Write the filter into the game folder: the plan's beside the FilterBlade filter, a file someone else made is
        never touched and the Runbook's last ones are kept (poe2_item_filter_build.write_plan). Returns the path."""
        if self.mode == "adjust":
            path = self.owner.write()
            self.changed("saved")
            return Path(path)
        if self.trouble == "locked":
            raise PermissionError(words(LOCKED, self.language))
        folder = self.owner.folder()
        if folder is None:
            raise FileNotFoundError("Path of Exile 2")
        result = self.results.get("build")
        if result is None or result.built is None or result.ticket != self.wanted:
            self.prices = self.prices or trade_prices(self.path.parent, self.owner.app)
            source, built = self._build(Plan.from_dict(self.plan.dump()))
            result = _Result(self.wanted, "build", built, tuple(roll_loot(built, self.seeds["build"])), source)
            self.results["build"] = result
        with self.owner.writing:  # ItemFilter.renew_plan may be at the same file
            path = write_plan(self.plan, result.built, folder, self.owner.backups, result.source)
            self._save()
        result.saved = True
        self.sources = self.owner.sources()
        self.changed("saved")
        return path

    def listed(self, limit=3):
        """The names the game lists, this filter first, for the last page."""
        names = [self.file_name(), *(source.name for source in self.owner.sources())]
        return list(dict.fromkeys(name for name in names if name))[:limit]

    def close(self):
        """The window is gone: a build still running ends unheard."""
        self.closed, self.changed = True, lambda _what: None


def drop_art(drop):
    return item_art(drop.item.base, drop.item.item_class)
