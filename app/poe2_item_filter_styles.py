"""The Runbook's own looks for a FilterBlade filter: Duo, Neon and Velvet (Fabi's choice, 22.12.2026). No Tk.

A look is a fixed table of kind (currency, uniques, gear ...) by step of worth, 0 (top) to 4 (quiet): text, border
and label colour, size, beam and minimap icon. Which step a block belongs to follows from the name of its FilterBlade
style ("currency_b"), never from its colours: the names are the same in every colour style FilterBlade offers, while
the brightness is not (SUNPRISM swaps currency_a and currency_b).

    edits = style_edits(document, "duo")
    lines = edits.lines(document)      # the recoloured filter, line by line; the document stays as it was
    edits.styled, edits.unknown        # blocks with the new look, blocks of an unknown style that keep theirs
    styled_text(document, "duo")       # the same as one text; "" gives the source back, byte for byte

What a look never touches: a block that names the Divine Orb and the style it shares with the rest of the top
("der Divine Look muss immer bleiben"), Continue blocks, sounds, conditions and whether a block shows or hides.

Some frames say something: red for corrupted items and Waystones above the area, yellow for small rares. FilterBlade
sets them in Continue blocks and gives the label itself no frame then. Where a look adds a frame to such a label it
goes into a Continue block of its own before those (FRAME_TYPE), so the telling frame still has the last word.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from poe2_item_filter import (BOOLEAN, RARITIES, ItemFacts, base_info, class_name, condition_holds,
                              parse_filter)

DIVINE = "Divine Orb"
DEFAULT_STYLE = "duo"  # beside FilterBlade's own, and the look of a filter the Runbook writes without FilterBlade
KINDS = ("currency", "uniques", "gear", "maps", "fragments", "gems", "xeno")
SIZES = (45, 42, 40, 38, 35)  # by step
ICON_SIZES = (0, 1, 1, 2, None)  # the game's 0 is the largest
BEAM_STEPS = 2  # the first steps have a beam of light
ICON_SHAPES = {"currency": "Circle", "uniques": "Star", "gear": "Diamond", "maps": "Square", "fragments": "Hexagon",
               "gems": "Triangle", "xeno": "UpsideDownHouse"}
# Gold and splinters keep the shape FilterBlade marks them with, whatever their kind has.
SHAPES_BY_NAME = (("gold_", "Cross"), ("fragments_splinter", "Kite"))

# FilterBlade's style names by kind and step.
STEPS = {
    "currency": (("currency_a",), ("currency_b",), ("currency_c", "gold_pilehuge"), ("currency_d", "gold_pilelarge"),
                 ("currency_e", "currency_supply2", "currency_supply4", "gold_pilemedium", "gold_pilesmall")),
    "uniques": (("uniques_a",), ("uniques_x", "uniques_b", "uniques_exceptional"), ("uniques_xbossdrop",),
                ("uniques_c",), ()),
    "gear": (("itemproperty_achancing", "itemproperty_aecocraft"),
             ("exotics_btier", "exotics_artifacthigh", "exotics_identifiedmod"),
             ("exotics_ctier", "exotics_artifact", "gear_tieredjewellery", "gear_jewelrare"),
             ("exotics_dtier", "gear_jewelmagic"), ("gear_jewelmagiclow",)),
    "maps": (("maps_specialb",), ("maps_specialc", "maps_regularhighest"), ("maps_regularhigh",),
             ("maps_regularmid",), ("maps_regularlow",)),
    "fragments": (("fragments_a", "fragments_splinter1"), ("fragments_b", "fragments_splinter2"),
                  ("fragments_c", "fragments_splinter3"),
                  ("fragments_d", "fragments_fragdmuted", "fragments_splinter4"),
                  ("fragments_e", "fragments_splinter5")),
    "gems": ((), ("typebased_gems1",), ("typebased_gems2",), (), ("typebased_gems3",)),
    "xeno": (("xeno_a",), ("xeno_b",), ("xeno_c",), ("xeno_d",), ("xeno_e",)),
}
# Blocks without a text colour of their own: the text shows the rarity, or FilterBlade's mark for item level 82. A look
# gives them its label only, and changes size, border, beam and icon where the block has one. They never get larger
# than FilterBlade has them: its sizes 40, 35 and 32 are its ranks of rare bases ("rr").
PLAIN_STEPS = {
    "gear": ((), (), ("itemproperty_becocraft", "itemproperty_bchancing", "gear_jewellery1"),
             ("gear_jewellery2", "gear_highlightedsize", "gear_highlightdrop2", "gear_highlightdrop3",
              "typebased_flaskcharms1high"),
             ("typebased_flaskcharms", "gear_highlight3", "gear_highlight4", "utility_highlight3",
              "utility_highlight4", "gear_unstyled", "gear_weakrare1", "gear_weakrare2", "gear_weakrareleveling1",
              "itemproperty_salvage1", "itemproperty_salvage2", "itemproperty_salvagelvl1")),
}
# Styles that stay as FilterBlade has them: the look of the Divine Orb and the top beside it, the warning for unknown
# items, the game's quest colour, labels made as good as invisible, the frame for item level 82.
KEPT_STYLES = frozenset({"apex_stier", "utility_unknownitem", "typebased_quest", "utility_minimize",
                         "utility_unremarkabledrop", "gear_vendor", "itemproperty_toplevelbased1"})
STYLE_STEPS = {name: (kind, step) for kind, steps in STEPS.items() for step, names in enumerate(steps)
               for name in names}
PLAIN_STYLES = {name: (kind, step) for kind, steps in PLAIN_STEPS.items() for step, names in enumerate(steps)
                for name in names}


@dataclass(frozen=True)
class Style:
    key: str
    names: tuple[str, str, str]  # de, hybrid, en
    lights: dict  # kind -> the game's colour name of beam and minimap icon
    colors: dict  # kind -> per step "text border label alpha-of-the-label", hex
    # Step -> label of the blocks in PLAIN_STEPS, where the kind's own would make a rare ring look like currency.
    plain: dict = field(default_factory=dict)
    # Per step the text of gear that is never rare, where the kind's own reads like the game's yellow of rare items.
    below_rare: tuple[str, ...] = ()

    def look(self, kind, step, name="", rare=True):
        """{"SetTextColor": "9 16 91 255", ...} of a step, in the order FilterBlade writes them. name is FilterBlade's
        style, rare False for a block that never shows a rare item."""
        text, border, label, alpha = self.colors[kind][step].split()
        if kind == "gear" and self.below_rare and not rare:
            text = self.below_rare[step]
        if name in PLAIN_STYLES:
            label = self.plain.get(step, label)
        shape = next((shape for head, shape in SHAPES_BY_NAME if name.startswith(head)), ICON_SHAPES[kind])
        return {"SetFontSize": str(SIZES[step]), "SetTextColor": _rgba(text), "SetBorderColor": _rgba(border),
                "SetBackgroundColor": _rgba(label, alpha),
                "PlayEffect": self.lights[kind] if step < BEAM_STEPS else None,
                "MinimapIcon": None if ICON_SIZES[step] is None else f"{ICON_SIZES[step]} {self.lights[kind]} {shape}"}


def _rgba(color, alpha="255"):
    return " ".join([*(str(int(color[index:index + 2], 16)) for index in (0, 2, 4)), alpha])


LIGHTS = {"currency": "Yellow", "uniques": "Orange", "gear": "Green", "maps": "White", "fragments": "Purple",
          "gems": "Cyan", "xeno": "Pink"}
STYLES = {
    # A fixed pair of colours per kind; with less worth, label and text swap them.
    "duo": Style("duo", ("Duo", "Duo", "Duo"), LIGHTS, {
        "currency": ("09105b 09105b ffd70e 255", "05074a e0a208 e0a208 252", "f8da63 cfae0a 1c2f83 252",
                     "dec253 0d1a57 0d1a57 248", "9b957f 0a0f1b 0a0f1b 215"),
        "uniques": ("3f0022 3f0022 fe955c 255", "300018 da6207 da6207 252", "ffa97d dc640c 63123c 252",
                    "e2824d 400524 400524 248", "a88f83 170b10 170b10 215"),
        "gear": ("17221b 17221b 46fca7 255", "0f1813 1bcb81 1bcb81 252", "7df7b5 1fcd83 2f3c34 252",
                 "6adb9f 1b241f 1b241f 248", "859c8d 0e100f 0e100f 215"),
        "maps": ("1b202c 1b202c e4ecf1 255", "131721 b9c0c4 b9c0c4 252", "e2e8ec bbc1c6 393f4f 252",
                 "cfd4d8 222631 222631 248", "949596 0e0f12 0e0f12 215"),
        "fragments": ("1d0060 1d0060 c39eff 255", "150049 9d6edf 9d6edf 252", "cdb0fe 9e6fe1 351b8f 252",
                      "ad89e5 1f0a5f 1f0a5f 248", "9891a7 0d0d1d 0d0d1d 215"),
        "gems": ("00252c 00252c 6fd4fe 255", "001b20 22a9d8 22a9d8 252", "86dafe 25abda 004651 252",
                 "62bce2 002b32 002b32 248", "8699a2 071114 071114 215"),
        "xeno": ("290f3e 290f3e fe8eb0 255", "1e0730 dc5785 dc5785 252", "fea3bd de5987 44275d 252",
                 "e4799a 2a153c 2a153c 248", "a88d94 110d15 110d15 215")}),
    # Black glass: the whole label lit, only its frame, only the text, dimmed, off.
    "neon": Style("neon", ("Neon", "Neon", "Neon"), LIGHTS, {
        "currency": ("050608 fffad3 ffea35 255", "ffee65 fee713 06070a 252", "f7e107 726701 06070a 246",
                     "cebe32 2b2708 0b0d11 238", "9a9fa6 0f1115 0f1115 212"),
        "uniques": ("050608 ffc7b0 ff814d 255", "fecbb4 ff874f 06070a 252", "ffb08d 883501 06070a 246",
                    "dc8d68 3f1b0a 0b0d11 238", "9a9fa6 0f1115 0f1115 212"),
        "gear": ("050608 e9fff3 1cf1ac 255", "85ffcd 0ff8ac 06070a 252", "07f9b5 00724c 06070a 246",
                 "4bcc9b 082e1e 0b0d11 238", "9a9fa6 0f1115 0f1115 212"),
        "maps": ("050608 f8f8fa e7edf3 255", "e8edf2 ffffff 06070a 252", "dce1e7 747478 06070a 246",
                 "b9bdc1 262628 0b0d11 238", "9a9fa6 0f1115 0f1115 212"),
        "fragments": ("050608 adbaee c58bff 255", "e3cdfe 8398ff 06070a 252", "d6b4ff 37419e 06070a 246",
                      "b491dc 1d2345 0b0d11 238", "9a9fa6 0f1115 0f1115 212"),
        "gems": ("050608 d9f9fc 42bffe 255", "c5dcfe 4fd0da 06070a 252", "a7ccff 1d6267 06070a 246",
                 "82a8de 152b2c 0b0d11 238", "9a9fa6 0f1115 0f1115 212"),
        "xeno": ("050608 fef5fe ff74ac 255", "ffc8cd fda7ff 06070a 252", "feacb5 7d437f 06070a 246",
                 "e38390 321e33 0b0d11 238", "90959c 0f1115 0f1115 212")},
                  plain={2: "073a29", 3: "002417", 4: "00190f"}),
    # Deep labels with light text: only the Divine Orb is bright.
    "samt": Style("samt", ("Samt", "Samt", "Velvet"), {**LIGHTS, "currency": "Blue", "gear": "Yellow"}, {
        "currency": ("fff7ed ffeda2 3354c6 255", "ffe7c7 d5bf64 1d3594 252", "ffd394 7a6b2a 102160 248",
                     "e6b46b 0c1635 0c1635 245", "b09b7d 0d0f15 0d0f15 205"),
        "uniques": ("fef7f1 fef3e8 b22c0f 255", "fbe7d5 f7c794 7f1600 252", "f0d5be 8e6e4a 540900 248",
                    "d2b9a2 300d06 300d06 245", "a79c92 140e0c 140e0c 205"),
        "gear": ("fdfcca f7f586 27733c 255", "f4f18d cdc948 0b5023 252", "e7e24f 74710c 063314 248",
                 "cac425 0b1e0f 0b1e0f 245", "a3a26c 0c110d 0c110d 205"),
        "maps": ("f6f9fb e3e9f1 555d68 255", "e7ecf0 b2b9c2 373e47 252", "d6dbe1 63676e 22262c 248",
                 "b9bec4 16181b 16181b 245", "9c9fa1 0c1015 0c1015 205"),
        "fragments": ("fbf6ff f5eafe 7d35bf 255", "f4e4ff d8b3f6 59168f 252", "ebcdff 7b618f 380d5c 248",
                      "d1ade8 200f33 200f33 245", "a798b1 100e14 100e14 205"),
        "gems": ("e7fff7 d6fff0 00749b 255", "b5fde8 6ee9c5 00516e 252", "8df1d6 2b856c 003347 248",
                 "6fd4b9 001e2d 001e2d 245", "81a89c 0a1014 0a1014 205"),
        "xeno": ("fff5fb ffc3c1 a1013c 255", "fee2f2 d27272 6b0025 252", "fec8e8 7d3c3c 460016 248",
                 "f39ed3 2e050e 2e050e 245", "b792a8 140d0e 140d0e 205")},
                  below_rare=("eaffed", "bbffc8", "85f8a1", "66da85", "7eab87")),
}
# The four colour sets of 19.12.2026 are gone (Fabi, 22.12.2026: "sehr minderwertig"); who had one saved gets Duo.
RETIRED = ("runbook", "cobalt", "vaal", "contrast")

FRAME_TYPE = "look->frame"  # $type of the Continue blocks that hold the frame of a label
ADDED, FRAME = -1, -3  # where a line comes from that is not in the document (StyleEdits.traced)
TELLING = 40  # how far the channels of a frame colour lie apart at least; black and grey say nothing

COLORS = ("SetTextColor", "SetBorderColor", "SetBackgroundColor")
# The order FilterBlade writes the actions of a block in; a missing one goes behind its neighbour.
ACTION_ORDER = ("SetFontSize", *COLORS, "PlayAlertSound", "PlayAlertSoundPositional", "CustomAlertSound",
                "CustomAlertSoundOptional", "PlayEffect", "MinimapIcon")


def saved_style(key):
    """The look a saved choice stands for: a retired set is Duo now, an unknown one FilterBlade's own ("")."""
    return DEFAULT_STYLE if key in RETIRED else key if isinstance(key, str) and key in STYLES else ""


