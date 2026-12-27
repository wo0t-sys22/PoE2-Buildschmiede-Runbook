"""What the Atlas planner's page is made of: its words, its measures and the pieces its sheets draw.

The page (poe2_atlas_page) and the farm goals above it (poe2_atlas_goals) draw on one kind of sheet, PageSheet: the
workbench's Sheet (poe2_sheet) on which a piece may lie on a card, on the lighter block of the current step or on a
tile. Measures says how large everything is between the small window and the full one.
"""

from __future__ import annotations

import re
from contextlib import contextmanager

from poe2_atlas_looks import draw_money, linespace, measure, measure_money, wrap_money
from poe2_atlas_strategy_ui import TABLET_GENERIC, text as strategy_text
from poe2_atlas_tree import MAIN_TREE
from poe2_atlas_tree_ui import text as page_text
from poe2_build_art import build_icon, snug_icon
from poe2_farming_strategies import game_language
from poe2_language import display_label
from poe2_mod_icons import sign_icon
from poe2_overlay_theme_art import mix_color
from poe2_sheet import ART_LIMIT, DONE_FILL, GOOD, Sheet

WANTED, WANTED_CHIP = "#a9a9ff", "#34385a"  # a required modifier, in the game's blue
LOW, MIDDLE, DEAR = GOOD, "#d8c58a", "#eeb078"  # the price levels and the budget of a strategy
LEVEL_INKS = {"low": LOW, "mid": MIDDLE, "high": DEAR}
MOODS = {"top": "#8fc97a", "good": "#b9c65c", "warn": "#e0b060", "bad": "#e8907f"}  # how a map suits the farm
BAR = "#8fb35f"  # the pits of a map
ROUTE, PLANNED = "#d08a5e", "#7d6a4a"  # links in the small trees: set in the game, planned
OPEN_MARK = "#d9604f"  # the question mark of an open choice, as the tree marks it

