"""What the pages of the Blueprint planner share: the base of its tabs, round buttons, letters that fit their place and
the picture of an item."""

import re

from poe2_atlas_looks import fit_money, measure, wrap_money
from poe2_build_art import item_art_ref
from poe2_build_loadout_ui import GEAR_EXAMPLES, GEAR_SILHOUETTES
from poe2_build_tree_ui import PATH_LABELS
from poe2_language import display_label
from poe2_mod_icons import sign_icon
from poe2_overlay_theme_art import mix_color
from poe2_sheet import Tab

SHARP = 190  # pixels: the art of skills and passives has 64, drawn larger it only gets blurred
PLACE_SIGNS = {"main": "sword", "off": "shield"}


class PlanTab(Tab):
    """What a tab of the Blueprint planner has to offer the window (poe2_blueprint_window):

    build()                             its panels, once, when it first shows
    refresh()                           draws them again: another phase, a tick, a character read in; never a new build,
                                        language or theme, which make new tabs
    reveal(section, target, tree_scope) a link of the HUD lands here: section "craft", "skills" or "passives", target a
                                        slot, a gem or a passive, tree_scope "main", "weaponSet1", "weaponSet2" or
                                        "ascendancy". True when the tab shows it, False sends the link to the editor.

    What it reads is self.owner.data (poe2_blueprint_data.BlueprintData) at self.owner.phase; what it can ask the
    window for stands in BlueprintWindow's docstring."""

    @property
    def phase(self):
        return self.owner.data.phases[self.owner.phase]

    def reveal(self, section, target=None, tree_scope=None):
        return False


# Letters and buttons -----------------------------------------------------------------------------------------------

def fitting(sheet, text, size, least, room, lines=1, weight="bold"):
    """(size, lines): the largest size that keeps the text in so many lines and its longest word whole."""
    while True:
        font = sheet.font(size, weight)
        rows = wrap_money(sheet, font, text, room)
        if size <= least or len(rows) <= lines and all(measure(sheet, font, row) <= room for row in rows):
            return size, min(lines, len(rows))
        size -= 1


SENTENCE_END, CLAUSE_END = re.compile(r"(?<=[.!?])\s"), re.compile(r"\s[–—-]\s|[,;:]\s")


def brief(sheet, font, text, room, lines):
    """What of a text fits in so many lines and is still whole: its first sentences, else its first clauses. Only one
    without any ends at a word with "…"."""
    text = " ".join(text.split())

    def fits(part):
        return len(wrap_money(sheet, font, part, room)) <= lines
    if fits(text):
        return text
    for ends in (SENTENCE_END, CLAUSE_END):
        for spot in reversed([match.start() for match in ends.finditer(text[:400])]):
            part = text[:spot].rstrip(" ,;:–—-")
            if len(part.split()) >= 3 and fits(part):
                return part
    words = text[:400].split()
    while len(words) > 1 and not fits(" ".join(words) + " …"):
        words.pop()
    return " ".join(words).rstrip(",;:–-") + " …"


def cut_words(sheet, x, y, text, size, room, limit, weight="normal", fill=None, tags=()):
    """Sheet.words that stays in its room whatever the words: a single one too long for a line ends with "…"."""
    font, said = sheet.font(size, weight), [*sheet.said, text]
    lines = wrap_money(sheet, font, text, room)
    if len(lines) > limit:
        rest = " ".join(text.split())
        for line in lines[:limit - 1]:
            rest = rest[len(line):].lstrip()
        lines = [*lines[:limit - 1], rest]
    for line in lines:
        y = sheet.words(x, y, fit_money(sheet, font, line, room), size, weight, fill, tags=tags)
    sheet.said[:] = said
    return y