def style_step(name):
    """(kind, step) of a FilterBlade style name, None for a style the looks leave alone or do not know."""
    return STYLE_STEPS.get(name) or PLAIN_STYLES.get(name)


def names_divine(block):
    """True for a block that asks for the Divine Orb by its base name."""
    statement = block.condition("BaseType")
    return statement is not None and bool(condition_holds(statement, ItemFacts(base=DIVINE)))


def _tells(block):
    """True for a Continue block whose frame says something about the item: a colour, not black or grey."""
    if not block.enabled or not block.continues or block.type_path == FRAME_TYPE:
        return False
    color = block.colors().get("SetBorderColor")
    return color is not None and max(color[:3]) - min(color[:3]) >= TELLING


def _classes(block):
    """The item classes a block asks for, by class or base name; None when that is open."""
    if names := block.names("Class"):
        return names
    known = [base_info(name) for name in block.names("BaseType")]
    return {class_name(info[1]) for info in known} if known and all(known) else None


def _may_meet(one, other):
    """False when no item can be in both blocks; True also where the filter alone cannot tell."""
    ours, theirs = _classes(one), _classes(other)
    if ours and theirs and not any(a in b or b in a for a in ours for b in theirs):
        return False
    for keyword in ("Rarity", "AreaLevel", "WaystoneTier", *BOOLEAN):
        tests = [[statement for statement in block.conditions if statement.keyword == keyword]
                 for block in (one, other)]
        if not all(tests):
            continue
        if keyword in BOOLEAN:
            if len({value.casefold() for test in tests for statement in test for value in statement.values}) > 1:
                return False
            continue
        both = [*tests[0], *tests[1]]
        if keyword == "Rarity":
            facts = [(ItemFacts(rarity=rarity), None) for rarity in RARITIES]
        else:
            numbers = {int(value) + side for statement in both for value in statement.values if value.isdigit()
                       for side in (-1, 0, 1)}
            facts = [(ItemFacts(waystone_tier=number), number) for number in numbers]
        if not any(all(condition_holds(statement, item, area) for statement in both) for item, area in facts):
            return False
    return True