TEXT = {
    "title": ("Atlas-Planer", "Atlas-Planer", "Atlas planner"),
    # The head
    "find": ("Das willst du finden", "Das willst du finden", "What you want to find"),
    "other_goals": ("Andere Ziele", "Andere Ziele", "Other goals"),
    "back": ("Zurück zum Farmplan", "Zurück zum Farmplan", "Back to the farm plan"),
    "back_short": ("Farmplan", "Farmplan", "Farm plan"),
    "free_plan": ("Eigener Baum", "Eigener Tree", "My own tree"),
    "own_tree": ("Ein Klick setzt einen Knoten, noch ein Klick nimmt ihn weg.",
                 "Ein Klick setzt eine Node, noch ein Klick nimmt sie weg.",
                 "A click sets a node, another one takes it away."),
    "more_farms": ("+{count} weitere", "+{count} weitere", "+{count} more"),
    "apply": ("Übernehmen", "Übernehmen", "Apply"),
    "apply_goal": ("Der Vorschlag wird dein eigener Baum.", "Der Vorschlag wird dein eigener Tree.",
                   "The suggestion becomes your own tree."),
    "apply_again": ("Du hast einen Baum geändert. Das stellt die Bäume dieses Farmziels wieder her.",
                    "Du hast einen Tree geändert. Das stellt die Trees dieses Farmziels wieder her.",
                    "You changed a tree. This brings back the trees of this farm goal."),
    "source": ("Angaben: {status}", "Angaben: {status}", "Source: {status}"),
    "applied": ("übernommen", "übernommen", "applied"),
    "all_trade": ("Alles auf Trade", "Alles auf Trade", "All on Trade"),
    "round": ("Nächste Runde", "Nächste Runde", "Next round"),
    "round_tip": ("Wegstein, Tafeln und Map stehen wieder offen, Bäume und Meister bleiben.",
                  "Waystone, Tablets und Map stehen wieder offen, Trees und Master bleiben.",
                  "Waystone, Tablets and map are open again, trees and master stay."),
    "pick_farm": ("Farmziel wählen", "Farmziel wählen", "Pick a farm goal"),
    # The three columns and their steps
    "learn": ("Verstehen", "Verstehen", "Understand"),
    "get": ("Besorgen", "Besorgen", "Gather"),
    "go": ("Loslegen", "Loslegen", "Start"),
    "step_atlas": ("Atlasbaum", "Atlas Tree", "Atlas Tree"),
    "step_league": ("Liga-Baum", "League Tree", "League Tree"),
    "step_master": ("Meister", "Master", "Master"),
    "step_waystone": ("Wegstein", "Waystone", "Waystone"),
    "step_tablets": ("Tafeln", "Tablets", "Tablets"),
    "step_map": ("Map", "Map", "Map"),
    "step_city": ("Stadt-Map", "City Map", "City map"),
    "league_of": ("Liga-Baum · {tree}", "League Tree · {tree}", "League Tree · {tree}"),
    "set_of": ("{count} / {total} gesetzt", "{count} / {total} gesetzt", "{count} / {total} set"),
    "points_of": ("{count} / {total} Punkte", "{count} / {total} Punkte", "{count} / {total} points"),
    "choices_of": ("{count} / {total} Wahlen", "{count} / {total} Choices", "{count} / {total} choices"),
    "tiers": ("T16 oder T15", "T16 oder T15", "T16 or T15"),
    "tier": ("Stufe {tier}", "T{tier}", "T{tier}"),
    "map_do": ("wählen, öffnen", "wählen, öffnen", "pick, open"),
    "tick": ("Im Spiel erledigt?", "Im Spiel erledigt?", "Done in the game?"),
    "tick_tip": ("Ein Klick hakt es ab, noch ein Klick öffnet es wieder.",
                 "Ein Klick hakt es ab, noch ein Klick öffnet es wieder.",
                 "A click ticks it off, another one opens it again."),
    "step_tip": ("Ein Klick hebt es hervor, der Kreis davor hakt es ab.",
                 "Ein Klick hebt es hervor, der Kreis davor hakt es ab.",
                 "A click points it out, the circle before it ticks it off."),
    "need_apply": ("Erst übernehmen: Dann gelten Bäume und Meister dieser Strategie.",
                   "Erst übernehmen: Dann gelten Trees und Master dieser Strategie.",
                   "Apply it first: then this strategy's trees and master count."),
    "empty_tree": ("In diesem Baum ist noch nichts gesetzt.", "In diesem Tree ist noch nichts gesetzt.",
                   "Nothing is set in this tree yet."),
    "empty_master": ("Noch keine Wahl beim Meister.", "Noch keine Choice beim Master.",
                     "No choice of the master yet."),
    # Trees
    "open_choice": ("Wahl offen", "Wahl offen", "Open choice"),
    "clear_ask": ("Wirklich leeren?", "Wirklich leeren?", "Really clear it?"),
    "overview": ("Übersicht", "Übersicht", "Overview"),
    "set_on": ("Gesetzt, weiter", "Gesetzt, weiter", "Set, go on"),
    "up_next": ("Als Nächstes", "Als Nächstes", "Up next"),
    "tools": ("Punkte, Ziele, Zoom", "Punkte, Ziele, Zoom", "Points, goals, zoom"),
    "tools_tip": ("Punkte und Vorschlag ändern, ein Ziel für diesen Baum wählen, zoomen.",
                  "Punkte und Vorschlag ändern, ein Ziel für diesen Tree wählen, zoomen.",
                  "Change points and suggestion, pick a goal for this tree, zoom."),
    "points": ("Punkte", "Punkte", "Points"),
    "points_tip": ("Der Vorschlag wird für so viele Punkte geplant.",
                   "Der Vorschlag wird für so viele Punkte geplant.",
                   "The suggestion is planned for this many points."),
    "changes": ("Was sich dadurch ändert", "Was sich dadurch ändert", "What this changes"),
    "change_nodes": ("{taken} Knoten weg, {added} dazu", "{taken} Nodes weg, {added} dazu",
                     "{taken} nodes out, {added} in"),
    "change_more": ("und {count} weitere", "und {count} weitere", "and {count} more"),
    "zoom": ("Ansicht", "Ansicht", "View"),
    "zoom_hint": ("Mausrad zoomt, Ziehen verschiebt, ein Klick wählt. Wo die Seite scrollt: Strg und Mausrad.",
                  "Mausrad zoomt, Ziehen verschiebt, ein Klick wählt. Wo die Seite scrollt: Strg und Mausrad.",
                  "The wheel zooms, dragging pans, a click picks. Where the page scrolls: Ctrl and the wheel."),
    "plan": ("Im Spiel setzen", "Im Spiel setzen", "Set it in the game"),
    "plan_tip": ("Gezählt wird, was du im Spiel gesetzt hast. Golden umrandet ist geplant, orange ist gesetzt.",
                 "Gezählt wird, was du im Spiel gesetzt hast. Golden umrandet ist geplant, orange ist gesetzt.",
                 "Counts what you have set in the game. A golden frame is planned, orange is set."),
    "tree_done": ("Alles gesetzt", "Alles gesetzt", "All set"),
    "one_back": ("Letzten zurück", "Letzten zurück", "Undo the last"),
    "none_back": ("Von vorn", "Von vorn", "From the start"),
    "suggested": ("Vorschlag", "Vorschlag", "Suggestion"),
    "pick_goal": ("Ziel wählen", "Ziel wählen", "Pick a goal"),
    "goal_of": ("Ziel für diesen Baum", "Ziel für diesen Tree", "Goal of this tree"),
    "other_league": ("Anderer Liga-Baum", "Anderer League Tree", "Another League Tree"),
    "fits_too": ("Passt dazu", "Passt dazu", "Goes with it"),
    "adopted": ("Der Vorschlag ist jetzt dein eigener Baum.", "Der Vorschlag ist jetzt dein eigener Tree.",
                "The suggestion is now your own tree."),
    "budget_set": ("Vorschläge für {points} neu geplant.", "Vorschläge für {points} neu geplant.",
                   "Suggestions planned again for {points}."),
    "fits": ("{score} · passt zu {goal}", "{score} · passt zu {goal}", "{score} · fits {goal}"),
    "picks": ("{ok}/{total} Wahlen ✓", "{ok}/{total} Choices ✓", "{ok}/{total} choices ✓"),
    "picks_open": ("{ok}/{total} Wahlen · {open} offen", "{ok}/{total} Choices · {open} offen",
                   "{ok}/{total} choices · {open} open"),
    "no_goal_nodes": ("nur Strategie-Knoten", "nur Strategie-Nodes", "only the strategy's nodes"),
    "generic": ("Vorschlag: {goal}", "Vorschlag: {goal}", "Suggestion: {goal}"),
    "generic_tip": ("Die Strategie legt hier nur einzelne Knoten fest. Für den Rest passt dieses Ziel allgemein.",
                    "Die Strategie legt hier nur einzelne Nodes fest. Für den Rest passt dieses Ziel allgemein.",
                    "The strategy only sets single nodes here. For the rest this goal fits in general."),
    "wanted_option": ("Diese Wahl passt zum Ziel.", "Diese Choice passt zum Ziel.", "This choice fits the goal."),
    "drop_node": ("Knoten wegnehmen", "Node wegnehmen", "Take the node away"),
    # Waystone and Tablets
    "best_waystone": ("T16 oder T15 mit 8 Mods", "T16 oder T15 mit 8 Mods", "T16, or T15 with 8 mods"),
    "waystone_note": ("Eine Farming-Strategie nennt Stufe und Werte deines Wegsteins.",
                      "Eine Farming-Strategie nennt Tier und Werte deines Waystones.",
                      "A farming strategy names tier and values of your Waystone."),
    # What the two searches of the Waystone take, as one search cannot ask for "T16, or T15 with 8 mods".
    "searches": ("Trade sucht Stufe {tier}. Die kopierte Suche zeigt im Lager Stufe {least} und {tier}: "
                 "eine Stufe {least} nur mit 8 Mods nehmen.",
                 "Trade sucht T{tier}. Die kopierte Suche zeigt im Stash T{least} und T{tier}: "
                 "ein T{least} nur mit 8 Mods nehmen.",
                 "Trade looks for T{tier}. The copied search shows T{least} and T{tier} in the stash: "
                 "take a T{least} only with 8 mods."),
    "searches_one": ("Trade und die kopierte Suche nehmen nur Stufe {tier}.",
                     "Trade und die kopierte Suche nehmen nur T{tier}.",
                     "Trade and the copied search take T{tier} only."),
    "searches_from": ("Trade und die kopierte Suche nehmen Stufe {tier} und höher.",
                      "Trade und die kopierte Suche nehmen T{tier} und höher.",
                      "Trade and the copied search take T{tier} and higher."),
    "wanted_tip": ("Diese Werte stehen oben auf dem Wegstein. Jeder Präfix und Suffix gibt Wegstein-Chance und einen "
                   "davon.", "Diese Werte stehen oben auf dem Waystone. Jeder Prefix und Suffix gibt Waystone Chance "
                   "und einen davon.", "These values stand on top of the Waystone. Every prefix and suffix grants "
                   "Waystone chance and one of them."),
    "wanted_first": ("Der Stern zählt am meisten.", "Der Stern zählt am meisten.", "The star counts most."),
    "wanted_not": ("Durchgestrichen bringt hier wenig.", "Durchgestrichen bringt hier wenig.",
                   "What is struck through does little here."),
    "trade": ("Trade", "Trade", "Trade"),
    "copy": ("Suche kopieren", "Suche kopieren", "Copy search"),
    "craft": ("Selbst craften", "Selbst craften", "Craft it"),
    "last": ("{count} Tafeln reichen {uses} Maps", "{count} Tablets reichen {uses} Maps",
             "{count} Tablets last {uses} maps"),
    "last_tip": ("Preis für alle {count} Tafeln zusammen.", "Preis für alle {count} Tablets zusammen.",
                 "The price of all {count} Tablets together."),
    # A strategy's unique Tablet lasts a single map, and there is no price of it.
    "last_unique": ("{count} Tafeln reichen {uses} Maps, das Unique 1",
                    "{count} Tablets reichen {uses} Maps, das Unique 1",
                    "{count} Tablets last {uses} maps, the unique 1"),
    "unique_tip": ("Das Unique brauchst du für jede Map neu. Sein Preis fehlt in der Summe.",
                   "Das Unique brauchst du für jede Map neu. Sein Preis fehlt in der Summe.",
                   "You need the unique anew for every map. Its price is missing in the sum."),
    "per_map_unique": ("je Map + Unique", "je Map + Unique", "per map + unique"),
    "per_map": ("je Map", "je Map", "per map"),
    "per_tablet": ("je Tafel", "je Tablet", "per Tablet"),
    "one_per_map": ("{count} je Map", "{count} je Map", "{count} per map"),
    "required": ("Pflicht", "Pflicht", "Required"),
    "city_on": ("Stadt-Map: 4. Tafel", "City Map: 4. Tablet", "City map: 4th Tablet"),
    "rare_blocked": ("Selten geht noch nicht", "Rare geht noch nicht", "Rare not possible yet"),
    "no_plan": ("Wähle ein Farmziel: dann steht hier, was in den Kartenapparat gehört.",
                "Wähle ein Farmziel: dann steht hier, was ins Map Device gehört.",
                "Pick a farm goal: then this says what goes into the Map Device."),
    # Maps
    "most_pits": ("Am meisten {mechanic}-Gruben", "Am meisten {mechanic}-Pits", "Most {mechanic} pits"),
    "city_pits": ("Stadt-Maps nach {mechanic}-Gruben", "City Maps nach {mechanic}-Pits",
                  "City maps by {mechanic} pits"),
    "best_maps": ("Die besten Maps", "Die besten Maps", "The best maps"),
    "map_tips": ("Map-Tipps", "Map-Tipps", "Map tips"),
    "any_map": ("Map wählen", "Map wählen", "Pick a map"),
    "map_note": ("Ohne Strategie passt jede Map; eine Farming-Strategie nennt die besten.",
                 "Ohne Strategie passt jede Map; eine Farming-Strategie nennt die besten.",
                 "Without a strategy any map will do; a farming strategy names the best."),
}