def pill(sheet, x0, y, x1, text, command, *, over=None, tone="plain", height=46, size=13, sign=""):
    """Sheet.button on a colour of its own, its letters as large as they fit; returns the bottom."""
    px, over = sheet.px, over or sheet.ground
    fill, ink = sheet.tone(tone, over)
    ident, bottom, middle = f"pill{len(sheet.said)}", y + px(height), (x0 + x1) / 2
    sheet.said.append(text)
    size, _lines = fitting(sheet, text, size, 9, x1 - x0 - px(24) - (px(26) if sign else 0))
    font = sheet.font(size, "bold")
    sheet.paint.box(x0, y, x1, bottom, px(height) / 2, fill, over=over, tags=(ident,))
    if sign:
        sheet.paint.image(sign_icon(sheet, sign, px(18), ink), middle + measure(sheet, font, text) / 2 + px(5),
                          (y + bottom) / 2, tags=(ident,))
        middle -= px(13)
    sheet.create_text(round(middle), round((y + bottom) / 2), text=text, fill=ink, font=font, tags=(ident,))
    sheet.click(ident, command)
    return bottom


def pill_width(sheet, text, size=13, sign=""):
    return measure(sheet, sheet.font(size, "bold"), text) + 2 * sheet.px(24) + (sheet.px(26) if sign else 0)


# Items -------------------------------------------------------------------------------------------------------------

def shown_name(item):
    """A unique by its name, everything else by its base: a rare's own name tells nobody what it is."""
    return item.name if item.rarity in ("unique", "relic") else item.base or item.name


def wish(text):
    """A modifier the guide looks for, without its place for a number: "#% increased Evasion" -> "Increased Evasion",
    "+# to maximum Life" -> "Maximum Life", "Adds # to # Physical Damage" -> "Adds Physical Damage". Another one in the
    middle stays as "…"."""
    text = re.sub(r"# (?:to|bis) # |#% of ", "", text)
    text = text.removeprefix("+").removeprefix("#%").removeprefix("#").strip().removeprefix("to ").replace("#", "…")
    return text[:1].upper() + text[1:]


SMALL_WORDS = frozenset("a an and as at by for from in of on or per the to when while with".split())


def title_words(text):
    """An English modifier with the client's capitals: "Trap gem levels" -> "Trap Gem Levels"."""
    return " ".join(word if index and word in SMALL_WORDS else word[:1].upper() + word[1:]
                    for index, word in enumerate(text.split(" ")))


def slot_kind(slot):
    """"main2" -> "main", "ring1" -> "ring", "lifeFlask" and "flask1" -> "life"."""
    if slot in ("lifeFlask", "flask1"):
        return "life"
    if slot in ("manaFlask", "flask2"):
        return "mana"
    return re.sub(r"\d+$", "", slot)


def item_art(sheet, item, x, y, size, over, *, shade=1.0, tags=()):
    """The picture of an item; the few without one show the sign of their place."""
    if item.icon:
        sheet.art(item.icon, x, y, size, shade=shade, tags=tags)
    else:
        place_sign(sheet, item.slot, x, y, size * .55, over, shade=shade, tags=tags)


def place_sign(sheet, slot, x, y, size, over, *, shade=1.0, tags=()):
    """The sign of a place in the gear."""
    kind = slot_kind(slot)
    if kind in PLACE_SIGNS:
        ink = mix_color(over, sheet.owner.palette.text, .45 * shade)
        sheet.paint.image(sign_icon(sheet, PLACE_SIGNS[kind], round(size), ink), x, y, tags=tags)
        return
    shape = GEAR_SILHOUETTES.get(slot) or GEAR_SILHOUETTES.get(kind)
    sheet.art(f"assets/ui/icon_{shape}.png" if shape else item_art_ref(GEAR_EXAMPLES.get(kind, "")), x, y, size,
              shade=.8 * shade, tags=tags)


def set_name(owner, number):
    """Weapon set "I" or "II" in the reader's language."""
    return display_label(PATH_LABELS[f"weaponSet{len(number)}"], owner.language)


def code_chip(owner):
    """Where a player finds the code of the own character."""
    return {"text": owner.text("Woher bekomme ich den Code?", "Where do I get the code?"), "tip": (
        owner.text("Dein Charakter als Code", "Your character as a code"), owner.text(
            "In Path of Building 2: Import/Export Build › Generate › Copy. Oder auf poe.ninja bei deinem Charakter den "
            "Code für Path of Building kopieren.",
            "In Path of Building 2: Import/Export Build › Generate › Copy. Or copy the Path of Building code at your "
            "character on poe.ninja."))}