def may_be_rare(block):
    """False for a block that asks for other rarities only."""
    statement = block.condition("Rarity")
    return statement is None or bool(condition_holds(statement, ItemFacts(rarity="Rare")))


class StyleEdits(dict):
    """What a look changes in a filter: {line index: the new line, None for a line that goes}, and in `added` the
    lines that follow a line."""

    def __init__(self, style=None):
        super().__init__()
        self.style = style  # the Style, None for FilterBlade's own
        self.added = {}
        self.before = {}  # line index -> the lines that go before it, blocks of their own (FRAME_TYPE)
        self.frames = {}  # start of a block -> the action of its frame there
        self.styled = 0  # blocks with the new look
        self.unknown_styles = Counter()  # style ("" for a block without one) -> visible blocks that keep their look

    def __bool__(self):
        return bool(len(self) or self.added)

    @property
    def unknown(self):
        return sum(self.unknown_styles.values())

    def lines(self, document, start=0, end=None):
        """The lines of the document from start to end, with the changes."""
        return [line for line, _ in self.traced(document, start, end)]

    def traced(self, document, start=0, end=None):
        """The same as (line, the line of the document it comes from): FRAME for the frames' own blocks, ADDED for a
        line added to a block (poe2_item_filter_files)."""
        found = []
        for index in range(start, len(document.lines) if end is None else end):
            found += [(line, FRAME) for line in self.before.get(index, ())]
            line = self.get(index, document.lines[index])
            if line is not None:
                found.append((line, index))
            found += [(line, ADDED) for line in self.added.get(index, ())]
        return found

    def actions(self, document, block, rarities=()):
        """The action lines of a block with the changes, without Continue. rarities: those of the items another block
        borrows the look for: a rare one keeps the frame a Continue block gave it. A block a strict filter switched
        off shows nothing, so the text keeps it as it is; the look it lends has the colours all the same."""
        if not block.enabled:
            return list(styled_actions(block.style, [document.lines[action.line].lstrip("#").strip()
                                                     for action in block.actions if action.keyword != "Continue"],
                                       self.style.key if self.style is not None else "", rarities))
        old = {action.line for action in block.actions if action.keyword != "Continue"}
        found = []
        for index in range(block.start, block.end):
            if index in old and (line := self.get(index, document.lines[index])) is not None:
                found.append(line.strip())
            found += [line.strip() for line in self.added.get(index, ())]
        if rarities and block.style in STYLE_STEPS and self.touches(block):
            text = self.style.look(*STYLE_STEPS[block.style], block.style, "Rare" in rarities)["SetTextColor"]
            found = [f"SetTextColor {text}" if line.startswith("SetTextColor ") else line for line in found]
        if block.start in self.frames and "Rare" not in rarities:
            found.append(self.frames[block.start])
        return found

    def touches(self, block):
        return any(index in self or index in self.added for index in range(block.start, block.end))