def text(key, language, **values):
    if key not in TEXT:
        return page_text(key, language, **values)
    return display_label(TEXT[key], language).format(**values)


def step_name(step, language):
    return text(f"step_{step}", language)


def tree_title(owner, key):
    """"Atlas Tree", "League Tree · Abyss"."""
    if key == MAIN_TREE:
        return step_name("atlas", owner.language)
    return text("league_of", owner.language, tree=owner.tree.tree_name(key, owner.language))


# Where a long German compound may break.
JOINT = re.compile(r"((?:heit|keit|schaft|\w{3}ung|\w{2}ion)s)(?=[a-zäöü]{4})")

SMALL_WORDS = {"of", "from", "for", "to", "in", "the", "a", "an", "and", "with", "your", "on", "von", "der", "die",
               "das", "in", "im", "zu", "für", "mit", "und", "auf", "chance", "are", "have", "werden"}


# The game writes "1 additional Shrines"; on a sign one is one.
ONE = {"Essences": "Essence", "Rogue Exiles": "Rogue Exile", "Strongboxes": "Strongbox", "Shrines": "Shrine",
       "Azmeri Spirits": "Azmeri Spirit", "Essenzen": "Essenz", "Abtrünnige Verbannte": "Abtrünniger Verbannter",
       "Tresore": "Tresor", "Schreine": "Schrein", "Azmeri-Geister": "Azmeri-Geist"}


