"""The amounts the price check's market view offers for an item (Fabi, 20.12.2026, variant C of the price line):
always ×1, and at most two more that make sense for that item, never a stack it does not come in ("Ein 20er-Chaos-
Stapel ergibt keinen Sinn … ein 16er bei Divine auch nicht").

The stack sizes come from the game client 1.0.0.5.3, table CurrencyItems: StackSize, and for splinters and shards
FullStack_BaseItemType, the whole item a full stack of them makes. The rule, in this order:

1. Splinters and shards: their full stack, which makes the whole item (Breach and Simulacrum Splinter ×300, the
   shards of Regal, Chance, Artificer's and Transmutation ×10).
2. Stacks of many (Verisium 1000, Gold 10 000): a tenth and the full stack.
3. An item that does not stack (StackSize 1: uncut and lineage gems, tablets, most endgame fragments, keys,
   Breachstone, Simulacrum, Starlit Ores, the Legacy soul cores) and the two traded one at a time though they stack
   to 10 (Mirror of Kalandra, Hinekora's Lock): ×1 alone, no switch.
4. Quality currency that a rare item takes 20 of to 20 % quality (Whetstone, Armourer's Scrap, Arcanist's Etcher)
   and the Breach catalysts: ×20 (Fabi).
5. Everything else that stacks (orbs, omens, runes, essences, soul cores, idols, Abyss bones, liquid emotions,
   Verisium alloys and fluxes, sagas): ×10, as Chaos and Divine (Fabi), or a smaller full stack.

An item the client does not know yet (new in 1.0: Crimson metals, Reliquary keys, Emergent runes, the Gazes, Carved
idols) goes by its market category.
"""

# Categories of the market prices whose items stack; the others (fragments, gems, tablets) do not, but for SMALL.
STACKING = frozenset({"Currency", "Ritual", "Runes", "SoulCores", "Essences", "Abyss", "Idols", "Expedition",
                      "Delirium", "Breach", "Verisium", "Forgemarks"})

# Splinters and shards: StackSize, the count whose full stack makes the whole item (FullStack_BaseItemType).
WHOLE = {
    "Artificer's Shard": 10, "Chance Shard": 10, "Regal Shard": 10, "Transmutation Shard": 10, "Alchemy Shard": 10,
    "Alteration Shard": 20, "Ancient Shard": 20, "Annulment Shard": 20, "Binding Shard": 20, "Chaos Shard": 20,
    "Engineer's Shard": 20, "Exalted Shard": 20, "Fracturing Shard": 20, "Harbinger's Shard": 20,
    "Horizon Shard": 20, "Mirror Shard": 20, "Scroll Fragment": 5,
    "Breach Splinter": 300, "Simulacrum Splinter": 300, "Ritual Splinter": 100,
}
# StackSize of 1000 and more.
LARGE = {"Verisium": 1000, "Gold": 10000}
# Endgame fragments that stack nonetheless.
SMALL = {"Call of the Shadows": 5}
# StackSize 1 within the stacking categories.
SINGLE = frozenset({
    "Cryptic Key", "Mark of Silas", "Shattered Triskelion", "The Triskelion Reforged", "Simulacrum",
    "Raven's Reflection", "Breachstone", "Starlit Ore", "Revered Starlit Ore", "Venerable Starlit Ore",
    "Veridical Starlit Ore", "Warding Starlit Ore",
    *(f"Legacy of {unique}" for unique in (
        "Aegis Aurora", "Bluetongue", "Ervig's Cane", "Gatecrasher", "Greentusk", "Redbeak", "Seske's Spoon",
        "Shiversting", "The Fallen Formation", "Winter's Bite")),
})
# They stack to 10, but change hands one at a time.
ONE_AT_A_TIME = frozenset({"Mirror of Kalandra", "Hinekora's Lock"})
# Quality currency for gear: 1 % on a rare item each, so 20 make 20 % (the catalysts the same on jewellery).
QUALITY = frozenset({"Blacksmith's Whetstone", "Armourer's Scrap", "Arcanist's Etcher"})
STACK = 10
QUALITY_STACK = 20


def _folded(names):
    return {name.casefold(): value for name, value in names.items()} if isinstance(names, dict) else \
        frozenset(name.casefold() for name in names)


_WHOLE, _LARGE, _SMALL = _folded(WHOLE), _folded(LARGE), _folded(SMALL)
_SINGLE, _ONE, _QUALITY = _folded(SINGLE), _folded(ONE_AT_A_TIME), _folded(QUALITY)


def stacks(name, category):
    """Whether the item of English `name` in market `category` comes in stacks (StackSize above 1, rules 1 to 5):
    currency, runes, splinters and the like do, gems, tablets, keys and most endgame fragments do not. Only for an
    item that stacks does "300 [item] = 1 [Divine]" say anything (Fabi, 20.12.2026: "300 Gems für eine Divine ist
    halt absurd")."""
    key = str(name or "").casefold()
    if key in _WHOLE or key in _LARGE or key in _SMALL:
        return True
    return category in STACKING and key not in _SINGLE


def stack_amounts(name, category):
    """The amounts to offer for the item of English `name` in market `category`: (1,) for one without a choice,
    else (1, …) with at most two more, smallest first."""
    key = str(name or "").casefold()
    if key in _WHOLE:
        return 1, _WHOLE[key]
    if key in _LARGE:
        return 1, _LARGE[key] // 10, _LARGE[key]
    if key in _SMALL:
        return 1, _SMALL[key]
    if category not in STACKING or key in _SINGLE or key in _ONE:
        return (1,)
    if key in _QUALITY or (category == "Breach" and key.endswith(" catalyst")):
        return 1, QUALITY_STACK
    return 1, STACK