def style_edits(document, key):
    """The changes that give a filter a look; none for "" or an unknown key."""
    style = STYLES.get(key)
    edits = StyleEdits(style)
    if style is None:
        return edits
    for block in document.blocks:
        if block.type_path == FRAME_TYPE:  # a filter that has a look already: its frames are set anew
            blank = block.end < len(document.lines) and not document.lines[block.end].strip()
            edits.update(dict.fromkeys(range(block.start, block.end + blank)))
    telling = [block for block in document.blocks if _tells(block)]
    for block in document.blocks:
        if not block.enabled or block.continues or block.runbook or block.style in KEPT_STYLES \
                or names_divine(block):
            continue
        if style_step(block.style) is None:
            if block.kind != "Hide" and block.actions:
                edits.unknown_styles[block.style] += 1
            continue
        wanted, addable = _wanted(block, style)
        if "SetBorderColor" in addable and block.action("SetBorderColor") is None:
            after = next((other for other in telling if other.start < block.start and _may_meet(other, block)), None)
            if after is not None:
                addable = tuple(keyword for keyword in addable if keyword != "SetBorderColor")
                _add_frame(document, block, f"SetBorderColor {wanted['SetBorderColor']}", after, edits)
        _edit_block(document, block, (wanted, addable), edits)
        edits.styled += 1
    return edits