def choice_label(tree, ident, option, language, limit=24):
    """The picked option of a choice node as a short text: "Ulaman", "+25 % Effectiveness …"."""
    line = tree.option_text(ident, option, language).split(" / ")[0]
    percent = "%" if language == "en" else " %"
    line = re.sub(r"^(\d+) ?% (?:increased|additional|erhöhte[rsnm]?|zusätzliche[rsnm]?) ", rf"+\1{percent} ", line)
    line = re.sub(r"^(\d+) (?:additional|zusätzliche[rsnm]?) ", r"+\1 ", line)
    if line.startswith("+1 "):
        line = "+1 " + ONE.get(line[3:], line[3:])
    if len(line) <= limit:
        return line
    words = line.split()
    while len(words) > 1 and (len(" ".join(words)) > limit - 2 or words[-1].casefold() in SMALL_WORDS):
        words.pop()
    return " ".join(words) + " …"


class Measures:
    """How large the page draws: between the small window (1280 × 800) and the full one (1920 × 1040, less the
    desktop's bars) everything grows with it. narrow: too narrow for three columns side by side."""

    def __init__(self, px, width, height):
        unit = px(100) / 100
        self.px = px
        self.narrow = width / unit < 1180
        self.share = 0 if self.narrow else max(0, min(1, (width / unit - 1280) / 600, (height / unit - 750) / 190))
        self.share = max(0, min(1, self.share))

    def at(self, full, small):
        return self.px(small + (full - small) * self.share)

    def font(self, full, small):
        """The points of letters that are so many pixels high in the full and in the small window."""
        return round((small + (full - small) * self.share) * .75)


class PageSheet(Sheet):
    """A sheet of the page: back is the window's colour behind its cards, ground what the next piece lies on."""

    def __init__(self, parent, owner, content, *, ground, back):
        super().__init__(parent, owner, content, ground)
        self.configure(bg=back)
        self.back = back

    def _configured(self, _event):
        """Only the page draws its sheets, each at the width it gives them. Tk tells of the old width while the page
        already draws at the new one: drawn again at that, the trees stood beside their places (22.12.2026)."""

    @contextmanager
    def on(self, fill):
        """What is drawn inside lies on fill."""
        before, self.ground = self.ground, fill
        try:
            yield
        finally:
            self.ground = before

    def lift(self, share=.05):
        """A ground a little lighter than what it lies on."""
        return mix_color(self.ground, self.owner.palette.text, share)

    def ident(self, name="part"):
        """A tag of its own for one piece."""
        self.said.append("")
        return f"{name}{len(self.said)}"

    def tile(self, x0, y0, x1, y1, fill=None, radius=12, tags=()):
        self.paint.box(x0, y0, x1, y1, self.px(radius), fill or self.lift(), over=self.ground, tags=tags)

    def mark_here(self):
        """The last item drawn, for shift()."""
        item = self.create_line(0, 0, 0, 0)
        self.delete(item)
        return item

    def shift(self, mark, dy, until):
        """Moves everything drawn between two marks."""
        for item in range(mark + 1, until):
            self.move(item, 0, round(dy))

    def behind(self, x0, y0, x1, y1, fill, radius=12, tags=()):
        """A tile behind everything drawn so far."""
        ident = self.ident("behind")
        self.paint.box(x0, y0, x1, y1, self.px(radius), fill, over=self.ground, tags=(ident, *tags))
        self.tag_lower(ident)

    # Pictures ---------------------------------------------------------------------------------------------------
    def picture(self, ref, x, y, size, *, circle=False, shade=1.0, tags=()):
        icon = build_icon(self, ref, round(size), circle=circle, shade=shade, limit=ART_LIMIT) if ref else None
        return self.paint.image(icon, x, y, tags=tags)

    def sign(self, name, x, y, size, color=None, tags=()):
        self.paint.image(sign_icon(self, name, max(8, round(size)), color or self.owner.palette.text), x, y, tags=tags)

    def tick(self, x, y, size, tags=()):
        self.paint.disc(x, y, size, DONE_FILL, over=self.ground, tags=tags)
        self.sign("check", x, y, size * .62, GOOD, tags)

    def tablet(self, group, x, y, size, *, tags=()):
        """The picture of a Tablet without its clear edge; a question mark for one of any kind."""
        if group["art"] == TABLET_GENERIC and not group["mechanic"]:
            letters = self.font(max(12, round(size / self.px(100) * 44)), "bold")
            self.create_text(round(x), round(y), text="?", font=letters, fill=self.owner.palette.muted, tags=tags)
        else:
            self.paint.image(snug_icon(self, group["art"], size), x, y, tags=tags)

    # Words ------------------------------------------------------------------------------------------------------
    def width_of(self, words, size, weight="normal"):
        return measure_money(self, self.font(size, weight), words)

    def fitting(self, words, size, room, *, weight="bold", least=10):
        """The largest letters up to size in which the words stand in one line; least where none do."""
        while size > least and self.width_of(words, size, weight) > room:
            size -= 1
        return size

    def line(self, x, middle, words, size, weight="normal", fill=None, *, align="left", tags=()):
        """One line of words around its middle; returns its other end."""
        self.said.append(words)
        anchor = {"left": "w", "right": "e", "center": "center"}[align]
        draw_money(self, round(x), round(middle), words, self.font(size, weight), fill or self.owner.palette.text,
                   anchor=anchor, tags=tags)
        width = self.width_of(words, size, weight)
        return x + width if align == "left" else x - width

    def lines_of(self, words, size, room, weight="bold"):
        return wrap_money(self, self.font(size, weight), words, room)

    def step_of(self, size, weight="normal"):
        return round(linespace(self, self.font(size, weight)) * 1.06)

    def block_words(self, x, middle, words, size, room, *, weight="bold", fill=None, most=2, least=10, high=None,
                    tags=()):
        """Words in at most so many lines (and no higher than high) around their middle, smaller where they need more;
        returns their height."""
        lines = self.lines_of(words, size, room, weight)
        while size > least and (len(lines) > most or any(self.width_of(line, size, weight) > room for line in lines)
                                or high and len(lines) * self.step_of(size, weight) > high):
            size -= 1
            lines = self.lines_of(words, size, room, weight)
        self.said.append(words)
        if any(self.width_of(line, size, weight) > room for line in lines):
            lines = self.lines_of(JOINT.sub(r"\1- ", words), size, room, weight)  # "Sicherheits-", "vorrichtungen"
        step, font = self.step_of(size, weight), self.font(size, weight)
        for index, line in enumerate(lines):
            draw_money(self, round(x), round(middle + (index - (len(lines) - 1) / 2) * step), line, font,
                       fill or self.owner.palette.text, tags=tags)
        return step * len(lines)

    def runs_fit(self, room, parts, size, most, least):
        """(letters, [(x, line, word, weight, colour)]) of runs(): the largest letters up to size with which the words
        stand in at most so many lines, least where none do."""
        while True:
            placed, at, line = [], 0, 0
            space = measure(self, self.font(size), " ")
            for words, weight, color in parts:
                for word in words.split():
                    wide = measure(self, self.font(size, weight), word)
                    if at and at + wide > room:
                        at, line = 0, line + 1
                    placed.append((at, line, word, weight, color))
                    at += wide + space
            if line < most or size <= least:
                return size, placed
            size -= 1

    def runs(self, x, y, room, parts, size, *, most=2, least=10):
        """Words of different weight flowing in lines from y: parts [(words, weight, colour)]; returns the bottom."""
        size, placed = self.runs_fit(room, parts, size, most, least)
        line = placed[-1][1] if placed else 0
        step = round(linespace(self, self.font(size)) * 1.12)
        shown, cut = {}, line >= most
        for at, row, word, weight, color in placed:
            if row < most:
                shown.setdefault((row, weight, color), [at, []])[1].append(word)
        for index, ((row, weight, color), (at, words)) in enumerate(shown.items()):
            end = " …" if cut and index == len(shown) - 1 else ""
            self.create_text(round(x + at), round(y + step * (row + .5)), text=" ".join(words) + end, anchor="w",
                             font=self.font(size, weight), fill=color)
        self.said.extend(words for words, _weight, _color in parts)
        return y + step * min(most, line + 1)

    # Buttons and chips ------------------------------------------------------------------------------------------
    def pill(self, x0, y, x1, label, command, *, tone="plain", size=13, height, sign="", lead=False, tip=None):
        """A round button, height pixels high; the sign stands behind the words, lead: before them. Returns the
        bottom."""
        px = self.px
        fill, ink = self.tone(tone, self.ground)
        ident = self.ident("pill")
        self.paint.box(x0, y, x1, y + height, height / 2, fill, over=self.ground, tags=(ident,))
        extra = px(26) if sign and label else 0
        size = self.fitting(label, size, x1 - x0 - px(24) - extra, least=9)
        width, middle = self.width_of(label, size, "bold"), (x0 + x1) / 2
        left = middle - (width + extra) / 2
        if sign:
            at = middle if not label else left + px(9) if lead else left + width + extra - px(8)
            self.sign(sign, at, y + height / 2, px(19), ink, (ident,))
        if label:
            self.line(left + (extra if lead else 0), y + height / 2, label, size, "bold", ink, tags=(ident,))
        if tip:
            self.tips[ident] = tip
        if command:
            self.click(ident, command)
        return y + height

    def pill_card(self, x0, y0, x1, y1, label, command):
        """A card that only opens something, its words in the middle with an arrow behind them."""
        px, ident = self.px, self.ident("open")
        self.tile(x0, y0, x1, y1, self.ground, 12, tags=(ident,))
        size = self.fitting(label, 12, x1 - x0 - px(40))
        width, middle = self.width_of(label, size, "bold"), (y0 + y1) / 2
        left = (x0 + x1 - width - px(24)) / 2
        self.line(left, middle, label, size, "bold", tags=(ident,))
        self.sign("down", left + width + px(16), middle, px(17), tags=(ident,))
        self.click(ident, command)
        return y1

    def cover(self, ident, x0, y0, x1, y1):
        """A clear pane over a card, so that all of it answers to one tag."""
        self.create_rectangle(x0, y0, x1, y1, fill="", outline="", width=0, tags=(ident, "pane"))

    def round_button(self, x, middle, size, sign, command, tip, *, tone="plain"):
        """A small round button with a sign, centred at x."""
        fill, ink = self.tone(tone, self.ground)
        ident = self.ident("round")
        self.paint.disc(x, middle, size, fill, over=self.ground, tags=(ident,))
        self.sign(sign, x, middle, size * .54, ink, (ident,))
        if tip:
            self.tips[ident] = tip
        self.click(ident, command)

    def value_chip(self, x, middle, name, value, *, height, size=11, tip=None):
        """A chip with a name and its value in the game's blue; returns its right edge."""
        px, ident = self.px, self.ident("value")
        width = self.value_width(name, value, size)
        self.paint.box(x, middle - height / 2, x + width, middle + height / 2, height / 2, self.lift(.07),
                       over=self.ground, tags=(ident,))
        at = self.line(x + px(12), middle, name, size, "bold", tags=(ident,))
        if value:
            self.line(at + px(7), middle, value, size, "bold", WANTED, tags=(ident,))
        if tip:
            self.tips[ident] = tip
        return x + width

    def value_width(self, name, value, size=11):
        px = self.px
        return self.width_of(name, size, "bold") + (self.width_of(value, size, "bold") + px(7) if value else 0) + px(24)

    def rows_of(self, chips, room, size, gap=8):
        """How many rows flow() needs for the chips."""
        rows, used = 1, 0
        for chip in chips:
            width = self.chip_size(chip, size)
            if used and used + width > room + 1:
                rows, used = rows + 1, 0
            used += width + self.px(gap)
        return rows

    def flow(self, x0, x1, y, chips, *, height, start=None, size=11, gap=8):
        """Chips in rows between x0 and x1, the first row from start on; returns the bottom."""
        x, high, gap = x0 if start is None else start, height, self.px(gap)
        for chip in filter(None, chips):
            size_now = size
            while (width := self.chip_size(chip, size_now)) > x1 - x0 and size_now > 8:
                size_now -= 1
            if x + width > x1 + 1 and x > x0:
                x, y = x0, y + high + gap
            self.chip(x, y + high / 2, chip["text"], size=size_now, height=100 * high / self.px(100),
                      **{key: chip[key] for key in ("tone", "command", "tip", "sign", "art", "color", "strike")
                         if key in chip})
            x += width + gap
        return y + high

    def price(self, right, middle, value, note, size, small):
        """"≈ 0,95 [Chaos] je Map" up to right, the note small and quiet; returns the left edge."""
        at = right
        if note:
            at = self.line(right, middle + self.px(2), note, small, fill=self.owner.palette.muted, align="right")
            at -= self.px(7)
        return self.line(at, middle, f"≈ {value}", size, "bold", align="right")

    def bar(self, x0, x1, y, high, share, back):
        self.paint.box(x0, y, x1, y + high, high / 2, back, over=self.ground)
        if share > 0:
            self.paint.box(x0, y, x0 + max(high, (x1 - x0) * min(1, share)), y + high, high / 2, BAR, over=back)