def _wanted(block, style):
    """(what the block is to have, which of it is added when missing): {keyword: value, None for none}, keywords."""
    look = style.look(*style_step(block.style), block.style, may_be_rare(block))
    size, addable = block.action("SetFontSize"), ("SetFontSize", *COLORS)
    if block.style in PLAIN_STYLES:
        if size is not None and size.values[0].isdigit():
            look["SetFontSize"] = str(min(int(look["SetFontSize"]), int(size.values[0])))
        if block.action("SetTextColor") is None:
            del look["SetTextColor"]
            addable = ("SetBackgroundColor",)
    if block.kind != "Show":  # hidden items only show while the player holds the key for them: colours are enough
        return {keyword: look[keyword] for keyword in COLORS if keyword in look}, \
            tuple(keyword for keyword in addable if keyword in COLORS)
    # No beam or icon where FilterBlade (or the player there) has none: the minimap marks the same drops as before.
    return look, addable


def _add_frame(document, block, frame, after, edits):
    """The frame of a label in a Continue block before the first telling one; of two blocks for one item the earlier
    decides it, so its frame comes last."""
    edits.frames[block.start] = frame
    lines = [f"Show # $type->{FRAME_TYPE} $tier->{block.tier or block.start} !{block.style}",
             *(document.lines[statement.line] for statement in block.conditions), f"\t{frame}", "\tContinue", ""]
    edits.before[after.start] = lines + edits.before.get(after.start, [])