# Shared contents -----------------------------------------------------------------------------------------------------

def budget_chip(entry, language):
    chip = {"text": strategy_text(entry["budget"], language)}
    return {**chip, "tone": "good"} if entry["budget"] == "low" else {**chip, "color": LEVEL_INKS[entry["budget"]]}


def farm_chips(entry, language):
    """A strategy at a glance: its budget, for whom, where."""
    from poe2_atlas_strategy_ui import FORTRESS_ART, region_of
    from poe2_item_actions import trade_closed
    chips = [] if trade_closed() else [budget_chip(entry, language)]
    if entry.get("beginner"):
        chips.append({"text": strategy_text("beginner", language)})
    if entry["pillars"]["location"].get("kind") == "city":
        chips.append({"text": strategy_text("city", language), "art": FORTRESS_ART})
    elif region := region_of(entry, language):
        chips.append({"text": region})
    return chips


def small_tree(sheet, key, x, y, width, height, *, tags=()):
    """A sub-tree in small, as the player has it: orange what is set in the game, golden what is planned."""
    owner = sheet.owner
    state, tree, nodes = owner.state, owner.tree, owner.tree.nodes
    members = tree.members(key)
    xs, ys = [nodes[ident]["x"] for ident in members], [nodes[ident]["y"] for ident in members]
    scale = min(width / max(max(xs) - min(xs), 1), height / max(max(ys) - min(ys), 1))
    middle_x, middle_y = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    places = {ident: (x + (nodes[ident]["x"] - middle_x) * scale, y + (nodes[ident]["y"] - middle_y) * scale)
              for ident in members}
    start = tree.starts[key]
    picked = set(state.allocation_of(key).nodes) | {start}
    placed = state.placed_nodes(key) | {start} if state.is_planned(key) else picked
    unit, faint = sheet.px(100) / 100, sheet.lift(.17)
    for first, second in tree.edges(key):
        both = {first, second}
        color, wide = (ROUTE, 2.2) if both <= placed else (PLANNED, 1.8) if both <= picked else (faint, 1)
        sheet.create_line(*places[first], *places[second], fill=color, width=max(1, wide * unit), tags=tags)
    for ident, (at_x, at_y) in places.items():
        big = nodes[ident].get("kind") != "small"
        dot = (12 if ident == start else 9 if big else 6) * unit
        color = "#f0a860" if ident == start else "#f0c49a" if ident in placed else "#b39a6d" if ident in picked else \
            sheet.lift(.26)
        sheet.paint.disc(at_x, at_y, max(3, dot), color, over=sheet.ground, tags=tags)