def _edit_block(document, block, wanted, edits):
    wanted, addable = wanted
    statements = block.conditions + block.actions
    first = min((action.line for action in block.actions), default=None)
    at = first - 1 if first is not None else max((statement.line for statement in statements), default=block.start)
    sample = document.lines[statements[0].line] if statements else "\t"
    indent = sample[:len(sample) - len(sample.lstrip())]
    for keyword in ACTION_ORDER:
        own = [action for action in block.actions if action.keyword == keyword]
        for action in own:
            at = max(at, action.line)
            if keyword in wanted:
                edits[action.line] = _new_line(document.lines[action.line], keyword, wanted[keyword])
        if not own and keyword in addable and wanted.get(keyword) is not None:
            edits.added.setdefault(at, []).append(f"{indent}{keyword} {wanted[keyword]}")


def _new_line(line, keyword, value):
    """The line with its new value; its indent and a remark behind it stay."""
    if value is None:
        return None
    remark = line.partition("#")[2]
    return f"{line[:len(line) - len(line.lstrip())]}{keyword} {value}" + (f" #{remark}" if remark else "")


def styled_text(document, key):
    """The text of a filter in a look, with the line ends and the byte order mark of the source."""
    lines = style_edits(document, key).lines(document)
    return ("\ufeff" if document.bom else "") + document.newline.join(lines) \
        + (document.newline if document.final_newline else "")


def styled_actions(name, actions, key, rarities=()):
    """The action lines of a FilterBlade style in a look, for a block the Runbook writes itself (for these rarities)."""
    if key not in STYLES or style_step(name) is None or not actions:
        return tuple(actions)
    only = [f"\tRarity {' '.join(rarities)}"] if rarities else []
    small = parse_filter("\n".join([f"Show # $type->look !{name}", *only, *("\t" + line for line in actions)]) + "\n")
    return tuple(style_edits(small, key).actions(small, small.blocks[0]))