def choice_tip(owner, master, ident):
    """(name, what it does, where it stands and which strategies take it) of a master's choice."""
    book, language = owner.book, owner.language
    place = book.position(ident)
    lines = list(book.option_lines(ident, language))
    flavour = book.option(ident).get("flavour", {}).get(game_language(language), "")
    if flavour:
        lines.append(flavour)
    lines.append(strategy_text("place", language, row=place[0], column=place[1]))
    lines += [strategy_text("in", language, name=book.title(entry, language)) for entry in book.strategies_with(ident)
              if entry["pillars"]["master"]["master"] == master]
    return book.option_name(ident, language), "\n".join(lines)


def plain_range(line, language):
    """The roll of a modifier as one reads it: "(35-70)% increased" is "35–70 % increased"."""
    percent = "%" if language == "en" else " %"
    return re.sub(r"\(([\d.,]+)[-–—]([\d.,]+)\)( ?%)?",
                  lambda found: f"{found[1]}–{found[2]}{percent if found[3] else ''}", line)


def tablets_title(owner, view):
    """"3× Abyss Tablet", "4 Tablets"."""
    if len(view["groups"]) == 1:
        return view["groups"][0]["name"]
    return strategy_text("tablet_count", owner.language, count=sum(group["count"] for group in view["groups"]))


def per_map(owner, prices, level):
    """What all the Tablets of a strategy cost per map at a price level, in the unit of poe2_tablets.price_label but
    with two counted digits ("0,95 Chaos"); "" while unknown."""
    from poe2_tablets import chaos_rate, price_label
    total = prices["total"].get(level)
    if not total:
        known = [slot["each"] * slot["count"] for slot in prices["slots"] if slot["each"] is not None]
        total = sum(known)
    if not total:
        return ""
    value, rate = total / prices["uses"], chaos_rate(owner.book.tablets)
    if not rate:
        return price_label(value, owner.book.tablets, owner.language)
    value /= rate
    words = f"{value:.0f}" if value >= 9.95 else f"{value:.1f}" if value >= .995 else f"{value:.2f}"
    if "." in words:
        words = words.rstrip("0").rstrip(".")
    return f"{words if owner.language == 'en' else words.replace('.', ',')} Chaos"
