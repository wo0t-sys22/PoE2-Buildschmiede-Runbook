"""The item filter in the Runbook: a pop-up for an item seen in game and a window for the whole filter (Fabi,
19.12.2026).

The hotkey (Alt+F) works like the price check: in game, the game copies the item under the mouse along. With an item
the pop-up opens beside the mouse and keeps the keyboard with the game (Escape closes it). Fabi's choice of
19.12.2026: it shows the item as the game draws it, big tiles that hide at once (this base, the class keeping the top
bases, the armour type, all but this base), "more" and "less prominent" along the steps of its kind, a ladder of every
step behind "Details" (one click straight to the top, like a Divine Orb) and, for stacks, "from N like Divine". Every
click writes the filter; undo takes it back. Without an item (or from the pop-up) the window opens
(poe2_filter_window, 22.12.2026); `FilterPages` here are its pages over the FilterBlade filter: what the filter shows,
kind by kind, and the player's changes with before → after, on/off and undo.

After Fabi's test in game (20.12.2026): the pop-up moves by its head, "more" and "less prominent" show the label they
lead to, and the stack tile says what it does, with an i that explains it.

Why no HUD part: the filter is decided a few times an evening and needs no place on screen between those moments;
the pop-up is the quick path in game, the window the overview at the desk (decision in itemfilter.fertig).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import errno
import json
import logging
from pathlib import Path
import re
from threading import RLock, Thread
import time
import tkinter as tk
from tkinter import font as tkfont
from types import SimpleNamespace

from poe2_atlas_looks import SlimScroll, fit, measure
from poe2_build_import_interface_controls import PlanLooks, Pill, RoundCard, Switch
from poe2_build_import_interface_workspace import plan_palette
import poe2_filter_state
from poe2_filter_state import item_art, sample_base
from poe2_item_filter import (active_filter, base_info, evaluate, filter_sources, game_folder,
                              german_class, is_runbook_file, parse_color, parse_filter, read_filter, read_item)
from poe2_item_filter_build import PLAN_FILE, WRITTEN, Plan, renew_plan, trade_prices
from poe2_item_filter_files import FOLDER as ORIGINALS, FilterFiles, Original, OriginalMissing, digest
from poe2_item_filter_rules import (ARMOUR_CLASSES, DEFENCES, DIVINE, FAMILIES, FAMILY_NAMES, GEAR_CLASSES,
                                    GEAR_RARITIES, JEWELLERY_CLASSES, LAYER_FILE, PALETTES, SECTION_NUMBER, TOP_LIKE,
                                    WEAPON_CLASSES, Choice, Layer, Rule, apply_in_place, apply_layer, as_dropped, build_filter,
                                    choices_for, class_of_base, defence_label, describe_rule, explain, insert_place,
                                    known_classes, language_index, like_block, look_ladder, needs_update, no_choice,
                                    output_path, resolve, rule_example, rule_look_name, rule_number, rule_order,
                                    rule_valid, stack_steps, step_label, step_of, style_family, style_rank,
                                    style_strength, tier_outcomes, top_bases, without_rules, write_filter)
from poe2_hotkeys import ITEM_FILTER_ACTION
from poe2_language import display_label
from poe2_money import money_text
from poe2_overlay_layout import text_share
from poe2_overlay_controls import BRAND_ICON_SIZE, BRAND_POINTS, BrandTitle, bind_own, brand_sand
from poe2_overlay_theme_art import mix_color
from poe2_round_art import DISC, disc_icon, pill_image

# The pop-up's size (Fabi, 26.12.2026: "Das kleine Fenster sollte auch nicht so winzig und zusammengepresst sein"): wider
# than the price check, its writing no smaller than there. MARGIN: from its edge to the cards.
POPUP_WIDTH, MARGIN, CARD_PAD = 800, 22, 18
INNER = POPUP_WIDTH - 2 * MARGIN
HALF = (INNER - 12) // 2 - 2 * CARD_PAD  # room in one of two tiles side by side
SMALLEST = .8  # of the size chosen, before a screen too small for all of it cuts the end off
BUILDER_WIDTH = 300  # inner width of the "Neue Regel" card in the window's first column
ART, TILE_ART = 104, 52  # the picture of the item, and of a tile
SHOWN_COLOR = "#56dc88"
HIDDEN_COLOR = "#ff907f"
SAND, SAND_TEXT = "#b9a482", "#1d1607"
BACKUP_DIR = "itemfilter-sicherung"
# Bases every player knows, for the labels of a kind; the first one a block names.
KNOWN = ("Divine Orb", "Perfect Exalted Orb", "Orb of Annulment", "Chaos Orb", "Orb of Chance", "Exalted Orb",
         "Vaal Orb", "Greater Regal Orb", "Regal Orb", "Gemcutter's Prism", "Orb of Alchemy", "Artificer's Orb",
         "Orb of Augmentation", "Orb of Transmutation", "Scroll of Wisdom", "Stellar Amulet", "Sapphire Ring",
         "Heavy Belt", "Cinquedea", "Drakeskin Boots", "Uncut Skill Gem", "Uncut Spirit Gem", "Breachstone",
         "Simulacrum Splinter", "Breach Splinter", "Breach Tablet", "Expedition Logbook", "Djinn Barya", "Gold")

# Fabi, 24.12.2026: whoever opens the filter tools (Alt+F) is told what they are, until the tools have proven themselves.
NOTE_FILL, NOTE_INK = "#3d2d18", "#f0c27a"

TEXT = {
    "title": ("Itemfilter", "Itemfilter", "Item filter"),
    "experimental": ("EXPERIMENTELL", "EXPERIMENTELL", "EXPERIMENTAL"),
    "experimental_hint": ("Funktioniert vielleicht nicht richtig. Nutzung auf eigene Gefahr.",
                          "Funktioniert vielleicht nicht richtig. Nutzung auf eigene Gefahr.",
                          "May not work properly. Use at your own risk."),
    "shown": ("Dein Filter zeigt das Item", "Dein Filter zeigt das Item", "Your filter shows this item"),
    "hidden": ("Dein Filter blendet das Item aus", "Dein Filter hidet das Item", "Your filter hides this item"),
    "tier": ("Tier im Spiel:", "Tier im Spiel:", "Tier in game:"),
    "tier_hint": ("Die Kopie nennt das Tier nicht. Tippe an, welches das Item im Spiel zeigt.",
                  "Die Kopie nennt das Tier nicht. Tippe an, welches das Item im Spiel zeigt.",
                  "The copy does not state the tier. Pick the one the game shows."),
    "rarity": ("Seltenheit", "Rarity", "Rarity"),
    "tiers": ("Tiers", "Tiers", "Tiers"),
    "all_tiers": ("Alle", "Alle", "All"),
    "up_to": ("bis T{tier}", "bis T{tier}", "up to T{tier}"),
    "from": ("ab T{tier}", "ab T{tier}", "from T{tier}"),
    "endgame": ("Nur Endgame", "Nur Endgame", "Endgame only"),
    "keep_top": ("Top-Basen behalten ({count})", "Top-Bases behalten ({count})", "Keep top bases ({count})"),
    "hide": ("Ausblenden", "Ausblenden", "Hide"),
    "show": ("Wieder zeigen", "Wieder zeigen", "Show again"),
    "window": ("Alle Regeln", "Alle Regeln", "All rules"),
    "undo": ("Rückgängig", "Rückgängig", "Undo"),
    "done": ("Fertig", "Fertig", "Done"),
    "removed": ("Entfernt: {rule}", "Entfernt: {rule}", "Removed: {rule}"),
    "still_shown": ("Achtung: FilterBlade zeigt dieses Item schon vorher ({where}). Dort kommt keine eigene Regel "
                    "hin; schalte es in FilterBlade aus.",
                    "Achtung: FilterBlade zeigt dieses Item schon vorher ({where}). Dort kommt keine eigene Regel "
                    "hin; schalte es in FilterBlade aus.",
                    "Note: FilterBlade shows this item earlier ({where}), before your rules can act. Switch it off "
                    "in FilterBlade."),
    "maybe_still_shown": ("Achtung: FilterBlade zeigt dieses Item womöglich schon vorher ({where}), je nach Mods. "
                          "Dort kommt keine eigene Regel hin.",
                          "Achtung: FilterBlade zeigt dieses Item womöglich schon vorher ({where}), je nach Mods. "
                          "Dort kommt keine eigene Regel hin.",
                          "Note: FilterBlade may show this item earlier ({where}), depending on its mods. No own rule "
                          "reaches it there."),
    "maybe_still_hidden": ("Achtung: FilterBlade blendet dieses Item womöglich schon vorher aus ({where}), je nach "
                           "Mods. Dort kommt keine eigene Regel hin.",
                           "Achtung: FilterBlade blendet dieses Item womöglich schon vorher aus ({where}), je nach "
                           "Mods. Dort kommt keine eigene Regel hin.",
                           "Note: FilterBlade may hide this item earlier ({where}), depending on its mods. No own "
                           "rule reaches it there."),
    "still_hidden": ("Achtung: FilterBlade blendet dieses Item schon vorher aus ({where}). Dort kommt keine eigene "
                     "Regel hin; schalte es in FilterBlade ein.",
                     "Achtung: FilterBlade blendet dieses Item schon vorher aus ({where}). Dort kommt keine eigene "
                     "Regel hin; schalte es in FilterBlade ein.",
                     "Note: FilterBlade hides this item earlier ({where}), before your rules can act. Switch it on "
                     "in FilterBlade."),
    "remove_rule": ("Deine Regel zurücknehmen", "Deine Regel zurücknehmen", "Take your rule back"),
    "remove": ("Zurücknehmen", "Zurücknehmen", "Take back"),
    "reload": ("Im Spiel neu laden: Esc → Optionen → Spiel → Gegenstandsfilter → Kreispfeil",
               "Im Spiel neu laden: Esc → Options → Game → Item Filter → Kreispfeil",
               "Reload in game: Esc → Options → Game → Item Filter → circular arrow"),
    "choose_once": ("Einmal im Spiel wählen: „{name}“ (Esc → Optionen → Spiel → Gegenstandsfilter). Danach reicht "
                    "neu laden.",
                    "Einmal im Spiel wählen: „{name}“ (Esc → Options → Game → Item Filter). Danach reicht neu laden.",
                    "Choose “{name}” once in game (Esc → Options → Game → Item Filter). After that, reloading is "
                    "enough."),
    "active": ("Im Spiel aktiv: {name}", "Im Spiel aktiv: {name}", "Active in game: {name}"),
    "no_filter": ("Kein Itemfilter gefunden", "Kein Itemfilter gefunden", "No item filter found"),
    # Nothing is guessed (review, 26.12.2026): why no filter is at hand (poe2_item_filter_rules.no_choice), and the way on.
    "none": ("Im Spiel ist kein Filter gewählt", "Im Spiel ist kein Filter gewählt", "No filter is chosen in the game"),
    "none_hint": ("Wähl dort einen und öffne das hier noch einmal.", "Wähl dort einen und öffne das hier noch einmal.",
                  "Choose one there and open this again."),
    "gone": ("Der im Spiel gewählte Filter ist nicht mehr da", "Der im Spiel gewählte Filter ist nicht mehr da",
             "The filter chosen in the game is gone"),
    "gone_hint": ("Wähl dort einen anderen und öffne das hier noch einmal.",
                  "Wähl dort einen anderen und öffne das hier noch einmal.",
                  "Choose another one there and open this again."),
    "own": ("Im Spiel ist dein selbst gebauter Filter gewählt", "Im Spiel ist dein selbst gebauter Filter gewählt",
            "The game uses the filter you built yourself"),
    "own_hint": ("Hier änderst du nur Filter von FilterBlade. Wähl dafür im Spiel einen.",
                 "Hier änderst du nur Filter von FilterBlade. Wähl dafür im Spiel einen.",
                 "This changes filters from FilterBlade only. Choose one in the game for it."),
    "no_filter_hint": ("Exportiere deinen Filter mit FilterBlade (oder synchronisiere ihn) und öffne das Fenster "
                       "erneut. Das Runbook sucht im Spielordner unter Dokumente/My Games/Path of Exile 2.",
                       "Exportiere deinen Filter mit FilterBlade (oder synce ihn) und öffne das Fenster erneut. "
                       "Das Runbook sucht im Spielordner unter Dokumente/My Games/Path of Exile 2.",
                       "Export your filter with FilterBlade (or sync it) and open this again. The Runbook looks in "
                       "Documents/My Games/Path of Exile 2."),
    # Nothing was written, and why (trouble_words).
    "error_locked": ("Der Filter ist schreibgeschützt oder gerade in Benutzung.",
                     "Der Filter ist schreibgeschützt oder gerade in Benutzung.",
                     "The filter is write-protected or in use."),
    "error_full": ("Auf dem Datenträger ist kein Platz mehr.", "Auf dem Datenträger ist kein Platz mehr.",
                   "The disk is full."),
    "error_gone": ("Der Filter ist nicht mehr da.", "Der Filter ist nicht mehr da.", "The filter is gone."),
    "error_original": ("Die Sicherung dieses Filters fehlt. Exportier ihn bei FilterBlade noch einmal.",
                       "Die Sicherung dieses Filters fehlt. Exportier ihn bei FilterBlade noch einmal.",
                       "The backup of this filter is missing. Export it from FilterBlade once more."),
    "error_other": ("Der Filter ließ sich nicht speichern.", "Der Filter ließ sich nicht speichern.",
                    "The filter could not be saved."),
    "error_nothing": ("Es wurde nichts geändert.", "Es wurde nichts geändert.", "Nothing was changed."),
    "moved": ("Im Spiel ist jetzt „{name}“ gewählt. Es wurde nichts geändert.",
              "Im Spiel ist jetzt „{name}“ gewählt. Es wurde nichts geändert.",
              "The game now uses “{name}”. Nothing was changed."),
    "moved_here": ("Hier geht es jetzt um „{name}“. Es wurde nichts geändert.",
                   "Hier geht es jetzt um „{name}“. Es wurde nichts geändert.",
                   "This is about “{name}” now. Nothing was changed."),
    "orphan": ("Diese Kopie lässt sich nicht mehr ändern. Wähl im Spiel einen anderen Filter.",
               "Diese Kopie lässt sich nicht mehr ändern. Wähl im Spiel einen anderen Filter.",
               "This copy can no longer be changed. Choose another filter in the game."),
    "rules_locked": ("Die Datei mit deinen Regeln ist gesperrt. Schließ das Fenster und öffne es neu.",
                     "Die Datei mit deinen Regeln ist gesperrt. Schließ das Fenster und öffne es neu.",
                     "The file with your rules is locked. Close the window and open it again."),
    "no_anchor": ("Dein Filter hat keinen Abschnitt [[0600]]. Deine Regeln stehen vor [[{section}]] und können "
                  "damit auch Items davor erreichen.",
                  "Dein Filter hat keinen Abschnitt [[0600]]. Deine Regeln stehen vor [[{section}]] und können "
                  "damit auch Items davor erreichen.",
                  "Your filter has no section [[0600]]. Your rules stand before [[{section}]] and may reach items "
                  "of earlier sections, too."),
    "no_anchor_top": ("Dein Filter ist kein FilterBlade-Export mit Abschnitten. Deine Regeln stehen ganz oben und "
                      "gelten vor allem anderen.",
                      "Dein Filter ist kein FilterBlade-Export mit Abschnitten. Deine Regeln stehen ganz oben und "
                      "gelten vor allem anderen.",
                      "Your filter is no FilterBlade export with sections. Your rules stand at the top and come "
                      "before everything else."),
    # The game reads another filter (Fabi, 22.12.2026). An online one it loads anew itself, so the rules have a copy.
    "choose_online": ("Online-Filter lädt das Spiel selbst neu. Wähl dort einmal „{name}“, dann gelten deine Regeln.",
                      "Online-Filter lädt das Spiel selbst neu. Wähl dort einmal „{name}“, dann gelten deine Regeln.",
                      "The game reloads online filters itself. Choose “{name}” there once, then your rules apply."),
    "choose_local": ("Im Spiel ist ein anderer Filter gewählt. Wähl dort „{name}“, dann gelten deine Regeln.",
                     "Im Spiel ist ein anderer Filter gewählt. Wähl dort „{name}“, dann gelten deine Regeln.",
                     "The game uses another filter. Choose “{name}” there, then your rules apply."),
    "no_game_filter": ("Im Spiel ist kein Filter gewählt. Wähl dort „{name}“, dann gelten deine Regeln.",
                       "Im Spiel ist kein Filter gewählt. Wähl dort „{name}“, dann gelten deine Regeln.",
                       "No filter is chosen in the game. Choose “{name}” there, then your rules apply."),
    "game_filter_gone": ("Der im Spiel gewählte Filter ist nicht mehr da. Wähl dort „{name}“, dann gelten deine Regeln.",
                         "Der im Spiel gewählte Filter ist nicht mehr da. Wähl dort „{name}“, dann gelten deine Regeln.",
                         "The filter chosen in the game is gone. Choose “{name}” there, then your rules apply."),
    # The rules of the filter used before (Fabi, 26.12.2026).
    "take_rules": ("Deine {count} Regeln übernehmen", "Deine {count} Regeln übernehmen", "Take over your {count} rules"),
    "take_rule": ("Deine Regel übernehmen", "Deine Regel übernehmen", "Take over your rule"),
    "take_button": ("Übernehmen", "Übernehmen", "Take over"),
    "take_hint": ("vom vorherigen Filter", "vom vorherigen Filter", "from the previous filter"),
    "taken_rules": ("{count} Regeln übernommen", "{count} Regeln übernommen", "{count} rules taken over"),
    "taken_rule": ("1 Regel übernommen", "1 Regel übernommen", "1 rule taken over"),
    # FilterBlade, its updates and Auto-Adjust (Fabi, 22.12.2026: "Das muss dann besser erklärt werden").
    "fb_chip": ("FilterBlade & Auto-Adjust", "FilterBlade & Auto-Adjust", "FilterBlade & Auto-Adjust"),
    "fb_title": ("So arbeitet das Runbook mit FilterBlade", "So arbeitet das Runbook mit FilterBlade",
                 "How the Runbook works with FilterBlade"),
    # The client's log (21.12.2026): the game downloads a new version of the online filter it uses, no other one; the
    # Runbook lays the rules over what it finds on the disk when it starts and when this window opens.
    "fb_points": (("Neue Stände von FilterBlade, auch Auto-Adjust und Preis-Sync, lädt das Spiel nur für den gewählten "
                   "Online-Filter. Für ein Update: Online-Filter kurz im Spiel wählen, den Itemfilter hier neu öffnen, "
                   "dann wieder „{name}“ wählen. Das Runbook legt deine Regeln über den neuen Stand.",
                   "Deine Regeln wirken nur in „{name}“. Den Filter einmal im Spiel wählen; den Online-Filter selbst "
                   "ändert das Runbook nie.",
                   "Auto-Adjust sperrt nichts: Es stellt nur die normalen Blöcke anders ein und ist in der Datei "
                   "nicht zu erkennen.",
                   "Was vor deinen Regeln steht, gewinnt: besondere Basen und außergewöhnliche Items. Das sagt dir "
                   "das Pop-up beim Item."),
                  ("Neue Stände von FilterBlade, auch Auto-Adjust und Economy-Sync, lädt das Spiel nur für den "
                   "gewählten Online-Filter. Für ein Update: Online-Filter kurz im Spiel wählen, den Itemfilter hier "
                   "neu öffnen, dann wieder „{name}“ wählen. Das Runbook legt deine Regeln über den neuen Stand.",
                   "Deine Regeln wirken nur in „{name}“. Den Filter einmal im Spiel wählen; den Online-Filter selbst "
                   "ändert das Runbook nie.",
                   "Auto-Adjust sperrt nichts: Es stellt nur die normalen Blöcke anders ein und ist in der Datei "
                   "nicht zu erkennen.",
                   "Was vor deinen Regeln steht, gewinnt: Exotic Bases und Exceptional Items. Das sagt dir das Pop-up "
                   "beim Item."),
                  ("The game downloads new versions from FilterBlade, Auto-Adjust and economy sync included, only for "
                   "the online filter it uses. To update: pick the online filter in game for a moment, open the item "
                   "filter here again, then pick “{name}” again. The Runbook lays your rules over the new version.",
                   "Your rules act only in “{name}”. Pick that filter once in game; the Runbook never changes the "
                   "online filter itself.",
                   "Auto-Adjust locks nothing: it only sets the ordinary blocks differently and leaves no mark in "
                   "the file.",
                   "What stands before your rules wins: exotic bases and exceptional items. The pop-up tells you at "
                   "the item.")),
    # A local filter carries the rules itself; the last two points above hold for it as well.
    "fb_points_local": (("Deine Regeln stehen in „{name}“ selbst. Nimmst du alle zurück, ist er wieder wie vorher.",
                         "Neu exportiert mit demselben Namen? Beim nächsten Öffnen sind deine Regeln wieder drin."),
                        ("Deine Regeln stehen in „{name}“ selbst. Nimmst du alle zurück, ist er wieder wie vorher.",
                         "Neu exportiert mit demselben Namen? Beim nächsten Öffnen sind deine Regeln wieder drin."),
                        ("Your rules stand in “{name}” itself. Take them all back and it is as it was before.",
                         "Exported again under the same name? The next time you open this, your rules are back in.")),
    # The search above the tabs (Fabi, 22.12.2026: "eine Suchleiste die alles indexiert hat").
    "search_none": ("Nichts gefunden. Versuch eine Item-Klasse, eine Basis oder „… nicht mehr sehen“.",
                    "Nichts gefunden. Versuch eine Item Class, eine Base oder „… nicht mehr sehen“.",
                    "Nothing found. Try an item class, a base or “stop showing …”."),
    "search_hide": ("Ausblenden", "Ausblenden", "Hide"),
    "search_show": ("Wieder zeigen", "Wieder zeigen", "Show again"),
    "search_hidden": ("✓ Ausgeblendet", "✓ Ausgeblendet", "✓ Hidden"),
    "search_shown": ("✓ Wird gezeigt", "✓ Wird gezeigt", "✓ Shown"),
    "search_adjust": ("Anpassen", "Anpassen", "Adjust"),
    "search_open": ("Öffnen", "Öffnen", "Open"),
    "hit_offer": ("Dein Wunsch", "Dein Wunsch", "Your wish"),
    "hit_class": ("Item-Klasse", "Item Class", "Item class"),
    "hit_base": ("Basis", "Base", "Base"),
    "hit_kind": ("Art im Filter", "Art im Filter", "Kind in the filter"),
    "hit_change": ("Deine Änderung", "Deine Änderung", "Your change"),
    "hit_section": ("Filteraufbau", "Filteraufbau", "Filter structure"),
    "hit_option": ("Einstellung", "Einstellung", "Setting"),
    "with_rules_hidden": ("Mit deinen Regeln wäre es weg.", "Mit deinen Regeln wäre es weg.",
                          "With your rules it would be hidden."),
    "with_rules_shown": ("Mit deinen Regeln wäre es zu sehen.", "Mit deinen Regeln wäre es zu sehen.",
                         "With your rules it would show."),
    "as_dropped": ("Identifiziert: bewertet wie beim Fallen, also nicht identifiziert.",
                   "Identifiziert: bewertet wie beim Drop, also unidentified.",
                   "Identified: judged as it dropped, unidentified."),
    "stays": ("Bleibt immer so", "Bleibt immer so", "Always stays this way"),
    "rule_title": ("Die Regel dahinter", "Die Regel dahinter", "The rule behind it"),
    "rule_place": ("Im Filter unter {place}", "Im Filter unter {place}", "In the filter under {place}"),
    "always_show": ("Siehst du es im Spiel trotzdem, markiert das Spiel es als „immer zeigen“ (AlwaysShow). "
                    "FilterBlade zeigt solche Items vor allen Ausblende-Regeln; die Kopie verrät das Merkmal nicht.",
                    "Siehst du es im Spiel trotzdem, markiert das Spiel es als „immer zeigen“ (AlwaysShow). "
                    "FilterBlade zeigt solche Items vor allen Hide-Regeln; die Kopie verrät das Merkmal nicht.",
                    "If you still see it in game, the game marks it \"always shown\" (AlwaysShow). FilterBlade "
                    "shows such items before every hide rule; the copy does not tell."),
    "rules_order": ("Von oben nach unten gilt die erste passende Regel: einzelne Basen vor ganzen Klassen, "
                    "die neueste zuerst.",
                    "Von oben nach unten gilt die erste passende Regel: einzelne Bases vor ganzen Klassen, "
                    "die neueste zuerst.",
                    "Top to bottom, the first rule that fits decides: single bases before whole classes, the newest "
                    "first."),
    "no_rules": ("Noch keine Änderungen. Klick in „Beute anklicken“ ein Item an oder drück im Spiel {hotkey} über "
                 "einem.",
                 "Noch keine Änderungen. Klick in „Beute anklicken“ ein Item an oder drück im Spiel {hotkey} über "
                 "einem.",
                 "No changes yet. Click an item in “Click the loot”, or press {hotkey} over one in game."),
    "new_rule": ("Neue Regel", "Neue Regel", "New rule"),
    "weapons": ("Waffen", "Waffen", "Weapons"),
    "armour": ("Rüstung", "Armour", "Armour"),
    "jewellery": ("Schmuck", "Jewellery", "Jewellery"),
    "defence": ("Rüstungsart", "Defence Type", "Defence type"),
    "any_defence": ("Jede", "Jede", "Any"),
    "add": ("Regel hinzufügen", "Regel hinzufügen", "Add rule"),
    "need_class": ("Wähle mindestens eine Klasse.", "Wähle mindestens eine Klasse.", "Pick at least one class."),
    "on": ("An", "An", "On"),
    "off": ("Aus", "Aus", "Off"),
    "structure": ("So ist dein Filter gebaut", "So ist dein Filter gebaut", "How your filter is built"),
    "section_counts": ("{show} zeigen · {hide} blenden aus · {off} aus", "{show} Show · {hide} Hide · {off} aus",
                       "{show} show · {hide} hide · {off} off"),
    "test": ("Item testen", "Item testen", "Test an item"),
    "test_hint": ("Item im Spiel mit Strg+C kopieren und hier einfügen.",
                  "Item im Spiel mit Strg+C kopieren und hier einfügen.",
                  "Copy an item in game with Ctrl+C and paste it here."),
    "colors": ("Farben", "Farben", "Colours"),
    "source": ("Quelle", "Quelle", "Source"),
    "local": ("lokal", "lokal", "local"),
    "written": ("Geschrieben: {name}", "Geschrieben: {name}", "Written: {name}"),
    "update_taken": ("FilterBlade-Update übernommen, deine {count} Regeln sind wieder drin. Im Spiel neu laden.",
                     "FilterBlade-Update übernommen, deine {count} Regeln sind wieder drin. Im Spiel reloaden.",
                     "FilterBlade update taken over, your {count} rules are back in. Reload in game."),
    "plan_taken": ("FilterBlade-Update übernommen, dein eigener Filter ist auf dem neuen Stand. Im Spiel neu laden.",
                   "FilterBlade-Update übernommen, dein eigener Filter ist auf dem neuen Stand. Im Spiel reloaden.",
                   "FilterBlade update taken over, your own filter is up to date. Reload in game."),
    "colours_taken": ("Filter neu geschrieben, Farben: {look}. Im Spiel neu laden.",
                      "Filter neu geschrieben, Farben: {look}. Im Spiel reloaden.",
                      "Filter written anew, colours: {look}. Reload in game."),
    "kind_hide": ("Ausblenden", "Ausblenden", "Hide"),
    "kind_show": ("Zeigen", "Zeigen", "Show"),
    # The pop-up of Fabi's choice A with the ladder of B (19.12.2026).
    "look": ("So sieht es aus", "So sieht es aus", "In game"),
    "stack": ("Stapel {n}", "Stack {n}", "stack {n}"),
    "what": ("Was willst du?", "Was willst du?", "What do you want?"),
    "how": ("Wie auffällig?", "Wie auffällig?", "How prominent?"),
    "only_out": ("Nur {base} weg", "Nur {base} weg", "Just {base} out"),
    "every_tier": ("diese Basis, jedes Tier", "diese Base, jedes Tier", "this base, every tier"),
    "base_out": ("{base} weg", "{base} weg", "{base} out"),
    "base_out_hint": ("ausblenden", "ausblenden", "hide it"),
    "class_out": ("Alle {klass} weg", "Alle {klass} weg", "All {klass} out"),
    "class_hint": ("jede Basis, jedes Tier", "jede Base, jedes Tier", "every base, every tier"),
    "bases_stay": ("Beste bleiben: {names}", "Top-Bases bleiben: {names}", "Top bases stay: {names}"),
    "top_stay": ("Top-Basen bleiben ({count})", "Top-Bases bleiben ({count})", "top bases stay ({count})"),
    "defence_out": ("Alle {label}-Teile weg", "Alle {label}-Teile weg", "All {label} pieces out"),
    "defences_out": ("Alle Teile mit {first} und {last} weg", "Alle Teile mit {first} und {last} weg",
                     "All {first}/{last} pieces out"),
    "except_out": ("Alle weg, außer dieser", "Alle weg, außer dieser", "All out but this one"),
    "except_hint": ("{base} bleibt", "{base} bleibt", "{base} stays"),
    "more_prominent": ("Auffälliger", "Auffälliger", "More prominent"),
    "less_prominent": ("Dezenter", "Dezenter", "Less prominent"),
    "like_step": ("wie {step}", "wie {step}", "like {step}"),
    "at_top": ("schon ganz oben", "schon ganz oben", "already at the top"),
    "at_bottom": ("schon ausgeblendet", "schon ausgeblendet", "already hidden"),
    "visible_again": ("wieder sichtbar", "wieder sichtbar", "shown again"),
    "from_stack": ("ab {n} Stück", "ab {n} Stück", "from {n}"),
    "all_steps": ("Details", "Details", "Details"),
    # The stack tile in words that need no question (Fabi, 20.12.2026: "ab Menge wie Divine Orbs, verstehe ich nicht
    # genau, was das bedeutet").
    "stack_big": ("Große Stapel hervorheben", "Große Stacks hervorheben", "Highlight big stacks"),
    "stack_big_hint": ("ab einer Stückzahl deiner Wahl wie {top}",
                       "ab einer Stack-Größe deiner Wahl wie {top}",
                       "from a stack size you pick, like {top}"),
    "stack_big_now": ("jetzt: ab {n} Stück wie {top}", "jetzt: ab {n} Stück wie {top}",
                      "now: from {n} on, like {top}"),
    "stack_big_tip": ("Ab der Stückzahl, die du im nächsten Schritt wählst, zeigt das Spiel einen Stapel {base} wie "
                      "{top}: gleiche Farben, gleicher Ton, gleiche Lichtsäule. Kleinere Stapel bleiben, wie sie "
                      "sind. Ausgeblendet wird nichts.",
                      "Ab der Stack-Größe, die du im nächsten Schritt wählst, zeigt das Spiel einen Stack {base} wie "
                      "{top}: gleiche Farben, gleicher Sound, gleicher Beam. Kleinere Stacks bleiben, wie sie sind. "
                      "Ausgeblendet wird nichts.",
                      "From the stack size you pick next, the game shows a stack of {base} like {top}: same "
                      "colours, same sound, same beam. Smaller stacks stay as they are. Nothing is hidden."),
    "stack_like_hint": ("Farbe, Ton und Lichtsäule von {top}", "Farbe, Sound und Beam von {top}",
                        "colour, sound and beam of {top}"),
    "ladder_title": ("Wie auffällig soll es sein?", "Wie auffällig soll es sein?", "How prominent should it be?"),
    "ladder_stacked": ("Jede Stapelgröße rückt gleich weit mit, andere Splitter bleiben, wie sie sind.",
                       "Jede Stack-Größe rückt gleich weit mit, andere Splinter bleiben, wie sie sind.",
                       "Every stack size moves the same way; other splinters stay as they are."),
    "step_hide": ("weg", "weg", "hidden"),
    "becomes_hidden": ("wird ausgeblendet", "wird ausgeblendet", "gets hidden"),
    "step_top": ("Top", "Top", "Top"),
    "now": ("jetzt", "jetzt", "now"),
    "filterblade": ("FilterBlade", "FilterBlade", "FilterBlade"),
    "amount_title": ("Ab wie vielen Stück wie {top}?", "Ab wie vielen Stück wie {top}?", "From how many like {top}?"),
    "back": ("‹ Zurück", "‹ Zurück", "‹ Back"),
    "more": ("Mehr", "Mehr", "More"),
    "msg_hide": ("Ausgeblendet: {rule}", "Ausgeblendet: {rule}", "Hidden: {rule}"),
    "msg_show": ("Wieder sichtbar: {rule}", "Wieder sichtbar: {rule}", "Shown again: {rule}"),
    # What a tile was about, behind "Ausgeblendet:" and "Wieder sichtbar:".
    "all_of": ("alle {klass}", "alle {klass}", "all {klass}"),
    "all_but": ("alle {klass} außer {base}", "alle {klass} außer {base}", "all {klass} except {base}"),
    "defence_all": ("alle {label}-Teile", "alle {label}-Teile", "all {label} pieces"),
    "defences_all": ("alle Teile mit {first} und {last}", "alle Teile mit {first} und {last}",
                     "all {first}/{last} pieces"),
    "msg_style": ("{base} jetzt wie {step}", "{base} jetzt wie {step}", "{base} now like {step}"),
    "msg_shift_up": ("{base} {n}× auffälliger", "{base} {n}× auffälliger", "{base} {n}× more prominent"),
    "msg_shift_down": ("{base} {n}× dezenter", "{base} {n}× dezenter", "{base} {n}× less prominent"),
    "msg_back": ("{base} wieder wie FilterBlade", "{base} wieder wie FilterBlade", "{base} back to FilterBlade's look"),
    "msg_stack": ("{base} ab {n} Stück wie {top}", "{base} ab {n} Stück wie {top}", "{base} from {n} like {top}"),
    "still_styled": ("Achtung: FilterBlade gibt dem Item schon vorher sein Aussehen ({where}). Dort kommt keine "
                     "eigene Regel hin.",
                     "Achtung: FilterBlade gibt dem Item schon vorher sein Aussehen ({where}). Dort kommt keine "
                     "eigene Regel hin.",
                     "Note: FilterBlade gives this item its look earlier ({where}), before your rules can act."),
    # The window: two big tabs (Fabi, 19.12.2026).
    "kinds_hint": ("Ändern: „Beute anklicken“ oder im Spiel {hotkey} über einem Item.",
                   "Ändern: „Beute anklicken“ oder im Spiel {hotkey} über einem Item.",
                   "To change it: “Click the loot”, or {hotkey} over an item in game."),
    "steps": ("{count} Stufen", "{count} Stufen", "{count} steps"),
    "step_one": ("1 Stufe", "1 Stufe", "1 step"),
    "change_one": ("1 Änderung", "1 Änderung", "1 change"),
    "steps_of": ("{kind}: Stufen", "{kind}: Stufen", "{kind}: steps"),
    "change_count": ("{count} Änderungen", "{count} Änderungen", "{count} changes"),
    "pro": ("Filteraufbau (für Profis)", "Filteraufbau (für Profis)", "Filter structure (for experts)"),
    "today": ("Heute", "Heute", "Today"),
    "earlier": ("Früher", "Früher", "Earlier"),
    "new_rule_open": ("Regel ohne Item bauen", "Regel ohne Item bauen", "Build a rule without an item"),
    "every_step": ("jede Stufe", "jedes Tier", "every tier"),
    "title_hide": ("{what} weg", "{what} weg", "{what} hidden"),
    "title_show": ("{what} wieder sichtbar", "{what} wieder sichtbar", "{what} shown again"),
    "title_up": ("{what} {n}× auffälliger", "{what} {n}× auffälliger", "{what} {n}× more prominent"),
    "title_down": ("{what} {n}× dezenter", "{what} {n}× dezenter", "{what} {n}× less prominent"),
    "title_stack": ("{what} ab {n} Stück wie {look}", "{what} ab {n} Stück wie {look}", "{what} from {n} like {look}"),
    "title_look": ("{what} anders hervorgehoben", "{what} anders hervorgehoben", "{what} highlighted differently"),
    "title_like": ("{what} wie {look}", "{what} wie {look}", "{what} like {look}"),
    "pieces": ("{label}-Teile", "{label}-Teile", "{label} pieces"),
}
RARITY_NAMES = {"Normal": ("Normal", "Normal", "Normal"), "Magic": ("Magisch", "Magic", "Magic"),
                "Rare": ("Selten", "Rare", "Rare")}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def _theme_palette(theme):
    """The planner's palette of a HUD theme, as the price check builds it."""
    field = getattr(theme, "field_color", theme.control)
    palette = plan_palette(SimpleNamespace(
        panel=theme.panel, desktop_panel=getattr(theme, "desktop_panel", ""), control=theme.control,
        field_color=field, edge=getattr(theme, "edge", field), active=getattr(theme, "active", theme.control),
        text=theme.text, accent=theme.accent, signal_hover=getattr(theme, "signal_hover", theme.control)))
    # The one main button in the theme's main-button colour (direction B: the website's sand), as in the HUD.
    primary = getattr(theme, "primary_color", "") or theme.accent
    if primary != theme.accent:
        tones = dict(palette.tones, primary=(primary, primary, SAND_TEXT, mix_color(primary, "#ffffff", .16)))
        palette = palette._replace(tones=tones)
    return palette


def tier_span(tiers):
    """"T3–T5" for a run of tiers, "T2, T5" otherwise."""
    tiers = sorted(tiers)
    if len(tiers) > 1 and tiers == list(range(tiers[0], tiers[-1] + 1)):
        return f"T{tiers[0]}–T{tiers[-1]}"
    return ", ".join(f"T{tier}" for tier in tiers)


def _hex(color):
    return "#%02x%02x%02x" % tuple(color[:3])


class FilterTrouble(PermissionError):
    """Nothing was written, for a reason that is ready to be read."""


def trouble_words(error, language):
    """Why a filter could not be written, in a short sentence and without a path or an error number."""
    if isinstance(error, OSError) and error.errno is None and not isinstance(error, OriginalMissing) and str(error):
        return str(error)  # a FilterTrouble and its like
    full = getattr(error, "errno", None) in (errno.ENOSPC, getattr(errno, "EDQUOT", None)) \
        or getattr(error, "winerror", None) == 112
    key = ("error_original" if isinstance(error, OriginalMissing) else "error_full" if full else
           "error_locked" if isinstance(error, PermissionError) else
           "error_gone" if isinstance(error, FileNotFoundError) else "error_other")
    return f"{text(key, language)} {text('error_nothing', language)}"


class ItemFilter:
    """The Runbook's side of the filter: the one the game uses (`target`), its rules and colours (`layer`) and the file
    they are written into. Each opening looks which filter the game has chosen (`follow`); every change looks again,
    so nothing goes into a filter the player has just left."""

    def __init__(self, app):
        self.app = app
        directory = Path(getattr(app, "directory", ".") or ".")
        self.layer_path = directory / LAYER_FILE
        self.backups = directory / BACKUP_DIR
        self.plan_path = directory / PLAN_FILE  # the answers of the filter the player builds himself
        self.layer = Layer.load(self.layer_path, aside=True)
        self.writing = RLock()  # the start's sync runs aside: one write at a time, the rules unchanged meanwhile
        self.files = FilterFiles(directory / ORIGINALS)  # what the local filters were before the Runbook
        self.at = None  # Target: the filter whose rules and colours are at hand
        self.why = ""  # why there is none (no_choice), "" while there is one or nobody has looked yet
        self.picked = "", ""  # (the filter chosen in the window's menu, the game's choice then)
        self.turn = 0  # counts the changes to another filter: the steps back belong to the one before
        self.cache = {}  # path -> (mtime, size, document, hash of its original)
        self.composed = None  # (source and rules, the source with the rules)
        self.popup = None
        self.window = None
        self.sync_result = None
        self.renewing = False

    # ---------------------------------------------------------------------------------------- data

    @property
    def language(self):
        return getattr(self.app, "language", "de") or "de"

    def folder(self):
        return game_folder(self.layer.game_folder or None)

    def sources(self):
        return filter_sources(self.folder())

    def _looked_up(self, sources=None):
        """The filter to work on as things stand in the game now (Target)."""
        folder = self.folder()
        key, game = self.picked
        return resolve(self.layer, filter_sources(folder) if sources is None else sources,
                       key if key and game == active_filter(folder) else "")

    def follow(self, again=False):
        """Go to the filter the game has chosen: its rules and colours come to hand, those of the one before wait.
        again: a filter chosen in the menu holds while the game's choice is the same; otherwise it ends here, unless the
        game has none to go to. Returns whether it is another filter now."""
        with self.writing:
            sources = self.sources()
            if not again and resolve(self.layer, sources) is not None:
                self.picked = "", ""
            if self.layer.trouble == "locked":
                self.at = self.at or self._looked_up(sources)
                return False
            target, before, missed = self._looked_up(sources), self.at, bool(self.why)
            self.at = target
            self.why = no_choice(sources, active_filter(self.folder())) if target is None else ""
            if target is None:
                self.turn += before is not None
                return before is not None
            if missed:
                self.turn += 1
            if target.orphan and target.path is not None and str(target.path) == self.layer.written:
                return missed  # the rules in that copy are those at hand
            if not self.layer.move_to(target):
                return missed
            self.turn += 1
            self.composed = None
            return True

    def pick(self, source):
        """A filter from the window's menu: for this visit, or until the game changes its own."""
        with self.writing:
            self.picked = source.key, active_filter(self.folder())
            return self.follow(again=True)

    def target(self, sources=None):
        """The filter at hand, and whether the game reads it now; None without one (`why`)."""
        if self.at is None and not self.why:
            self.follow()
        at = self.at
        if at is None:
            return None
        found = resolve(self.layer, self.sources() if sources is None else sources, at.source.key)
        if found is not None and (found.source.key, found.in_place) == (at.source.key, at.in_place):
            return found
        return replace(at, active=False)

    def source(self, sources=None):
        target = self.target(sources)
        return target.source if target is not None else None

    def check_game(self):
        """Before a change: has the player chosen another filter in the game since, it goes nowhere."""
        with self.writing:
            before, now = self.target(), self._looked_up()
            if now is None and before is None or now is not None and before is not None and (
                    now.source.key, now.in_place) == (before.source.key, before.in_place):
                return
            self.follow(again=True)
            raise self.moved()

    def moved(self):
        """What a click meant for the filter of before is told."""
        if self.at is None:
            return FilterTrouble(self.missing())
        key = "moved_here" if self.elsewhere() else "moved"
        return FilterTrouble(text(key, self.language, name=self.at.source.name))

    def missing(self, short=False):
        """Why nothing can be changed without a filter at hand; short: only why."""
        why = f"{text(self.why or 'no_filter', self.language)}."
        return why if short else f"{why} {text('error_nothing', self.language)}"

    def document(self, source):
        """The parsed filter below the rules, read again only when the file changed. A local filter the Runbook has
        changed gives its original."""
        if source is None:
            return None
        try:
            stat = source.path.stat()
        except OSError:
            return None
        key = str(source.path)
        cached = self.cache.get(key)
        if cached and cached[:2] == (stat.st_mtime_ns, stat.st_size):
            return cached[2]
        raw = source.path.read_bytes()
        original = Original(raw, source.path) if source.online or source.runbook else self.files.original(source.path, raw)
        # A change of the rules rewrites the file, the original stays: no need to parse it again.
        document = cached[2] if cached and cached[3] == original.sha else original.document
        # The source and the filter the game reads now: a few files, the oldest goes.
        self.cache.pop(key, None)
        while len(self.cache) >= 3:
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = (stat.st_mtime_ns, stat.st_size, document, original.sha)
        return document

    def effective(self, source):
        """The filter as the game reads it once the Runbook's file is reloaded: the source with the player's rules
        (colours aside). The pop-up and the item test judge with it, so an item a rule hides already says so."""
        document = self.document(source)
        rules = [rule for rule in self.layer.rules if rule.enabled]
        palette = self.layer.palette
        if document is None or (not rules and not palette) or source.runbook:
            return document
        key = (str(source.path), self.cache.get(str(source.path), (None,) * 4)[3], palette,
               tuple(json.dumps(rule.dump(), sort_keys=True) for rule in rules))
        if self.composed is not None and self.composed[0] == key:
            return self.composed[1]
        # In the chosen colours, too: the pop-up shows each label as the game draws it.
        composed = parse_filter(build_filter(document, Layer(rules=rules, palette=palette)), source.path)
        self.composed = (key, composed)
        return composed

    def read_again(self):
        """The rules, where their file was locked at the start."""
        if self.layer.trouble == "locked":
            layer = Layer.load(self.layer_path, aside=True)
            if layer.trouble != "locked":
                self.layer = layer

    def writable(self):
        """Nothing goes over rules nobody could read: neither their file nor the filter with them."""
        if self.layer.trouble == "locked":
            raise FilterTrouble(text("rules_locked", self.language))

    def catch_up(self):
        """Another filter chosen in the game, or a new export of the one at hand, while the Runbook ran."""
        self.read_again()
        try:
            with self.writing:
                self.follow()
                if self.outdated():
                    self.write()
        except Exception:  # noqa: BLE001 - the pop-up still opens on the old file
            logging.warning("Itemfilter: Abgleich mit FilterBlade fehlgeschlagen.", exc_info=True)
        self.renew_plan()

    def outdated(self):
        """Whether the filter at hand was exported or synced anew since the rules went in."""
        target = self.target()
        return target is not None and not target.orphan and needs_update(self.layer, target.source)

    def renew_plan(self):
        """The filter the player built himself goes over a new export as well, beside the Tk thread: building takes
        half a second."""
        root = getattr(self.app, "root", None)
        if not poe2_filter_state.OWN_FILTER or self.renewing or root is None or not self.plan_path.exists():
            return
        from poe2_overlay_controls import guard_tk_finalizers

        guard_tk_finalizers()  # the garbage collector may run in the worker
        box, self.renewing = [], True
        Thread(target=lambda: box.append(self._renewed()), name="item-filter-renew", daemon=True).start()

        def wait():
            if not box:
                root.after(200, wait)
                return
            self.renewing = False
            if box[0] is not None:
                self._plan_renewed(*box[0])

        root.after(200, wait)

    def _renewed(self):
        """Beside the Tk thread: what poe2_item_filter_build.renew_plan returns, None when it could not."""
        try:
            with self.writing:
                return renew_plan(Plan.load(self.plan_path), self.sources(),
                                  trade_prices(self.plan_path.parent, self.app), self.folder(), self.backups)
        except Exception:  # noqa: BLE001 - the file of before still works
            logging.warning("Itemfilter: Eigener Filter nicht erneuert.", exc_info=True)
            return None

    def _plan_renewed(self, fresh, changed):
        """The file is new: the plan learns so, with whatever the player answered meanwhile."""
        window = self.window if self.window is not None and self.window.window.winfo_exists() else None
        plan = window.state.plan if window is not None else Plan.load(self.plan_path)
        if window is not None and window.state.trouble == "locked":
            return
        if plan.written != fresh.written or plan.source_stamp == fresh.source_stamp:
            return  # renamed or written anew by the player in the meantime
        for name in WRITTEN:
            setattr(plan, name, getattr(fresh, name))
        plan.save(self.plan_path)
        if window is not None:
            window.refresh()
        if changed:
            self.flash("plan_taken")

    def flash(self, key, **values):
        """A line in the HUD, where one is up."""
        current = getattr(self.app, "current", None)
        if current is not None and hasattr(current, "flash"):
            current.flash(text(key, self.language, **values))

    def write(self):
        """Lay the rules over the filter at hand: a local one in its own file, an online one in the Runbook's copy.
        Returns the path. Filter and rules are saved both or not at all."""
        with self.writing:
            self.writable()
            target, layer = self.target(), self.layer
            if target is None:
                raise FilterTrouble(self.missing())
            if target.orphan:
                raise FilterTrouble(text("orphan", self.language))
            before = {name: getattr(layer, name) for name in ("source", "source_path", "written", "source_stamp", "copy")}
            if target.in_place:
                back = apply_in_place(layer, target.source, self.files, self.backups)
            else:
                path = target.path
                if path is not None and (not path.parent.is_dir() or path.is_file() and not is_runbook_file(path)):
                    path = None  # the game folder of before, or a filter of the player's by that name
                document = self.document(target.source)
                path = path or output_path(self.folder(), target.source.name, target.source.path)
                old = path.read_bytes() if path.is_file() else None
                if old is not None and digest(old) != layer.copy:
                    self.files.keep(path, old)  # changed by hand since: its source knows nothing of that
                apply_layer(layer, target.source, self.folder(), self.backups, document, path)
                back = (lambda: write_filter(path, old)) if old is not None else lambda: path.unlink(missing_ok=True)
            try:
                layer.save(self.layer_path)
            except Exception:
                try:
                    if back is not None:
                        back()
                except OSError:
                    logging.warning("Itemfilter: Filter nicht zurückgesetzt.", exc_info=True)
                for name, value in before.items():
                    setattr(layer, name, value)
                raise
            return Path(layer.written)

    def take_over(self):
        """The rules of the filter used before go over this one, too; those it has of its own stay and, numbered after
        them, keep the last word (rule_order). Returns their number."""
        with self.writing:
            self.check_game()
            offered, settled = self.offers(), self.layer.settled
            if not offered:
                return 0
            self.layer.settled = True
            try:
                self.set_rules([replace(rule, id="") for rules in (offered, self.layer.rules)
                                for rule in sorted(rules, key=rule_number)])
            except Exception:
                self.layer.settled = settled
                raise
            return len(offered)

    def offers(self):
        """The rules of the filter used before that this one can have, as long as nobody said whether it shall."""
        target = self.target()
        return self.layer.offered() if target is not None and not target.orphan else []

    def decline(self):
        """The rules of the filter used before stay with it."""
        with self.writing:
            self.writable()
            self.layer.settled = True
            try:
                self.layer.save(self.layer_path)
            except Exception:
                self.layer.settled = False
                raise

    def add_rule(self, rule):
        with self.writing:
            self.check_game()
            self.layer.add(rule)
            try:
                return self.write()
            except Exception:
                self.layer.rules.remove(rule)
                raise

    def remove_rule(self, rule):
        with self.writing:
            self.writable()
            self.check_game()
            old = list(self.layer.rules)
            if rule in old:
                self.layer.rules.remove(rule)
            try:
                return self.write()
            except Exception:
                self.layer.rules = old
                raise

    def set_rules(self, rules):
        """The layer with these rules, written at once; new rules get their ids. Back to the old list on failure."""
        with self.writing:
            self.check_game()
            old = list(self.layer.rules)
            self.layer.rules = [rule for rule in rules if rule.id]
            for rule in rules:
                if not rule.id:
                    self.layer.add(rule)
            try:
                return self.write()
            except Exception:
                self.layer.rules = old
                raise

    def in_game(self):
        """(name of the filter with the rules, "" while there is none yet; whether the game uses it)."""
        target = self.target()
        if target is None or target.path is None:
            return "", False
        return target.path.stem, target.active

    def chosen(self):
        """The filter the game names in its config, as a source (None: none or not found)."""
        name = active_filter(self.folder())
        if not name:
            return None
        return next((source for source in self.sources() if name in (source.path.stem, source.path.name)), None)

    def elsewhere(self):
        """Whether the game reads another filter than the one shown, or none; for an online one without rules it reads
        that one itself."""
        target = self.target()
        if target is None or target.active:
            return False
        chosen = self.chosen()
        return bool(self.layer.rules) or chosen is None or chosen.key != target.source.key

    def live(self, source):
        """(the filter the game reads now, whether it is the one with the rules). That one is the source with the
        rules; any other file the game reads as it is. Fabi played with his online filter while the pop-up judged
        with his rules and said "hidden" (22.12.2026)."""
        if not self.elsewhere():
            return self.effective(source), True
        chosen = self.chosen()
        if chosen is None:
            return self.document(source), False
        # Another local filter may have rules of its own in it; the game reads them, too.
        return self.document(chosen) if chosen.online or chosen.runbook else read_filter(chosen.path), False

    def area_level(self):
        """The level the filter's AreaLevel conditions see: the area the player is in, from the client log. Towns
        and hideouts have a low level of their own and say nothing about drops; there a campaign character counts
        its own level, anyone else the endgame's 80."""
        fallback = self.layer.area_level or 80
        try:
            import server
            from poe2_r18_features import hub_kind

            status = server.get_location_status()
            level, zone = status.get("area_level"), status.get("zone") or ""
            if isinstance(level, int) and not isinstance(level, bool) and 1 <= level <= 100 and not hub_kind(zone):
                return level
            if getattr(self.app, "in_endgame", None) is False:
                character = status.get("character_level") or status.get("manual_level")
                if isinstance(character, int) and not isinstance(character, bool) and 1 <= character < 65:
                    return character
        except Exception:  # noqa: BLE001 - without the log the endgame's level stands
            logging.debug("Itemfilter: Gebietsstufe nicht gelesen.", exc_info=True)
        return fallback

    def hotkey_text(self):
        from poe2_hotkeys import display_hotkey

        key = getattr(self.app, "keys", {}).get(ITEM_FILTER_ACTION, "") or "Alt+F"
        return display_hotkey(key, self.language == "en")

    # ---------------------------------------------------------------------------------------- entry points

    def press(self, item_text=None):
        """The hotkey: an item copied in game opens the pop-up, nothing (or no item) the window."""
        item = read_item(item_text) if item_text else None
        if item is None or not (item.base or item.item_class):
            self.open_window()
            return
        turn = self.turn
        self.catch_up()
        if self.turn != turn and self.window is not None and self.window.window.winfo_exists():
            self.window.refresh()
        if self.popup is not None and self.popup.window.winfo_exists():
            self.popup.window.destroy()
        self.popup = FilterPopup(self, item)

    def open_window(self, tab=""):
        """The window (poe2_filter_window). tab: "changes" leads to the rules over the FilterBlade filter."""
        self.catch_up()
        self.tell_popup()
        look = getattr(self.app, "window_look", None)
        if self.window is not None and self.window.window.winfo_exists() and self.window.drawn_for != (
                self.language, look):
            self.window.close()  # drawn in the language or the colours of before
        elif callable(misplaced := getattr(self.app, "_misplaced", None)) and misplaced(self.window):
            self.window.close()
        if self.window is not None and self.window.window.winfo_exists():
            self.window.refresh()
            self.window.window.deiconify()
            self.window.window.lift()
            self.window.window.focus_force()
        else:
            from poe2_filter_window import FilterWindow

            self.window = FilterWindow(self)
        if tab:
            self.window.show_page(tab)

    def tell_popup(self):
        """Another filter came to hand beside an open pop-up: it is about that one now, too."""
        if self.popup is not None and self.popup.window.winfo_exists():
            self.popup.keep_up()

    def sync_in_background(self, local=True):
        """At start: the filter the game has chosen, and whether it was exported or synced anew since the Runbook wrote
        it, or still has a colour set that is gone, so the rules and colours go over the export again. local=False: only
        over the Runbook's copy of an online filter. The file work runs aside; the HUD hears of it once it is done."""
        self.read_again()
        self.renew_plan()
        if not self.layer.written and not self.layer.shelf:
            return

        def work():
            try:
                with self.writing:
                    self.follow(again=True)
                    if not self.outdated() or not local and self.target().in_place:
                        return
                    exported = bool(self.layer.source_stamp)  # Layer.load clears it for a retired colour set
                    self.write()
                    rules = len([rule for rule in self.layer.rules if rule.enabled])
                    self.sync_result = (("updated", rules) if rules and exported else
                                        ("coloured", self.layer.palette) if self.layer.palette else ("written", 0))
            except Exception as error:  # noqa: BLE001 - a broken filter must not stop the Runbook
                logging.warning("Itemfilter: Abgleich mit FilterBlade fehlgeschlagen.", exc_info=True)
                self.sync_result = ("error", str(error))

        Thread(target=work, name="item-filter-sync", daemon=True).start()
        self._await_sync(time.monotonic() + 30)

    def warm(self):
        """Ready the first press: read the filter aside and make the pop-up's button looks while the HUD idles.
        Without it the first pop-up took about 0.3 s, every later one 25-50 ms."""
        if not getattr(self.app, "keys", {}).get(ITEM_FILTER_ACTION, "Alt+F"):
            return  # no hotkey, no pop-up

        def work():
            try:
                self.effective(self.source())
            except Exception:  # noqa: BLE001 - the press reads it again and says what is wrong
                logging.debug("Itemfilter: Vorlesen fehlgeschlagen.", exc_info=True)

        Thread(target=work, name="item-filter-warm", daemon=True).start()
        root = getattr(self.app, "root", None)
        if root is not None:
            root.after(1500, self._warm_looks)

    def _warm_looks(self, step=0):
        """One button look per pass of the event loop (about 30 ms each), so the HUD does not stall."""
        guide = getattr(self.app, "current", None)
        if guide is None or getattr(self.app, "closed", False) or self.popup is not None:
            return
        try:
            window = guide.window
            family = tkfont.Font(root=window, font=guide.ui_font(10)).actual("family")
            colors = _theme_palette(guide.theme)
            zoom = popup_zoom(self.app)
            looks = PlanLooks.of(window, colors, family, max(1.0, guide.layout.px(100) / 100) * zoom, zoom=zoom)
            # The pills the pop-up draws: tiers on the card, options and buttons on the ground.
            wanted = (("plain", 12, colors.card), ("plain", 12, colors.shell), ("selected", 12, colors.shell),
                      ("plain", 13, colors.shell), ("primary", 14, colors.shell))
            if step >= len(wanted):
                return
            tone, size, ground = wanted[step]
            looks.button(tone, ground, size=size)
            window.after(60, lambda: self._warm_looks(step + 1))
        except (tk.TclError, AttributeError, TypeError):
            logging.debug("Itemfilter: Aussehen nicht vorbereitet.", exc_info=True)

    def _await_sync(self, deadline):
        root = getattr(self.app, "root", None)
        if root is None:
            return
        if self.sync_result is None:
            if time.monotonic() < deadline:
                root.after(400, lambda: self._await_sync(deadline))
            return
        kind, value = self.sync_result
        self.sync_result = None
        if kind == "updated":
            self.flash("update_taken", count=value)
        elif kind == "coloured":
            self.flash("colours_taken", look=PALETTES[value].names[language_index(self.language)])


def controller(app):
    """The app's one ItemFilter, made on first use."""
    found = getattr(app, "item_filter", None)
    if found is None:
        found = ItemFilter(app)
        app.item_filter = found
    return found


# -------------------------------------------------------------------------------------------- shared widgets


class _Looks:
    """Fonts, palette and small widget helpers shared by the pop-up and the window."""

    def other_filter(self):
        """The hint while the game does not read the filter with the rules."""
        owner, target = self.owner, self.owner.target()
        key = ("game_filter_gone" if active_filter(owner.folder()) else "no_game_filter") if owner.chosen() is None \
            else "choose_online" if target.source.online and owner.layer.rules else "choose_local"
        return self.t(key, name=owner.in_game()[0] or target.source.name)

    def after_change(self):
        """What is left to do in the game: reload the filter, or choose it there the first time."""
        name, active = self.owner.in_game()
        return self.t("reload") if active else self.t("choose_once", name=name)

    def setup_looks(self, window, theme, family, scale, zoom=1):
        self.colors = _theme_palette(theme)
        self.looks = PlanLooks.of(window, self.colors, family, scale * zoom, zoom=zoom)
        self.px = self.looks.px
        self.family = family
        self.sand = brand_sand(theme)

    def brand(self, parent, name, *, points=BRAND_POINTS, icon=BRAND_ICON_SIZE, **pack):
        """The brand line (poe2_overlay_controls.BrandTitle): icon, "Buildschmiede Runbook", sand dot, `name`."""
        widget = BrandTitle(parent, name, px=self.px, family=self.family, text=self.colors.text, sand=self.sand,
                            points=points, icon=icon)
        if pack:
            widget.pack(**pack)
        return widget

    def font(self, points, weight="normal"):
        return (self.family, points, weight)

    def t(self, key, **values):
        return text(key, self.language, **values)

    def label(self, parent, value, *, color=None, points=11, weight="normal", wrap=None, **pack):
        widget = tk.Label(parent, text=value, bg=parent.cget("bg"), fg=color or self.colors.text, bd=0,
                          font=self.font(points, weight), anchor="w", justify="left",
                          wraplength=self.px(wrap) - 2 if wrap else 0)
        if pack:
            widget.pack(**pack)
        return widget

    def card(self, parent, *, fill=None, padx=14, pady=10):
        fill = fill or self.colors.card
        return RoundCard(parent, self.looks, fill=fill, edge=fill, ground=parent.cget("bg"), padx=padx, pady=pady)

    def experimental(self, parent):
        """The strip that says that the filter tools are still being tried out."""
        card = self.card(parent, fill=NOTE_FILL, padx=16, pady=8)
        said = self.label(card.body, self.t("experimental"), color=NOTE_INK, points=12, weight="bold", side="left",
                          padx=(0, self.px(12)))
        self.label(card.body, self.t("experimental_hint"), points=12, side="left").configure(
            wraplength=self.px(INNER - 32 - 12) - said.winfo_reqwidth())
        # In a window not shown yet the card would ask for one pixel, and the pop-up opened too low for its last row.
        card.update_idletasks()
        card.configure(height=card.body.winfo_reqheight() + 2 * self.px(8))
        return card

    def pill(self, parent, value, command, *, tone="plain", size=10, padx=10, pady=4):
        return Pill(parent, value, command, looks=self.looks, tone=tone, size=size, padx=padx, pady=pady,
                    ground=parent.cget("bg"))

    def flow(self, parent, entries, chosen, pick, *, width, size=9, into=None, padding=(6, 1)):
        """Pills that wrap into as many rows as the width (logical pixels) needs. into collects (key, pill)."""
        wrap = tk.Frame(parent, bg=parent.cget("bg"))
        pills = [self.pill(wrap, caption, lambda key=key: pick(key), tone="selected" if key in chosen else "plain",
                           size=size, padx=padding[0], pady=padding[1]) for key, caption in entries]
        if into is not None:
            into += [(key, pill) for (key, _), pill in zip(entries, pills)]
        wrap.update_idletasks()
        limit, gap = self.px(width), self.px(4)
        row, used = None, 0
        for pill in pills:
            need = pill.winfo_reqwidth() + gap
            if row is None or used + need > limit:
                row = tk.Frame(wrap, bg=wrap.cget("bg"))
                row.pack(fill="x")
                used = 0
            pill.pack(in_=row, side="left", padx=(0, gap), pady=self.px(2))
            pill.lift(row)
            used += need
        return wrap

    def chip_row(self, parent, entries, chosen, pick, *, size=10, into=None):
        """Pills of which one or several are chosen (blue). into collects (key, pill)."""
        row = tk.Frame(parent, bg=parent.cget("bg"))
        for key, caption in entries:
            pill = self.pill(row, caption, lambda key=key: pick(key), tone="selected" if key in chosen else "plain",
                             size=size, padx=8, pady=2)
            pill.pack(side="left", padx=(0, self.px(5)), pady=self.px(2))
            if into is not None:
                into.append((key, pill))
        return row


# -------------------------------------------------------------------------------------------- the pop-up


def look_of(blocks):
    """The look the game draws from the blocks an item met, in their order: Continue blocks first, the deciding one
    last; a later block sets what an earlier one set again."""
    look = {}
    for block in blocks:
        if block is None:
            continue
        for action in block.actions:
            if action.keyword != "Continue":
                look[action.keyword] = action.values
    return look


def verdict_look(verdict):
    if verdict is None or verdict.block is None:
        return {}
    return look_of([*verdict.decorators, verdict.block])


def short_name(name, limit=15):
    """A base name that fits a small label: "Simulacrum Splinter" -> "Splinter"."""
    return name if len(name) <= limit else name.split()[-1]


BEAMS = {"Red": "#e0403a", "Purple": "#a64dff", "Blue": "#4a7dff", "Pink": "#ff5fd2", "Orange": "#ff9a2e",
         "Yellow": "#f2d04a", "White": "#f0f0f0", "Green": "#4ad46a", "Cyan": "#4ae0e0", "Brown": "#9a6a3a",
         "Grey": "#9a9a9a"}
SHAPES = {"Star": "★", "Kite": "◆", "Pentagon": "⬟", "Circle": "●", "Diamond": "◆", "Hexagon": "⬢", "Square": "■",
          "Triangle": "▲", "Cross": "✚", "Moon": "☾", "Raindrop": "●", "UpsideDownHouse": "⬟"}
GAME_SCENE = "#151515"  # the dark ground in game behind the labels
GONE = "#6d7178"
TIP_DELAY = 400  # ms over the i before its tooltip shows, as over a term in the HUD (poe2_term_tooltip.DELAY_MS)
TIP_WIDTH = 420  # logical pixels a tooltip line wraps at, as in the HUD (poe2_term_tooltip.MAX_WIDTH)
# Points per filter font size of a label: in the head, of the steps, of the ladder. A long name gets smaller letters, down to
# LEAST points, before it loses its end.
HEAD_SCALE, STEP_SCALE, LADDER_SCALE, LEAST = .44, .4, .37, 9


def _label_points(look, scale):
    """The points a label of the game shows its name in, from the filter's font size (32 without one)."""
    values = look.get("SetFontSize", ("32",))
    size = int(values[0]) if values and values[0].isdigit() else 32
    return max(LEAST, round(size * scale))


def _has_icon(look):
    icon = look.get("MinimapIcon")
    return bool(icon and len(icon) >= 3 and icon[0] != "-1")


def popup_zoom(app):
    scale = getattr(getattr(getattr(app, "current", None), "layout", None), "scale", 100)
    return (scale / 100 if isinstance(scale, (int, float)) and scale > 0 else 1) * text_share(app)


class FilterPopup(_Looks):
    """Beside the mouse over the game (Fabi's choice A, 19.12.2026): the item as the game shows it, big tiles that act
    at once, "more" and "less prominent", and the ladder of every step behind "Details"."""

    def __init__(self, owner, item):
        self.owner, self.app, self.item = owner, owner.app, item
        self.language = owner.language
        guide = self.app.current
        self.guide = guide
        self.window = window = tk.Toplevel(guide.window)
        window.withdraw()
        window.overrideredirect(True)
        self.look_family = tkfont.Font(root=window, font=guide.ui_font(10)).actual("family")
        self.shrink = 1  # below 1 where the screen is too low for all of it
        self.size_looks()
        window.configure(bg=self.colors.shell)
        self.body = None
        self.drag = None  # (pointer x, pointer y, window x, window y) while the head is dragged
        self.tip = self.tip_job = None  # the i's tooltip and its timer
        bind_own(window, "<Destroy>", self.hide_tip)  # Escape and the next item end it without close()
        self.previews = {}  # +1/-1: the look "more" / "less prominent" lead to, None for hidden
        self.error = ""  # why the last click changed nothing; gone with the next one
        self.scroll = None  # the middle, where even the smallest size is too high for the screen
        self.turn = owner.turn  # another filter chosen in the game: the pop-up starts anew on that one
        self.sources = owner.sources()
        self.source = owner.source(self.sources)
        self.area_level = owner.area_level()
        # Judged as it lay on the ground: identified magic and rare gear dropped unidentified (Fabi, 22.12.2026).
        self.item, self.identified_copy = as_dropped(item)
        item = self.item
        self.tier = item.unid_tier
        self.view = "main"  # "main", "ladder" (Details) or "amount" (from a stack like Divine)
        self.history = []  # (rules before, message, hide tile, whether the offer was answered) of each change, for undo
        self.message = ""
        self.made = None  # the hide tile the player pressed here
        self.offered = []  # the tiles as they were when it was pressed
        self.blocked_by = None
        self.blocked_maybe = False
        self.options = False  # "Mehr" open
        self.rarities = {item.rarity} if item.rarity in GEAR_RARITIES else set()
        self.endgame = self.area_level >= 65  # a rule made in the campaign counts there, too
        self.keep_top = True
        self._read()
        self._evaluate()
        self.draw()
        self.place()

    def size_looks(self):
        """The writing and the spacing follow the zoom and the text size of the options, as in the price check."""
        layout = self.guide.layout
        zoom = popup_zoom(self.app) * self.shrink
        self.setup_looks(self.window, self.guide.theme, self.look_family, max(1.0, layout.px(100) / 100), zoom)

    def font(self, points, weight="normal"):
        return (self.family, self.looks.pt(points), weight)

    # ---------------------------------------------------------------------------------------- state

    def _read(self):
        try:
            self.document = self.owner.effective(self.source)
            self.game, self.game_is_runbook = self.owner.live(self.source)
        except OSError:
            logging.warning("Itemfilter: Filter nicht lesbar.", exc_info=True)
            self.document, self.game, self.game_is_runbook = None, None, True
        if self.game is None or self.document is None:
            self.game, self.game_is_runbook = self.document, True
        self.filterblade = without_rules(self.document)

    def _judged_item(self):
        tier = self.tier or (self.shown_tiers[0] if getattr(self, "shown_tiers", None) else None) or (
            max(self.tiers) if getattr(self, "tiers", None) else None)
        return replace(self.item, unid_tier=tier) if tier else self.item

    def _evaluate(self):
        document, game = self.document, self.game
        # The tiers as the game shows them now: the player sees the item, so it lies at a tier the game shows.
        self.tiers = tier_outcomes(game, self.item, self.area_level) if game else {}
        self.shown_tiers = None
        if game is None:
            self.verdict = self.game_verdict = None
        else:
            if self.tier is None and self.tiers:
                # The copy does not say the tier: the rule of the lowest tier the game shows explains it; none at
                # all means the filter hides it at every tier.
                self.shown_tiers = [tier for tier, verdict in self.tiers.items() if verdict.shown is not False]
            self.game_verdict = evaluate(game, self._judged_item(), self.area_level)
            # With the player's rules: the same as the game's once it reads the Runbook's file.
            self.verdict = self.game_verdict if game is document else evaluate(document, self._judged_item(),
                                                                               self.area_level)
        shown = self.verdict is None or self.verdict.shown is not False
        self.choices = choices_for(self.item, document, self.language, shown=shown) if document else []
        block = self.verdict.block if self.verdict else None
        self.own = next((rule for rule in self.owner.layer.rules if block is not None and block.runbook
                         and rule.id == block.tier), None)
        if self.own is not None and self.own.kind != "style":
            self.choices.insert(0, Choice("remove", self.t("remove_rule"), describe_rule(self.own, self.language),
                                          self.own))
        if self.made is not None and self.offered:
            # A tile stays where it was while it is chosen: pressing it again takes it back.
            self.choices = list(self.offered)
        self._ladder(block)

    def _ladder(self, block):
        # The ladder: FilterBlade's own decision names the kind, the player's rule the step it shows now.
        self.base_verdict = evaluate(self.filterblade, self._judged_item(), self.area_level) \
            if self.filterblade is not None else None
        base_block = self.base_verdict.block if self.base_verdict else None
        family_style = "" if base_block is not None and base_block.kind != "Hide" else self._show_style()
        self.steps = look_ladder(self.filterblade, base_block, family_style)
        self.base_step = step_of(self.steps, base_block)
        now = step_of(self.steps, block)
        self.step = now if now is not None else (self.base_step or 0)
        self.stacked = bool(base_block is not None and self.item.stack_size and any(
            step.stack for step in self.steps))
        self.stacks = stack_steps(self.filterblade, base_block) if self._stackable() else ()

    def _stackable(self):
        return self.item.rarity not in GEAR_RARITIES + ("Unique",) and bool(self.item.base) and bool(
            re.search(r"Stack Size|Stapelgröße", self.item.raw or ""))

    def _show_style(self):
        """The style FilterBlade gives such an item where it shows it: the look a hidden one comes back in."""
        if self.document is None:
            return ""
        for tier in (5, 4, 3):
            verdict = self.tiers.get(tier)
            if verdict and verdict.shown and verdict.block is not None and verdict.block.style \
                    and not verdict.block.runbook:
                return verdict.block.style
        return "gear_highlightedsize" if self.item.rarity in GEAR_RARITIES else ""

    def _bases(self):
        return (self.item.base, *self.item.alternatives) if self.item.resolved else ()

    def _scope(self):
        """The items a change of look is about: this base (in this rarity, at this tier when the copy names one)."""
        bases = self._bases()
        if not bases:
            return None
        rarities = (self.item.rarity,) if self.item.rarity in GEAR_RARITIES + ("Unique",) else ()
        tier = self.tier if not self.item.identified and self.item.rarity in ("Magic", "Rare") else None
        classes = (self.item.item_class,) if self.item.item_class in known_classes() else ()
        return Rule("", kind="style", classes=classes, bases=bases, rarities=rarities, endgame=False,
                    min_tier=tier, max_tier=tier)

    def rule(self, key):
        """The hide (or show) rule a tile would write, with the options of "Mehr"."""
        choice = next((choice for choice in self.choices if choice.key == key), None)
        if choice is None:
            return None
        if key == "remove":
            return choice.rule
        rule = replace(choice.rule)
        if rule.rarities and self.rarities:
            rule.rarities = tuple(rarity for rarity in GEAR_RARITIES if rarity in self.rarities) or rule.rarities
        if rule.kind == "show":
            rule.style = self._show_style()
        rule.endgame = self.endgame
        if key not in ("class", "except") or not self.keep_top:
            rule.keep_bases = ()
        elif self.item.base in rule.keep_bases:
            # The player pressed on one of the top bases: that one goes, the other top bases stay.
            own = self._bases()
            rule.drop_bases = own
            rule.keep_bases = tuple(base for base in rule.keep_bases if base not in own)
        return rule

    def _kept(self, rule):
        """The top bases a class rule keeps: the pressed item goes even if it is one of them."""
        own = self._bases()
        return [base for base in rule.keep_bases if base not in own]

    # ---------------------------------------------------------------------------------------- words

    def base_name(self):
        info = base_info(self.item.base)
        return info[0] if info and self.language == "de" else self.item.base

    def class_name(self):
        klass = self.item.item_class
        return german_class(klass) if self.language == "de" else klass

    def _item_line(self):
        item = self.item
        rarity = display_label(RARITY_NAMES[item.rarity], self.language) if item.rarity in RARITY_NAMES else ""
        tier = self.tier or (self.shown_tiers[0] if self.shown_tiers and len(self.shown_tiers) == 1 else None)
        stack = self.t("stack", n=item.stack_size) if self._stackable() else ""
        defence = defence_label(item.defence, self.language) if item.item_class in ARMOUR_CLASSES else ""
        parts = (self.class_name(), rarity, f"T{tier}" if tier else "", stack, defence)
        return " · ".join(part for part in parts if part)

    def frozen(self):
        """A copy whose source is gone shows what the game does with it, but nothing in it can be changed."""
        target = self.owner.target()
        return target is not None and target.orphan

    def item_words(self, choice):
        """What a tile is about, behind "Ausgeblendet:": the item alone, or all of its kind."""
        base, klass = self.base_name(), self.class_name()
        if choice.key in ("class", "show_class"):
            return self.t("all_of", klass=klass)
        if choice.key == "except":
            return self.t("all_but", klass=klass, base=base)
        if choice.key == "defence":
            first, _, last = defence_label(self.item.defence, self.language).rpartition("/")
            if first:
                first = first if self.language == "en" else first.replace("/", ", ")
                return self.t("defences_all", first=first, last=last)
            return self.t("defence_all", label=last)
        return base

    def step_words(self, index):
        """What a step is called: "T3 (ab 4 Stück)", "Divine Orb", "weg". One without a name is the only one of its
        kind: FilterBlade's own look of the item."""
        step = self.steps[index]
        if step.key == "hide":
            return self.t("step_hide")
        if step.key.startswith("like:"):
            name = step.key[5:]
            info = base_info(name)
            return info[0] if info and self.language == "de" else name
        if step.stack:
            return f"{step.label or self.t('filterblade')} ({self.t('from_stack', n=step.stack)})"
        return step.label or self.t("filterblade")

    def tile_words(self, choice):
        rule = choice.rule
        base, klass = self.base_name(), self.class_name()
        gear = self.item.rarity in GEAR_RARITIES
        if choice.key == "base":
            if gear:
                return self.t("only_out", base=base), self.t("every_tier")
            return self.t("base_out", base=base), self.t("base_out_hint")
        if choice.key == "class":
            hint = self.t("class_hint")
            kept = self._kept(rule)
            if kept and self.keep_top:
                hint += " · " + self.t("top_stay", count=len(kept))
            return self.t("class_out", klass=klass), hint
        if choice.key == "defence":
            label = defence_label(self.item.defence, self.language)
            first, _, last = label.rpartition("/")
            if first:
                # Two defences as words: „Rüstung/Ausweichwert-Teile“ is wider than the tile and broke anywhere.
                first = first if self.language == "en" else first.replace("/", ", ")
                return self.t("defences_out", first=first, last=last), choice.detail
            return self.t("defence_out", label=label), choice.detail
        if choice.key == "except":
            return self.t("except_out"), self.t("except_hint", base=base)
        return choice.title, choice.detail

    # ---------------------------------------------------------------------------------------- drawing

    def draw(self, scrolled=False):
        """Build the content in a new frame and swap it in at once. Its widgets are made before they show, which
        is several times faster than in the visible pop-up, and no half-drawn state flickers."""
        px = self.px
        self.hide_tip()  # its i goes with the old content
        self.previews = {}
        shell = self.colors.shell
        body = tk.Frame(self.window, bg=shell)
        # What a change says and the buttons stand at the bottom, whatever the height; the rest scrolls if it must.
        bottom = tk.Frame(body, bg=shell)
        bottom.pack(side="bottom", fill="x", padx=px(MARGIN), pady=(0, px(20)))
        self.scroll = SlimScroll(body, shell, px, thumb=mix_color(shell, self.colors.text, .3)) if scrolled else None
        content = tk.Frame(self.scroll.body if scrolled else body, bg=shell)
        content.pack(fill="both", expand=True, padx=(px(MARGIN), px(MARGIN - 10 if scrolled else MARGIN)),
                     pady=(px(16), 0))
        if scrolled:
            self.scroll.frame.pack(fill="both", expand=True)
        if self.document is None:
            self._draw_brand(content)
            self._draw_missing(content)
        else:
            self._draw_head(content)
            if self.view == "ladder":
                self._draw_ladder(content)
            elif self.view == "amount":
                self._draw_amount(content)
            else:
                self._draw_main(content)
            if self.options and self.view == "main" and not self.frozen():
                self._draw_options(bottom)
            self._draw_error(bottom)
            self._draw_toast(bottom)
        self._draw_buttons(bottom)
        if scrolled:
            self.scroll.bind_wheel(body)
        old, self.body = self.body, body
        if old is not None:
            old.destroy()
        body.pack(fill="both", expand=True)

    def disc(self, parent, ref, size, *, glyph=None, sign=None, color=None, **pack):
        """A round picture of Design C: the item's art, a glyph, or a sign (▲ ▼) in the dark disc."""
        px, bg = self.px, parent.cget("bg")
        if sign:
            canvas = tk.Canvas(parent, width=px(size), height=px(size), bg=bg, highlightthickness=0, bd=0)
            canvas.create_oval(1, 1, px(size) - 1, px(size) - 1, fill=DISC, width=0)
            canvas.create_text(px(size) / 2, px(size) / 2, text=sign, fill=color or self.colors.text,
                               font=self.font(max(8, round(size * .32)), "bold"))
            widget = canvas
        else:
            image = disc_icon(self.window, px(size), art=ref or None, glyph=None if ref else glyph,
                              color=color or self.colors.text)
            widget = tk.Label(parent, image=image, bg=bg, bd=0)
            widget.image = image
        if pack:
            widget.pack(**pack)
        return widget

    def game_label(self, parent, look, text, *, small=False, gone=False, marks=None, scale=None, room=None):
        """The label as the game draws it: colours, frame and size from the filter, with its sound, beam and
        minimap icon beside it. A small label leaves them out; marks=True gives it beam and minimap icon (the
        preview beside "more" and "less prominent"). scale: points per filter font size. room: the pixels all of it
        may take; a long name gets smaller letters first."""
        px = self.px
        box = tk.Frame(parent, bg=GAME_SCENE)
        inner = tk.Frame(box, bg=GAME_SCENE)
        inner.pack(padx=px(6 if small else 10), pady=px(4 if small else 7))
        signs = []
        if not gone and (marks if marks is not None else not small):
            effect = look.get("PlayEffect")
            if effect:
                signs.append(("┃", BEAMS.get(effect[0], "#cccccc")))
            if _has_icon(look):
                icon = look["MinimapIcon"]
                signs.append((SHAPES.get(icon[2], "●"), BEAMS.get(icon[1], "#cccccc")))
            sound = look.get("PlayAlertSound") or look.get("PlayAlertSoundPositional")
            if sound and not small:
                signs.append((f"♪{sound[0]}", self.colors.muted))
        points = _label_points(look or {}, scale or (.22 if small else .3))
        cut = "overstrike" if gone else "bold"
        if room is not None:
            wide = lambda size: measure(self.window, self.font(size, cut), text)  # noqa: E731
            beside = sum(measure(self.window, self.font(max(11, points - 2), "bold"), sign) + px(6) for sign, _ in signs)
            free = room - 2 * px(6 if small else 10) - 2 * px(6) - 2 * max(1, px(1.5)) - beside - (px(6) if signs else 0)
            while points > LEAST and wide(points) > free:
                points -= 1
            if wide(points) > free:
                text = fit(self.window, self.font(points, cut), text, free)
        if gone:
            tk.Label(inner, text=text, bg=GAME_SCENE, fg=GONE, font=self.font(points, "overstrike"),
                     bd=0, padx=px(6), pady=px(1)).pack(side="left")
            return box
        fg = _over(parse_color(look.get("SetTextColor", ())) or (200, 200, 200, 255))
        bg = _over(parse_color(look.get("SetBackgroundColor", ())) or (0, 0, 0, 240))
        edge = _over(parse_color(look.get("SetBorderColor", ()))) if look.get("SetBorderColor") else bg
        tk.Label(inner, text=text, bg=bg, fg=fg, font=self.font(points, "bold"), bd=0, padx=px(6), pady=px(1),
                 highlightthickness=max(1, px(1.5)), highlightbackground=edge,
                 highlightcolor=edge).pack(side="left")
        if signs:
            side = tk.Frame(inner, bg=GAME_SCENE)
            side.pack(side="left", padx=(px(6), 0))
            for sign, color in signs:
                tk.Label(side, text=sign, bg=GAME_SCENE, fg=color, font=self.font(max(11, points - 2), "bold"),
                         bd=0).pack(side="left", padx=(0, px(4)))
        return box

    def _draw_brand(self, parent):
        """The brand line with the filter it is about below, as the price check names the league; the cross beside it
        (Fabi, 20.12.2026: the stream names the tool). Returns (the line, its cross)."""
        px, colors = self.px, self.colors
        top = tk.Frame(parent, bg=colors.shell)
        top.pack(fill="x", pady=(0, px(14)))
        close = self.label(top, "✕", color=colors.muted, points=16, side="right", anchor="n")
        close.configure(cursor="hand2")
        close.bind("<Button-1>", lambda _event: self.close())
        brand = BrandTitle(top, self.t("title"), px=px, text=colors.text, sand=self.sand, points=BRAND_POINTS + 1,
                           icon=BRAND_ICON_SIZE + 4, font=self.font)
        brand.pack(side="left")
        if self.source is not None:
            font = self.font(11)
            label = self.label(brand.detail, "", color=colors.muted, points=11, side="left")
            label.configure(text=fit(label, font, self.source.name, px(INNER - 100)))
            brand.show_detail()
        self.experimental(parent).pack(fill="x", pady=(0, px(12)))
        return top, close

    def _draw_head(self, parent):
        px, colors = self.px, self.colors
        head = tk.Frame(parent, bg=colors.shell)
        head.pack(fill="x")
        _top, close = self._draw_brand(head)
        card = self.card(head, padx=CARD_PAD, pady=16)
        card.pack(fill="x")
        body = card.body
        row = tk.Frame(body, bg=colors.card)
        row.pack(fill="x")
        art = item_art(self.item.base, self.item.item_class) if self.item.resolved else ""
        self.disc(row, art, ART, glyph="inventory", side="left", padx=(0, px(18)))
        words = tk.Frame(row, bg=colors.card)
        words.pack(side="left", fill="x", expand=True)
        room = INNER - 2 * CARD_PAD - ART - 18
        self.label(words, self.item.name or self.base_name(), points=20, weight="bold", fill="x", wrap=room)
        if self.item.name:
            self.label(words, self.base_name(), points=13, fill="x", wrap=room)
        self.label(words, self._item_line(), color=colors.muted, points=12, fill="x", wrap=room)
        verdict = self.game_verdict  # what the game shows now, with the filter it reads
        shown = verdict is None or verdict.shown is not False
        stack = f"{self.item.stack_size}x " if self._stackable() and self.item.stack_size > 1 else ""
        line = tk.Frame(words, bg=colors.card)
        line.pack(fill="x", pady=(px(8), 0))
        said = self.label(line, self.t("look"), color=colors.muted, points=12, side="left", padx=(0, px(12)))
        self.game_label(line, verdict_look(verdict), stack + self.base_name(), gone=not shown, scale=HEAD_SCALE,
                        room=px(room) - said.winfo_reqwidth() - px(12)).pack(side="left")
        what, where = explain(verdict.block if verdict else None, self.language)
        line = tk.Frame(words, bg=colors.card)
        line.pack(fill="x", pady=(px(8), 0))
        # What a player needs is the kind of item; the filter's own words for the rule stand behind the i.
        behind = [self.t("rule_place", place=where)] if where else []
        if not shown and self._always_shown(verdict):
            behind.append(self.t("always_show"))
        self.label(line, what, color=colors.muted, points=12, side="left", wrap=room - 34)
        info = None
        if behind:
            info = self.info_dot(line, self.t("rule_title"), "\n".join(behind))
            info.pack(side="left", padx=(px(10), 0))
        # The head moves the pop-up (Fabi, 20.12.2026: "Das Pop-up kann man auch nicht verschieben"), and so does the
        # margin around the content; the cross still closes.
        self.drag_by(*(widget for widget in _family(head) if widget not in (close, info)))
        self.drag_by(parent, cursor="")
        for note in self.game_notes():
            self.label(parent, note, color=SAND, points=12, fill="x", pady=(px(10), 0), wrap=INNER)
        if self.view == "main" and not self.message and self.owner.offers():  # after a change its message has the room
            self._draw_offer(parent)
        if self.tiers and self.view == "main" and not self.frozen():
            row = tk.Frame(parent, bg=colors.shell)
            row.pack(fill="x", pady=(px(14), 0))
            self.label(row, self.t("tier"), color=colors.muted, points=12, side="left", padx=(0, px(10)))
            for tier, outcome in self.tiers.items():
                mark = "✓" if outcome.shown else "–"
                tone = "selected" if tier == self.tier else "plain"
                self.pill(row, f"T{tier} {mark}", lambda tier=tier: self.pick_tier(tier), tone=tone, size=12, padx=9,
                          pady=2).pack(side="left", padx=(0, px(6)))
            if self.tier is None and not self.message:
                self.label(parent, self.t("tier_hint"), color=colors.muted, points=11, fill="x",
                           pady=(px(6), 0), wrap=INNER)

    def _draw_offer(self, parent):
        """One quiet tile: the rules of the filter used before come along at a click, the cross leaves them there."""
        px, colors = self.px, self.colors
        count = len(self.owner.offers())
        card = self.card(parent, padx=CARD_PAD, pady=12)
        card.pack(fill="x", pady=(px(12), 0))
        body = card.body
        close = self.label(body, "✕", color=colors.muted, points=13, side="right", padx=(px(12), 0))
        close.configure(cursor="hand2")
        close.bind("<Button-1>", lambda _event: self.decline())
        self.label(body, self.t("take_rule" if count == 1 else "take_rules", count=count), points=13, weight="bold",
                   side="left")
        self.label(body, self.t("take_hint"), color=colors.muted, points=12, side="left", padx=(px(12), 0))
        for widget in _family(card):
            if widget is not close:
                widget.bind("<Button-1>", lambda _event: self.take_over(), add="+")
                widget.configure(cursor="hand2")

    def game_notes(self):
        """What the head says besides the look: the game reads another filter than the Runbook's, and what the
        player's rules would do there; an identified copy judged as it dropped."""
        notes = []
        if self.identified_copy and not self.message:
            notes.append(self.t("as_dropped"))
        if self.frozen():
            notes.append(self.t("orphan"))
        elif not self.game_is_runbook:
            if not self.message:  # after a change its card says so
                notes.append(self.other_filter())
            mine = self.verdict is not None and self.verdict.shown is False
            theirs = self.game_verdict is not None and self.game_verdict.shown is False
            if mine != theirs and self.owner.layer.rules:
                notes.append(self.t("with_rules_hidden" if mine else "with_rules_shown"))
        return notes

    @staticmethod
    def _always_shown(verdict):
        """FilterBlade shows items the game marks "always shown" (AlwaysShow) before its hide layers. The copy does
        not say whether the game marks this one, so the pop-up cannot know: it says so."""
        return verdict is not None and any(
            block.kind == "Show" and not block.runbook and any(c.keyword == "AlwaysShow" for c in block.conditions)
            for block in verdict.maybe)

    def tile(self, parent, ref, title, detail, action, *, glyph=None, sign=None, color=None, chosen=False,
             enabled=True, info=None, wide=False):
        """A big tile that acts at once. info: (title, text) of an i in its corner; the i does not press the tile.
        wide: across the pop-up instead of one of two side by side."""
        px = self.px
        fill = self.colors.tones["selected"][0] if chosen else self.colors.card
        card = self.card(parent, fill=fill, padx=CARD_PAD, pady=14)
        body = card.body
        size = 44 if sign else TILE_ART
        icon = self.disc(body, ref, size, glyph=glyph, sign=sign, color=color if enabled else self.colors.muted,
                         side="left", padx=(0, px(12)))
        if info is not None:
            self.info_dot(body, *info).pack(side="right", anchor="n", padx=(px(4), 0))
        words = tk.Frame(body, bg=fill)
        words.pack(side="left", fill="x", expand=True)
        width = (INNER - 2 * CARD_PAD if wide else HALF) - size - 12 - (28 if info is not None else 0)
        self.label(words, title, points=14, weight="bold", fill="x", wrap=width,
                   color=None if enabled else self.colors.muted)
        if detail:
            self.label(words, detail, color=self.colors.muted, points=12, fill="x", wrap=width, pady=(px(2), 0))
        if enabled:
            for widget in (card, body, icon, words, *words.winfo_children()):
                widget.bind("<Button-1>", lambda _event: action(), add="+")
                widget.configure(cursor="hand2")
        return card

    def grid(self, parent, makers):
        """Tiles two by two, all as high as the highest; the last of an odd number takes the whole row."""
        px = self.px
        frame = tk.Frame(parent, bg=parent.cget("bg"))
        frame.pack(fill="x")
        frame.columnconfigure((0, 1), weight=1, uniform="tiles")
        for index, make in enumerate(makers):
            alone = index % 2 == 0 and index == len(makers) - 1
            card = make(frame, alone)
            card.grid(row=index // 2, column=index % 2, columnspan=2 if alone else 1, sticky="nsew",
                      padx=0 if alone else (0, px(6)) if index % 2 == 0 else (px(6), 0),
                      pady=(px(12) if index > 1 else 0, 0))
        return frame

    def section(self, parent, words):
        """A heading; returns its row."""
        row = tk.Frame(parent, bg=parent.cget("bg"))
        row.pack(fill="x", pady=(self.px(20), self.px(10)))
        self.label(row, words, points=16, weight="bold", side="left")
        return row

    def _draw_main(self, parent):
        if self.frozen():
            return
        if self.item.base == DIVINE:  # its look is locked in every filter the Runbook writes
            self.tile(parent, item_art(DIVINE), self.t("stays"), "", None, enabled=False, wide=True).pack(
                fill="x", pady=(self.px(14), 0))
            return
        if self.choices:
            self.section(parent, self.t("what"))
            makers = []
            for choice in self.choices:
                title, detail = self.tile_words(choice)
                ref, glyph = self._choice_art(choice)
                makers.append(lambda frame, wide, choice=choice, title=title, detail=detail, ref=ref, glyph=glyph:
                              self.tile(frame, ref, title, detail, lambda: self.pick(choice.key), glyph=glyph,
                                        chosen=self.made == choice.key, wide=wide))
            if self.stacks and self._scope() is not None:
                title, detail, info = self.stack_words()
                makers.append(lambda frame, wide: self.tile(
                    frame, item_art(TOP_LIKE), title, detail, lambda: self.show_view("amount"),
                    chosen=self._like_rule() is not None, info=info, wide=wide))
            self.grid(parent, makers)
        if self._scope() is None or len(self.steps) < 2:
            return
        self.pill(self.section(parent, self.t("how")), self.t("all_steps"), lambda: self.show_view("ladder"), size=12,
                  padx=12, pady=3).pack(side="right")
        self.grid(parent, [lambda frame, _wide, delta=delta: self.step_tile(frame, delta) for delta in (1, -1)])

    def _choice_art(self, choice):
        if choice.key in ("base", "except", "show_base"):
            return item_art(self.item.base, self.item.item_class), "inventory"
        if choice.key in ("class", "show_class"):
            others = [base for base in top_bases(self.filterblade, self.item.item_class) if base != self.item.base] \
                if self.filterblade is not None else []
            return item_art(others[0] if others else self.item.base, self.item.item_class), "inventory"
        if choice.key == "remove":
            return None, "back"
        return None, "eye_off"

    def _neighbour(self, delta):
        """The step "more" (+1) or "less prominent" (-1) leads to, None at the end of the ladder."""
        target = self.step + delta
        if 0 <= target < len(self.steps):
            return target
        return None

    def step_tile(self, parent, delta):
        """"More" (+1) or "less prominent" (-1) with the label as the game draws it on the step it leads to: colours,
        frame, size, beam and minimap icon (Fabi, 20.12.2026: "da sollte aber direkt das entsprechende Icon daneben
        sein, wie es dann aussehen würde"). The bottom of the ladder shows the label struck out."""
        px, colors = self.px, self.colors
        target = self._neighbour(delta)
        up, enabled = delta > 0, target is not None
        fill = colors.card
        card = self.card(parent, fill=fill, padx=CARD_PAD, pady=14)
        body = card.body
        head = tk.Frame(body, bg=fill)
        head.pack(fill="x")
        self.disc(head, None, 44, sign="▲" if up else "▼", color=(SAND if up else None) if enabled else colors.muted,
                  side="left", padx=(0, px(12)))
        words = tk.Frame(head, bg=fill)
        words.pack(side="left", fill="x", expand=True)
        self.label(words, self.t("more_prominent" if up else "less_prominent"), points=14, weight="bold",
                   color=None if enabled else colors.muted, fill="x")
        if not enabled:
            self.label(words, self.t("at_top" if up else "at_bottom"), color=colors.muted, points=12, fill="x")
            return card
        step = self.steps[target]
        said = (self.t("becomes_hidden") if step.block is None else self.t("visible_again")
                if not step.label and not self.base_step else self.t("like_step", step=self.step_words(target)))
        self.label(words, said, color=colors.muted, points=12, fill="x", wrap=HALF - 58)
        look = look_of([step.block]) if step.block is not None else None
        self.previews[delta] = look
        scene = tk.Frame(body, bg=GAME_SCENE)
        scene.pack(fill="both", expand=True, pady=(px(12), 0))
        self.game_label(scene, look or {}, self.base_name(), gone=look is None, marks=True, small=True, scale=STEP_SCALE,
                        room=px(HALF)).pack(expand=True, pady=px(4))
        for widget in _family(card):
            widget.bind("<Button-1>", lambda _event: self.move(delta), add="+")
            widget.configure(cursor="hand2")
        return card

    def stack_words(self):
        """Title, line and i of the tile for "from N like Divine", in words that need no question (Fabi, 20.12.2026:
        "was der genau macht, ab Menge wie Divine Orbs, verstehe ich nicht genau"). The line names the amount once
        one is chosen."""
        top, current = self.top_name(), self._like_rule()
        title = self.t("stack_big")
        detail = (self.t("stack_big_now", n=current.min_stack, top=top) if current is not None
                  else self.t("stack_big_hint", top=top))
        return title, detail, (title, self.t("stack_big_tip", base=self.base_name(), top=top))

    # ---------------------------------------------------------------------------------------- the i and its tooltip

    def info_dot(self, parent, title, body):
        """A small i: over it, or pressed, a tooltip explains in the look of the HUD's tooltips."""
        px, colors = self.px, self.colors
        size = px(24)
        dot = tk.Canvas(parent, width=size, height=size, bg=parent.cget("bg"), highlightthickness=0, bd=0,
                        cursor="question_arrow")
        rest, lit = (mix_color(parent.cget("bg"), colors.text, share) for share in (.12, .24))
        dot.disc = pill_image(dot, size, size, rest), pill_image(dot, size, size, lit)
        disc = dot.create_image(0, 0, anchor="nw", image=dot.disc[0])
        mark = dot.create_text(size / 2, size / 2, text="i", fill=colors.muted, font=self.font(12, "bold"))

        def light(on):
            dot.itemconfigure(disc, image=dot.disc[on])
            dot.itemconfigure(mark, fill=colors.text if on else colors.muted)

        def enter(_event):
            light(True)
            self.hide_tip()
            self.tip_job = self.window.after(TIP_DELAY, lambda: self.show_tip(dot))

        def leave(_event):
            light(False)
            self.hide_tip()

        dot.bind("<Enter>", enter)
        dot.bind("<Leave>", leave)
        dot.bind("<Button-1>", lambda _event: self.show_tip(dot))
        dot.tip = (title, body)
        return dot

    def show_tip(self, dot):
        """The tooltip of an i as the price check draws its own: a tile lighter than the cards, the title in the accent
        colour, the text below, beside the i and inside the screen. It lets clicks through and leaves the keyboard
        with the game."""
        if self.tip_job is not None:
            self.window.after_cancel(self.tip_job)
            self.tip_job = None
        if not dot.winfo_exists():
            return
        px, theme = self.px, self.guide.theme
        tip = self.tip
        if tip is None or not tip.winfo_exists():
            tip = self.tip = tk.Toplevel(self.window)
            tip.withdraw()
            tip.overrideredirect(True)
            tip.attributes("-topmost", True)
            tip.frame = tk.Frame(tip, padx=px(10), pady=px(7))
            tip.frame.pack(fill="both", expand=True)
            tip.title_label = tk.Label(tip.frame, anchor="w", justify="left", bd=0)
            tip.title_label.pack(anchor="w")
            # A price in the tip shows its currency's picture, never its word (poe2_money; Fabi, 22.12.2026).
            tip.body_label = money_text(tip.frame)
            tip.body_label.pack(anchor="w", pady=(px(3), 0))
        title, body = dot.tip
        control = self.colors.field
        tip.configure(bg=control)
        tip.frame.configure(bg=control)
        heading = self.family
        if callable(getattr(self.app, "theme_font", None)):
            try:
                heading = self.app.theme_font(heading=True) or heading
            except (AttributeError, KeyError, TypeError):
                logging.debug("Itemfilter: Überschrift-Schrift fehlt.", exc_info=True)
        tip.title_label.configure(text=title, bg=control, fg=theme.accent, font=(heading, self.looks.pt(12), "bold"),
                                  wraplength=px(TIP_WIDTH))
        tip.body_label.configure(text=body, bg=control, fg=theme.text, font=self.font(12), wraplength=px(TIP_WIDTH))
        tip.update_idletasks()
        width, height = tip.winfo_reqwidth(), tip.winfo_reqheight()
        x, y = dot.winfo_rootx(), dot.winfo_rooty() + dot.winfo_height() + px(6)
        left, top, right, bottom = self._area((x, y))
        if x + width > right:
            x = max(left, dot.winfo_rootx() + dot.winfo_width() - width)
        if y + height > bottom:
            y = max(top, dot.winfo_rooty() - px(6) - height)
        tip.geometry(f"+{x}+{y}")
        tip.deiconify()
        tip.lift()
        native = getattr(self.app, "native", None)
        if native is not None and hasattr(native, "set_click_mode"):
            try:
                tip.update_idletasks()
                native.set_click_mode(tip, True, no_activate=True)
            except (OSError, tk.TclError):
                logging.debug("Itemfilter: Tooltip ohne Klickdurchlässigkeit.", exc_info=True)

    def hide_tip(self):
        if self.tip_job is not None:
            try:
                self.window.after_cancel(self.tip_job)
            except tk.TclError:
                pass
            self.tip_job = None
        if self.tip is not None and self.tip.winfo_exists():
            self.tip.withdraw()

    # ---------------------------------------------------------------------------------------- moving

    def drag_by(self, *widgets, cursor="fleur"):
        """Pressing one of these widgets and moving the mouse moves the pop-up; it stays on the monitor."""
        for widget in widgets:
            widget.bind("<ButtonPress-1>", self._drag_start, add="+")
            widget.bind("<B1-Motion>", self._drag_move, add="+")
            widget.bind("<ButtonRelease-1>", self._drag_end, add="+")
            if cursor:
                widget.configure(cursor=cursor)

    def _drag_start(self, event):
        self.hide_tip()
        self.drag = (event.x_root, event.y_root, *self.origin())

    def _drag_move(self, event):
        if self.drag is None:
            return
        start_x, start_y, x, y = self.drag
        left, top, right, bottom = self._area((event.x_root, event.y_root))
        width, height = self.window.winfo_width(), self.window.winfo_height()
        x = max(left, min(x + event.x_root - start_x, right - width))
        y = max(top, min(y + event.y_root - start_y, bottom - height))
        self.window.geometry(f"+{x}+{y}")

    def _drag_end(self, _event):
        self.drag = None

    def origin(self):
        """(x, y) of the pop-up's top left corner, as last placed."""
        found = re.search(r"\+(-?\d+)\+(-?\d+)$", self.window.geometry())
        if found:
            return int(found.group(1)), int(found.group(2))
        return self.window.winfo_rootx(), self.window.winfo_rooty()

    def _area(self, point):
        """(left, top, right, bottom) of the work area of the monitor at a point."""
        native = getattr(self.app, "native", None)
        if native is not None and hasattr(native, "work_area"):
            try:
                area = native.work_area(point=point)
            except (OSError, tk.TclError):
                area = None
            if area:
                return area
        return 0, 0, self.window.winfo_screenwidth(), self.window.winfo_screenheight()

    def top_name(self):
        info = base_info(TOP_LIKE)
        return info[0] if info and self.language == "de" else TOP_LIKE

    def _draw_ladder(self, parent):
        px = self.px
        self.section(parent, self.t("ladder_title"))
        grid = tk.Frame(parent, bg=self.colors.shell)
        grid.pack(fill="x")
        columns = 3
        grid.columnconfigure(tuple(range(columns)), weight=1, uniform="steps")
        room = px((INNER - 2 * 10) // columns - 2 * 10)
        for index, step in enumerate(self.steps):
            chosen = index == self.step
            fill = self.colors.tones["selected"][0] if chosen else self.colors.card
            card = self.card(grid, fill=fill, padx=10, pady=10)
            column = index % columns
            card.grid(row=index // columns, column=column, sticky="nsew", pady=(px(10) if index >= columns else 0, 0),
                      padx=(px(5) if column else 0, px(5) if column < columns - 1 else 0))
            body = card.body
            look = look_of([step.block]) if step.block is not None else {}
            scene = tk.Frame(body, bg=GAME_SCENE)
            self.game_label(scene, look, self.base_name(), small=True, gone=step.block is None, scale=LADDER_SCALE,
                            room=room).pack(expand=True)
            named = step.label or step.block is None
            caption = self.t("step_top") if step.key.startswith("like:") else step.label or self.t(
                "step_hide" if step.block is None else "filterblade")
            if step.stack:
                caption += " · " + self.t("from_stack", n=step.stack)
            line = tk.Frame(body, bg=fill)
            line.pack(side="bottom", pady=(px(6), 0))
            scene.pack(fill="both", expand=True)  # as high in every step of a row
            self.label(line, caption, points=12, weight="bold", side="left")
            mark = self.t("now") if chosen else self.t("filterblade") if index == self.base_step and named else ""
            if mark:
                self.label(line, mark, color=SAND if chosen else self.colors.muted, points=11, side="left",
                           padx=(px(8), 0))
            for widget in _family(card):
                widget.bind("<Button-1>", lambda _event, index=index: self.set_step(index), add="+")
                widget.configure(cursor="hand2")
        if self.stacked:
            self.label(parent, self.t("ladder_stacked"), color=self.colors.muted, points=12, fill="x",
                       pady=(px(12), 0), wrap=INNER)

    def _like_rule(self):
        scope = self._scope()
        if scope is None:
            return None
        return next((rule for rule in self.owner.layer.rules if rule.like and rule.min_stack
                     and rule.bases == scope.bases
                     and rule.classes == scope.classes), None)

    def _draw_amount(self, parent):
        px = self.px
        top = self.top_name()
        self.section(parent, self.t("amount_title", top=top))
        current = self._like_rule()
        chosen = {current.min_stack} if current is not None else set()
        self.flow(parent, [(n, str(n)) for n in self.stacks], chosen, self.pick_amount, width=INNER, size=15,
                  padding=(16, 5)).pack(fill="x")
        card = self.card(parent, padx=CARD_PAD, pady=16)
        card.pack(fill="x", pady=(px(14), 0))
        row = card.body
        self.disc(row, item_art(TOP_LIKE), TILE_ART, side="left", padx=(0, px(16)))
        words = tk.Frame(row, bg=self.colors.card)
        words.pack(side="left", fill="x", expand=True)
        self.label(words, self.t("stack_like_hint", top=top), color=self.colors.muted, points=12, fill="x",
                   wrap=INNER - 2 * CARD_PAD - TILE_ART - 16)
        best = next((step for step in self.steps if step.key.startswith("like:")), None)
        block = best.block if best is not None else like_block(self.filterblade, TOP_LIKE)
        if block is not None:
            amount = current.min_stack if current is not None else self.stacks[0]
            self.game_label(words, look_of([block]), f"{amount}x {self.base_name()}", scale=HEAD_SCALE,
                            room=px(INNER - 2 * CARD_PAD - TILE_ART - 16)).pack(anchor="w", pady=(px(8), 0))

    def _draw_error(self, parent):
        """Why nothing was changed, on a line of its own: it covers nothing and stays until the next click."""
        if self.error:
            card = self.card(parent, fill=mix_color(self.colors.card, "#ffffff", .04), padx=CARD_PAD, pady=14)
            card.pack(fill="x", pady=(self.px(16), 0))
            self.label(card.body, self.error, color=HIDDEN_COLOR, points=13, weight="bold", fill="x",
                       wrap=INNER - 2 * CARD_PAD)

    def _draw_toast(self, parent):
        px = self.px
        if not self.message:
            return
        card = self.card(parent, fill=mix_color(self.colors.card, "#ffffff", .04), padx=CARD_PAD, pady=14)
        card.pack(fill="x", pady=(px(16), 0))
        top = tk.Frame(card.body, bg=card.body.cget("bg"))
        top.pack(fill="x")
        undo = self.pill(top, "↺ " + self.t("undo"), self.undo, size=12, padx=11, pady=3)
        undo.pack(side="right")
        self.label(top, "✓  " + self.message, points=14, weight="bold", side="left").configure(
            wraplength=px(INNER - 2 * CARD_PAD - 16) - undo.winfo_reqwidth())
        notes = []
        if self.blocked_by is not None:
            where = explain(self.blocked_by, self.language)[1] or f"[{self.blocked_by.section}]"
            key = {"hide": "still_shown", "show": "still_hidden", "style": "still_styled"}[self.blocked_kind]
            if self.blocked_maybe and key != "still_styled":
                key = "maybe_" + key
            notes.append(self.t(key, where=where))
        place = insert_place(self.document)
        if place:
            notes.append(self.t("no_anchor_top" if place == "top" else "no_anchor", section=place))
        for note in notes:
            self.label(card.body, note, color=SAND, points=12, fill="x", pady=(px(6), 0), wrap=INNER - 2 * CARD_PAD)
        self.label(card.body, self.after_change(), color=self.colors.muted if self.owner.in_game()[1] else SAND,
                   points=12, fill="x", pady=(px(6), 0), wrap=INNER - 2 * CARD_PAD)

    def _draw_buttons(self, parent):
        px, colors = self.px, self.colors
        buttons = tk.Frame(parent, bg=colors.shell)
        buttons.pack(fill="x", pady=(px(18), 0))
        self.pill(buttons, self.t("done"), self.close, tone="primary", size=14, padx=20, pady=6).pack(side="right")
        if self.view != "main":
            self.pill(buttons, self.t("back"), lambda: self.show_view("main"), size=13, padx=13, pady=5).pack(side="left")
            return
        if self.document is not None and not self.frozen():
            self.pill(buttons, self.t("more") + (" ▴" if self.options else " ▾"), self.toggle_options, size=13, padx=13,
                      pady=5).pack(side="left", padx=(0, px(10)))
        self.pill(buttons, self.t("window"), self.open_window, size=13, padx=13, pady=5).pack(side="left")

    def _draw_options(self, parent):
        """For the next hide tile: rarity, endgame and the top bases a class keeps; in one row where they fit."""
        px, colors = self.px, self.colors
        options = tk.Frame(parent, bg=colors.shell)
        options.pack(fill="x", pady=(px(16), 0))
        rarities = None
        if self.item.rarity in GEAR_RARITIES:
            rarities = tk.Frame(options, bg=colors.shell)
            self.label(rarities, self.t("rarity"), color=colors.muted, points=12, side="left", padx=(0, px(10)))
            self.chip_row(rarities, [(rarity, display_label(RARITY_NAMES[rarity], self.language))
                                     for rarity in GEAR_RARITIES], self.rarities, self.pick_rarity, size=12).pack(side="left")
        toggles = [("endgame", self.t("endgame"))]
        chosen = {"endgame"} if self.endgame else set()
        class_choice = next((choice for choice in self.choices if choice.key == "class"), None)
        kept = self._kept(class_choice.rule) if class_choice is not None else []
        if kept:
            toggles.append(("keep_top", self.t("keep_top", count=len(kept))))
            if self.keep_top:
                chosen.add("keep_top")
        row = self.chip_row(options, toggles, chosen, self.toggle, size=12)
        if rarities is None:
            row.pack(fill="x")
            return
        options.update_idletasks()
        if rarities.winfo_reqwidth() + row.winfo_reqwidth() + px(10) <= px(INNER):
            rarities.pack(side="left")
            row.pack(side="right")
        else:
            rarities.pack(fill="x")
            row.pack(fill="x", pady=(px(6), 0))

    def _draw_missing(self, parent):
        card = self.card(parent, padx=CARD_PAD, pady=16)
        card.pack(fill="x")
        why = self.owner.why or "no_filter"
        self.label(card.body, self.t(why), points=16, weight="bold", fill="x", wrap=INNER - 2 * CARD_PAD)
        self.label(card.body, self.t(why + "_hint"), color=self.colors.muted, points=13, fill="x",
                   pady=(self.px(6), 0), wrap=INNER - 2 * CARD_PAD)

    def fitted(self, bottom):
        """Its height; where the screen has no room for it at this size, everything gets smaller step by step, and at
        the smallest the middle scrolls."""
        room = bottom - self.px(24)
        self.window.update_idletasks()
        while self.body.winfo_reqheight() > room and self.shrink > SMALLEST:
            self.shrink = max(SMALLEST, self.shrink * max(.9, room / self.body.winfo_reqheight()))
            self.size_looks()
            self.draw()
            self.window.update_idletasks()
        if self.body.winfo_reqheight() <= room:
            return self.body.winfo_reqheight()
        self.draw(scrolled=True)
        return room

    def place(self):
        window = self.window
        x, y = window.winfo_pointerxy()
        native = getattr(self.app, "native", None)
        left, top, right, bottom = self._area((x, y))
        height = self.fitted(bottom - top)
        px = self.px
        width = px(POPUP_WIDTH)
        place_x = x + px(24) if x + px(24) + width <= right else x - px(24) - width
        place_y = min(max(top, y - px(60)), bottom - height - px(8))
        window.geometry(f"{width}x{height}+{max(left, place_x)}+{max(top, place_y)}")
        if not window.winfo_viewable():
            window.deiconify()
            window.lift()
            window.attributes("-topmost", True)
            if native is not None and hasattr(native, "set_click_mode"):
                try:
                    window.update_idletasks()
                    native.set_click_mode(window, False, no_activate=True)
                except (OSError, tk.TclError):
                    logging.debug("Itemfilter-Fenster nimmt dem Spiel den Fokus.", exc_info=True)
            track = getattr(self.app, "track_price_window", None)
            if callable(track):
                track(window)

    def redraw(self, error=""):
        """The new content where the pop-up stands, also where the player moved it; grown, it stays on the monitor."""
        self.error = error
        seen = self.scroll.canvas.canvasy(0) if self.scroll is not None else 0
        self.draw()
        window = self.window
        x, y = self.origin()
        left, top, right, bottom = self._area((x, y))
        height = self.fitted(bottom - top)
        px = self.px
        y = max(top, min(y, bottom - height - px(8)))
        window.geometry(f"{px(POPUP_WIDTH)}x{height}+{x}+{y}")
        if self.scroll is not None and seen:  # what the player pressed stays under his mouse
            window.update_idletasks()
            self.scroll.canvas.yview_moveto(seen / max(1, self.scroll.body.winfo_height()))

    # ---------------------------------------------------------------------------------------- actions

    def show_view(self, view):
        self.view, self.scroll = view, None  # from the top
        self.redraw()

    def toggle_options(self):
        self.options = not self.options
        self.redraw()

    def pick_tier(self, tier):
        self.tier = None if tier == self.tier else tier
        self._evaluate()
        self.redraw()

    def pick_rarity(self, rarity):
        self.rarities ^= {rarity}
        if not self.rarities:
            self.rarities = {rarity}
        self.redraw()

    def toggle(self, key):
        if key == "endgame":
            self.endgame = not self.endgame
        elif key == "keep_top":
            self.keep_top = not self.keep_top
        self.redraw()

    def pick(self, key):
        """A tile: hide (or show again, or take back) at once. The tile pressed before gives way; pressing the
        chosen one again takes it back."""
        if key == self.made and self.history:
            self.undo()
            return
        rule = self.rule(key)
        if rule is None or (key != "remove" and not rule_valid(rule)):
            return
        rules = list(self.owner.layer.rules)
        if self.made is not None and self.history:
            rules = list(self.history[-1][0])  # the tile pressed before gives way to this one
        if key == "remove":
            rules = [old for old in rules if old is not rule]
            message = self.t("removed", rule=describe_rule(rule, self.language))
            kind = "show" if rule.kind == "hide" else "hide"
        else:
            rules = [old for old in rules if old.scope() != rule.scope()]
            rules.append(rule)
            message = self.t("msg_hide" if rule.kind == "hide" else "msg_show",
                             rule=self.item_words(next(c for c in self.choices if c.key == key)))
            kind = rule.kind
        replacing = bool(self.made is not None and self.history)
        if not replacing:
            self.offered = list(self.choices)
        self._apply(rules, message, made=None if key == "remove" else key, replace_last=replacing,
                    check=lambda: self._decided_earlier(rule if key != "remove" else None, kind))

    def move(self, delta):
        target = self._neighbour(delta)
        if target is not None:
            self.set_step(target)

    def set_step(self, index):
        """A step of the ladder for this base: FilterBlade's own takes the player's rule away, the bottom hides,
        any other gives the look of that step. Kinds stepped by stack size move as a whole."""
        scope = self._scope()
        if scope is None or not 0 <= index < len(self.steps):
            return
        step = self.steps[index]
        base = self.base_name()
        # A rule about the same items gives way ("from 20 like Divine" is about other items: its stacks).
        rules = [old for old in self.owner.layer.rules if old.scope() != scope.scope()]
        if index == self.base_step:
            message = self.t("msg_back" if index else "msg_hide", base=base, rule=base)
        elif step.block is None:  # the bottom: the base goes, every stack of it
            rules.append(replace(scope, kind="hide"))
            message = self.t("msg_hide", rule=base)
        elif self.stacked and self.base_step:
            shift = index - self.base_step
            base_block = self.base_verdict.block
            rule = replace(scope, shift=shift, look=f"{base_block.type_path}|{base_block.tier}",
                           style=step.style)
            rules.append(rule)
            message = self.t("msg_shift_up" if shift > 0 else "msg_shift_down", base=base, n=abs(shift))
        else:
            like = step.key[5:] if step.key.startswith("like:") else ""
            rules.append(replace(scope, style=step.style, look=step.look, like=like))
            message = self.t("msg_style", base=base, step=self.step_words(index)) if step.label or self.base_step \
                else self.t("msg_show", rule=base)
        def check():
            own = next((rule for rule in self.owner.layer.rules if rule.scope() == scope.scope()), None)
            return self._decided_earlier(own, "hide" if own is not None and own.kind == "hide" else "style")

        self._apply(rules, message, check=check)

    def pick_amount(self, amount):
        """From a stack of this size the base looks and sounds like the top currency (Divine Orb); the chosen size
        again takes it back."""
        scope = self._scope()
        if scope is None:
            return
        current = self._like_rule()
        rules = [old for old in self.owner.layer.rules if old is not current]
        base, top = self.base_name(), self.top_name()
        if current is not None and current.min_stack == amount:
            message = self.t("removed", rule=self.t("msg_stack", base=base, n=amount, top=top))
        else:
            block = like_block(self.filterblade, TOP_LIKE)
            rules.append(replace(scope, min_tier=None, max_tier=None, min_stack=amount, like=TOP_LIKE,
                                 style=block.style if block is not None else ""))
            message = self.t("msg_stack", base=base, n=amount, top=top)
        self._apply(rules, message)

    def _apply(self, rules, message, *, made=None, replace_last=False, check=None):
        """Write the layer with these rules; the change can be undone. A tile pressed after another replaces that
        change (replace_last): undo then goes back to before both."""
        return self._write(lambda: self.owner.set_rules(rules), message, made=made, replace_last=replace_last,
                           check=check)

    def _write(self, action, message, *, made=None, replace_last=False, check=None):
        if not self.still_here():
            return False
        layer = self.owner.layer
        before = list(layer.rules), self.message, self.made, layer.settled
        started = time.perf_counter()
        try:
            action()
        except Exception as error:  # noqa: BLE001 - the player sees why, the log keeps the rest
            self._failed(error)
            return False
        logging.info("Itemfilter: Filter geschrieben in %.0f ms.", (time.perf_counter() - started) * 1000)
        if not replace_last:
            self.history.append(before)
        self.message, self.made = message, made
        self.blocked_by, self.blocked_maybe = None, False
        self._read()
        self._evaluate()
        if check is not None:
            self.blocked_by = check()
        self.redraw()
        self._refresh_window()
        return True

    def _failed(self, error):
        """Nothing was written, and why."""
        logging.warning("Itemfilter: Schreiben fehlgeschlagen.", exc_info=error)
        if not self.keep_up(trouble_words(error, self.language)):
            self.redraw(trouble_words(error, self.language))

    def keep_up(self, error=""):
        """Is another filter at hand, the pop-up starts anew on that one: rules and steps back belong to the one before.
        Returns whether there was another."""
        if self.turn == self.owner.turn:
            return False
        self.turn = self.owner.turn
        self.sources = self.owner.sources()
        self.source = self.owner.source(self.sources)
        self.history.clear()
        self.message, self.made, self.offered, self.view = "", None, [], "main"
        self.blocked_by, self.blocked_maybe = None, False
        self._read()
        self._evaluate()
        self.redraw(error)
        self._refresh_window()
        return True

    def still_here(self):
        """Before a click changes anything: what the pop-up shows belongs to the filter at hand."""
        return not self.keep_up(trouble_words(self.owner.moved(), self.language))

    def take_over(self):
        """The rules of the filter used before, over this one as well."""
        count = len(self.owner.offers())
        if count:
            self._write(self.owner.take_over, self.t("taken_rule" if count == 1 else "taken_rules", count=count))

    def decline(self):
        if not self.still_here():
            return
        try:
            self.owner.decline()
        except Exception as error:  # noqa: BLE001
            self._failed(error)
            return
        self.redraw()
        self._refresh_window()

    def undo(self):
        if not self.history or not self.still_here():
            return
        rules, message, made, settled = self.history.pop()
        layer = self.owner.layer
        now, layer.settled = layer.settled, settled
        try:
            self.owner.set_rules(rules)
        except Exception as error:  # noqa: BLE001
            if self.turn == self.owner.turn:
                layer.settled = now
                self.history.append((rules, message, made, settled))
            self._failed(error)
            return
        self.message, self.made = message, made
        self.blocked_by, self.blocked_maybe = None, False
        self._read()
        self._evaluate()
        self.redraw()
        self._refresh_window()

    def _refresh_window(self):
        window = self.owner.window
        if window is not None and window.window.winfo_exists():
            window.refresh()

    def _decided_earlier(self, rule, kind):
        """The block of an earlier FilterBlade section (exotic bases, exceptional items ...) that still decides the
        item against the new rule: the game reads it before the Runbook's section, so the rule cannot reach it."""
        self.blocked_kind = kind
        self.blocked_maybe = False
        if rule is None or self.document is None:
            return None
        verdict = evaluate(self.document, self._judged_item(), self.area_level)
        block = verdict.block
        if block is not None and block.runbook:
            return None
        if kind == "style":
            wanted = verdict.shown is not False and block is not None
        else:
            wanted = (verdict.shown is not False) == (kind == "hide")
        if block is not None and not block.continues and block.section and block.section < SECTION_NUMBER \
                and wanted:
            return block
        # A block the copy cannot settle (mods of an identified item, without the advanced copy) may come first.
        for maybe in verdict.maybe:
            if maybe.runbook or not maybe.section or maybe.section >= SECTION_NUMBER or maybe.continues:
                continue
            if kind == "style" or (maybe.kind != "Hide") == (kind == "hide"):
                self.blocked_maybe = True
                return maybe
        return None

    def open_window(self):
        # The window wants the keyboard: closing the pop-up must not hand it back to the game.
        if hasattr(self.app, "price_from_game"):
            self.app.price_from_game = False
        self.close()
        self.owner.open_window("changes")

    def close(self):
        if self.window.winfo_exists():
            self.hide_tip()
            self.window.destroy()


def _family(widget):
    """The widget and everything in it."""
    found = [widget]
    for child in widget.winfo_children():
        found += _family(child)
    return found


def _over(color, scene=GAME_SCENE):
    """A filter colour with its alpha laid over the dark ground of the game, as "#rrggbb"."""
    if color is None:
        return scene
    ground = tuple(int(scene[index:index + 2], 16) for index in (1, 3, 5))
    alpha = (color[3] if len(color) > 3 else 255) / 255
    return "#%02x%02x%02x" % tuple(round(value * alpha + base * (1 - alpha)) for value, base in zip(color[:3], ground))


# -------------------------------------------------------------------------------------------- the window


class FilterPages(_Looks):
    """Two pages of "FilterBlade anpassen" in the item filter window (poe2_filter_window, the `host`): what the filter
    shows, kind by kind with its steps, and the player's changes with before → after, on/off and undo (Fabi,
    19.12.2026); the hits of the search take their place while it holds something."""

    def __init__(self, host, parent):
        self.host, self.owner, self.app = host, host.owner, host.app
        self.language, self.window = host.language, host.window
        self.colors, self.looks, self.px, self.family = host.palette, host.looks, host.px, host.family
        self.notice, self.search_field = host.notice, host.search_field
        self.tab = "changes" if self.owner.layer.rules else "filter"
        self.kind = None  # the kind opened on the first page
        self.pro_open = False  # "Filteraufbau (für Profis)"
        self.blade_open = False  # "FilterBlade & Auto-Adjust"
        self.builder_open = False  # "Regel ohne Item bauen"
        self.draft = self._new_draft()
        self.open_sections = set()
        self.test_text = ""
        self.structure = None
        self.frame = tk.Frame(parent, bg=self.colors.shell)
        self.build()
        self.refresh()

    def pill(self, parent, value, command, *, tone="plain", **options):
        """Without a line around it, as everywhere in this window."""
        return super().pill(parent, value, command, tone="quiet" if tone == "plain" else tone, **options)

    def game_label(self, parent, look, text, *, small=False, scale=None, **options):
        return super().game_label(parent, look, text, small=small, scale=scale or (.3 if small else None), **options)

    # The search belongs to the host: one field for both modes.

    @property
    def query(self):
        return self.host.query

    def run_search(self):
        self.host.run_search()

    def end_search(self):
        self.host.end_search()

    def close(self):
        self.host.close()

    # ---------------------------------------------------------------------------------------- layout

    def build(self):
        colors, px = self.colors, self.px
        self.tabs = tk.Frame(self.frame, bg=colors.shell)
        self.tabs.pack(fill="x")
        self.scroll = SlimScroll(self.frame, colors.shell, px, thumb=mix_color(colors.line, colors.text, .2))
        self.scroll.frame.pack(fill="both", expand=True)
        for name in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.window.bind(name, self.wheel, add="+")

    def refresh(self):
        """Draw everything again from the layer and the source."""
        self.read()
        self.fill_tabs()
        self.fill_page()

    def read(self):
        self.sources = self.owner.sources()
        self.source = self.owner.source(self.sources)
        try:
            self.document = self.owner.document(self.source)
            # What the game shows: the filter with the player's rules and colours; without the rules, FilterBlade's.
            self.judged = self.owner.effective(self.source)
        except OSError:
            self.document = self.judged = None
        self.filterblade = without_rules(self.judged)

    def clear(self, frame):
        for child in frame.winfo_children():
            child.destroy()

    def wheel(self, event):
        """The mouse wheel scrolls the page under the pointer. One binding on the window serves every widget:
        binding each new widget on its own cost thousands of Tk calls per rebuild."""
        name = str(event.widget)
        path = str(self.scroll.frame)
        if name == path or name.startswith(path + "."):
            return self.scroll._scroll(event)
        return None

    def swap(self, holder, frame, _index=0):
        """Show a frame built aside in place of the holder's old content, in one step: making widgets in a shown
        window costs several times as much, and no half-built state shows."""
        for child in holder.winfo_children():
            if child is not frame:
                child.destroy()
        frame.pack(fill="x")

    def fill_tabs(self):
        """What stands above the page: FilterBlade's hint behind its chip, and the warning while the game reads another
        filter. The rules act only in the Runbook's file, so it says so on top (Fabi, 22.12.2026: hidden items still
        dropped, his online filter was chosen)."""
        self.clear(self.tabs)
        warning = self.game_warning() or ("" if self.source is not None else self.t("no_filter_hint")
                                          if self.owner.why == "no_filter" else self.owner.missing(short=True))
        row = tk.Frame(self.tabs, bg=self.colors.shell)
        if warning or self.from_filterblade():
            row.pack(fill="x", pady=(0, self.px(10)))
        if self.from_filterblade():
            self.pill(row, "ⓘ " + self.t("fb_chip"), self.toggle_blade, tone="selected" if self.blade_open
                      else "plain", size=11, padx=10, pady=4).pack(side="right", padx=(self.px(10), 0))
        if warning:
            card = self.card(row, padx=12, pady=8)
            card.pack(side="left", fill="x", expand=True)
            words = self.label(card.body, "⚠  " + warning, points=11, weight="bold", fill="x")
            card.body.bind("<Configure>", lambda event: words.configure(wraplength=max(1, event.width)), add="+")
        if self.blade_open:
            card = self.card(self.tabs, padx=14, pady=10)
            card.pack(fill="x", pady=(0, self.px(10)))
            self.label(card.body, self.t("fb_title"), points=13, weight="bold", fill="x")
            name = self.owner.in_game()[0] or f"{self.source.name if self.source else '…'} (Runbook)"
            points = display_label(TEXT["fb_points"], self.language)
            target = self.owner.target()
            if target is not None and target.in_place:
                points = (*display_label(TEXT["fb_points_local"], self.language), *points[2:])
            for point in points:
                self.label(card.body, "·  " + point.format(name=name), color=self.colors.muted, points=11,
                           fill="x", pady=(self.px(3), 0), wrap=1000)

    def from_filterblade(self):
        """An online filter (FilterBlade's sync) or NeverSink's export: the hint on updates and Auto-Adjust."""
        if self.source is None:
            return False
        lines = self.document.lines[:12] if self.document is not None else ()
        return self.source.online or any("NeverSink" in line for line in lines)

    def toggle_blade(self):
        self.blade_open = not self.blade_open
        self.fill_tabs()

    def game_warning(self):
        target = self.owner.target()
        if target is not None and target.orphan:
            return self.t("orphan")
        return self.other_filter() if self.owner.elsewhere() else ""

    def show_tab(self, key):
        """One of the pages, also from inside them; the host marks it above."""
        self.tab = key
        self.host.show_page(key)

    def show(self):
        """Draw the page or the hits anew, from the top."""
        self.read()
        self.fill_tabs()
        self.fill_page()
        self.scroll.canvas.yview_moveto(0)

    def fill_page(self):
        if self.query:
            self.fill_search()
        elif self.tab == "changes":
            self.fill_rules()
        else:
            self.fill_kinds()

    # ---------------------------------------------------------------------------------------- the search

    def hits(self):
        from poe2_item_filter_search import search

        endgame = self.owner.area_level() >= 65  # as the pop-up: a rule made in the campaign counts there, too
        hits = []
        for hit in search(self.query, self.language, self.judged, self.owner.layer.rules):
            if hit.rule is not None:
                hit.rule.endgame = endgame
            hits.append(hit)
        # A card whose rule stands already says so itself: no second card for the same change.
        made = {rule.id for rule in (self.standing(hit.rule) for hit in hits) if rule is not None}
        return [hit for hit in hits if hit.kind != "change" or hit.target[1] not in made]

    def standing(self, rule):
        """The player's rule that does just this already, switched on; None otherwise."""
        return next((old for old in self.owner.layer.rules if rule is not None and old.enabled
                     and old.kind == rule.kind and old.scope() == rule.scope()
                     and set(old.keep_bases) == set(rule.keep_bases)), None)

    def fill_search(self):
        colors, px = self.colors, self.px
        page = tk.Frame(self.scroll.body, bg=colors.shell)
        hits = self.hits()
        if not hits:
            self.label(page, self.t("search_none"), color=colors.muted, fill="x", wrap=900)
        for hit in hits:
            self._hit_card(page, hit)
        self.swap(self.scroll.body, page)

    def _hit_card(self, parent, hit):
        colors, px = self.colors, self.px
        card = self.card(parent, padx=12, pady=10)
        card.pack(fill="x", pady=(0, px(8)))
        body = card.body
        rule = hit.rule
        example = rule_example(rule) if rule is not None else None
        art = item_art(example.base, example.item_class) if example is not None else ""
        glyph = {"kind": "inventory", "change": "inventory", "section": "learn", "option": "settings"}.get(
            hit.kind, "inventory")
        self.disc(body, art, 42, glyph=glyph, side="left", padx=(0, px(12)))
        right = tk.Frame(body, bg=body.cget("bg"))
        right.pack(side="right")
        made = self.standing(rule)
        if rule is not None:
            if made is not None:
                done = "search_hidden" if made.kind == "hide" else "search_shown"
                self.pill(right, self.t(done) + "  ↺", lambda: self.take_back(hit), tone="selected", size=11,
                          padx=10, pady=4).pack(side="left")
            elif rule.bases == (DIVINE,):  # its look is locked in every filter the Runbook writes
                self.label(right, self.t("stays"), color=colors.muted, points=11, weight="bold", side="left")
            else:
                key = "search_hide" if rule.kind == "hide" else "search_show"
                self.pill(right, self.t(key), lambda: self.grant(hit), size=11, padx=12,
                          pady=4).pack(side="left")
            if rule.classes and not rule.bases:
                self.pill(right, self.t("search_adjust"), lambda: self.adjust(hit), size=11, padx=10,
                          pady=4).pack(side="left", padx=(px(6), 0))
        if hit.kind not in ("offer", "class"):
            self.pill(right, self.t("search_open"), lambda: self.go(hit), size=11, padx=10, pady=4).pack(
                side="left", padx=(px(6), 0))
        if example is not None and self.judged is not None:
            looks = tk.Frame(body, bg=body.cget("bg"))
            looks.pack(side="right", padx=(px(10), px(10)))
            verdict = evaluate(self.judged, example, 80)
            shown = verdict.shown is not False
            text = short_name(self._name(example.base), 22)
            self.game_label(looks, verdict_look(verdict), text if shown else self.t("step_hide"), small=True,
                            gone=not shown).pack(side="left")
        words = tk.Frame(body, bg=body.cget("bg"))
        words.pack(side="left", fill="x", expand=True)
        self.label(words, self.t(f"hit_{hit.kind}"), color=colors.muted, points=10,
                   fill="x")
        title = self.change_title(rule) if rule is not None and hit.kind == "offer" else hit.title
        self.label(words, title, points=13, weight="bold", fill="x", wrap=520)
        kept = [self._name(base) for base in rule.keep_bases] if rule is not None else []
        detail = self.change_detail(replace(rule, keep_bases=())) if rule is not None and hit.kind != "base" \
            else hit.detail
        if hit.kind == "base" and rule is not None:
            # The English name beside the German one: "Regal" finds "Regal Garb" too (Großes Gewand).
            english = rule.bases[0] if self.language == "de" and rule.bases and rule.bases[0] != hit.title else ""
            detail = " · ".join(part for part in (self._class_word(hit.detail), english, self.change_detail(rule))
                                if part)
        if detail:
            self.label(words, detail, color=colors.muted, points=10, fill="x", wrap=520)
        if kept:
            fill = mix_color(body.cget("bg"), SHOWN_COLOR, .16)
            chip = RoundCard(words, self.looks, fill=fill, edge=fill, ground=body.cget("bg"), padx=10, pady=3,
                             radius=px(13))
            chip.pack(anchor="w", pady=(px(4), 0))
            names = ", ".join(kept[:3]) + (f" +{len(kept) - 3}" if len(kept) > 3 else "")
            self.label(chip.body, self.t("bases_stay", names=names), color=SHOWN_COLOR, points=10, weight="bold",
                       side="left")
        if made is not None and made.bases and example is not None and self.judged is not None:
            # An earlier section decides this base (exotic bases): the rule stands, but the game reads that one first.
            block = verdict.block
            if (block is not None and not block.runbook and block.section < SECTION_NUMBER
                    and shown == (made.kind == "hide")):
                where = explain(block, self.language)[1]
                self.label(words, self.t("still_shown" if shown else "still_hidden", where=where), color=colors.text,
                           points=10, fill="x", wrap=520)

    def _class_word(self, klass):
        return german_class(klass) if self.language == "de" else klass

    def grant(self, hit):
        """Add the hit's rule at once, as a tile of the pop-up does."""
        rule = replace(hit.rule, id="", created="")
        # As the pop-up: one rule for the same items.
        same = [old for old in self.owner.layer.rules if old.scope() == rule.scope()]
        rules = [old for old in self.owner.layer.rules if old not in same]
        # Showing what an own rule hides takes that rule away: back to what FilterBlade does.
        if rule.kind != "show" or not any(old.kind == "hide" and old.enabled for old in same):
            if rule.kind == "show" and self.document is not None:
                rule.style = self._shown_style(rule)
            rules.append(rule)
        self._change(lambda: self.owner.set_rules(rules))
        self.fill_tabs()
        self.fill_page()

    def take_back(self, hit):
        rule = self.standing(hit.rule)
        if rule is not None:
            self._change(lambda: self.owner.set_rules([old for old in self.owner.layer.rules if old is not rule]))
        self.fill_tabs()
        self.fill_page()

    def _shown_style(self, rule):
        """The look a hidden thing comes back in: FilterBlade's own for currency and the like, else its look of rare
        gear of a high tier."""
        if rule.bases and any(class_of_base(base) not in GEAR_CLASSES for base in rule.bases):
            example = rule_example(rule)
            block = evaluate(self.filterblade, example, 80).block if example is not None else None
            return block.style if block is not None and block.kind != "Hide" else ""
        return next((block.style for block in self.document.blocks if block.enabled and block.type_path == "ut->rare"
                     and block.kind == "Show" and block.style), "")

    def adjust(self, hit):
        """The hit's rule in the "Neue Regel" card, to change before adding."""
        self.draft = replace(hit.rule, id="", created="")
        self.builder_open = True
        self.leave_search("changes")
        self.window.after_idle(self._scroll_to, "builder")

    def go(self, hit):
        """Lead to where the hit lives: its kind, the player's change, the filter's section or the option."""
        what, value = (hit.target + (None,))[:2]
        if what == "base":
            example = rule_example(Rule("", bases=(value,), rarities=()))
            block = evaluate(self.filterblade, example, 80).block if example is not None and \
                self.filterblade is not None else None
            what, value = ("kind", style_family(block.style)) if block is not None and block.style else ("kind",
                                                                                                         None)
        if what == "kind":
            self.kind = value or self.kind
            self.leave_search("filter")
        elif what == "change":
            self.leave_search("changes")
        elif what == "section":
            self.pro_open = True
            self.open_sections = {value}
            self.leave_search("filter")
            self.window.after_idle(self._scroll_to, "pro")
        elif what == "option":
            self.open_option(value)

    def open_option(self, key):
        if key in ("colors", "source"):
            self.end_search()
            self.host.open_colors() if key == "colors" else self.host.open_menu()
        elif key == "blade":
            self.blade_open = True
            self.end_search()
        elif key == "builder":
            self.builder_open = True
            self.leave_search("changes")
            self.window.after_idle(self._scroll_to, "builder")
        elif key in ("test", "structure"):
            self.pro_open = True
            self.leave_search("filter")
            self.window.after_idle(self._scroll_to, "pro")
        else:
            self.leave_search("changes")

    def leave_search(self, tab):
        self.show_tab(tab)

    def _scroll_to(self, name):
        widget = getattr(self, name, None)
        if widget is None or not widget.winfo_exists():
            return
        self.window.update_idletasks()
        height = max(1, self.scroll.body.winfo_height())
        self.scroll.canvas.yview_moveto(max(0.0, (widget.winfo_rooty() - self.scroll.body.winfo_rooty()) / height))

    # ---------------------------------------------------------------------------------------- shared drawing

    disc = FilterPopup.disc
    game_label = FilterPopup.game_label

    def collapsible(self, parent, caption, opened, toggle):
        self.pill(parent, ("▾ " if opened else "▸ ") + caption, toggle, size=11).pack(anchor="w",
                                                                                    pady=(self.px(14), self.px(6)))

    # ---------------------------------------------------------------------------------------- page 1: the filter

    def kinds(self):
        """The kinds the filter shows (families of FilterBlade's styles), each with its steps, most prominent
        first, and the style that stands for it: [(family, [(style, block)], style)]; samples names a base of each."""
        if self.filterblade is None:
            return []
        found, blocks = {}, {}
        for block in self.filterblade.blocks:
            if not block.enabled or block.continues or block.kind == "Hide" or not block.style:
                continue
            found.setdefault(style_family(block.style), {}).setdefault(block.style, block)
            blocks.setdefault(block.style, []).append(block)
        self.samples = {style: self._sample(shown) for style, shown in blocks.items()}
        rows = []
        for family, styles in found.items():
            # Most prominent first, as FilterBlade ranks them within a kind (fragments_splinter1 before 5).
            steps = sorted(styles.items(), key=lambda entry: (style_rank(entry[0])[0], -style_rank(entry[0])[1],
                                                              style_strength(entry[1].colors())))
            # The first step that names something leads; a step for "all gear" has nothing to show.
            lead = next((style for style, _block in steps if self.samples[style]), steps[0][0])
            rows.append((family, steps, lead))
        order = {family: index for index, family in enumerate(FAMILIES)}
        rows.sort(key=lambda row: order.get(row[0], len(order)))
        return rows

    @staticmethod
    def _sample(blocks):
        """A base the blocks of one style show, one that players know where they name one; "" without any."""
        names = {name for block in blocks for name in block.names("BaseType")}
        known = next((name for name in KNOWN if name in names), "")
        if known:
            return known
        names = [name for block in blocks for name in block.names("BaseType") if base_info(name)]
        if names:
            return next((name for name in names if item_art(name)), names[0])
        classes = [name for block in blocks for name in block.names("Class")]
        return "Waystone (Tier 15)" if "Waystones" in classes else next(
            (sample_base(name) for name in classes if name in GEAR_CLASSES), "")

    def fill_kinds(self):
        colors, px = self.colors, self.px
        page = tk.Frame(self.scroll.body, bg=colors.shell)
        kinds = self.kinds()
        if self.kind is None and kinds:
            self.kind = kinds[0][0]
        if not kinds:  # the line above the page says that a filter is missing
            self.swap(self.scroll.body, page)
            return
        self.label(page, self.t("kinds_hint", hotkey=self.owner.hotkey_text()), color=colors.muted, points=11,
                   fill="x", pady=(0, px(8)))
        grid = tk.Frame(page, bg=colors.shell)
        grid.pack(fill="x")
        columns = 4
        grid.columnconfigure(tuple(range(columns)), weight=1, uniform="kinds")
        changes = self._changes_by_family()
        for index, (family, steps, lead) in enumerate(kinds):
            example = self.samples[lead]
            chosen = family == self.kind
            fill = colors.tones["selected"][0] if chosen else colors.card
            card = self.card(grid, fill=fill, padx=12, pady=10)
            card.grid(row=index // columns, column=index % columns, sticky="nsew", padx=(0, px(8)), pady=(0, px(8)))
            row = tk.Frame(card.body, bg=fill)
            row.pack(fill="x")
            self.disc(row, item_art(example) if example else "", 38, glyph="inventory", side="left",
                      padx=(0, px(10)))
            words = tk.Frame(row, bg=fill)
            words.pack(side="left", fill="x", expand=True)
            name = display_label(FAMILY_NAMES.get(family, (family,) * 3), self.language)
            self.label(words, name, points=13, weight="bold", fill="x")
            count = changes.get(family, 0)
            steps_words = self.t("steps", count=len(steps)) if len(steps) != 1 else self.t("step_one")
            changes_words = self.t("change_count", count=count) if count != 1 else self.t("change_one")
            self.label(words, changes_words if count else steps_words,
                       color=colors.text if count else colors.muted, points=10, fill="x")
            preview = self.game_label(card.body, look_of([dict(steps)[lead]]),
                                      short_name(self._name(example) or name, 22), small=True)
            preview.pack(anchor="w", pady=(px(6), 0))
            for widget in (card, card.body, row, words, preview, *row.winfo_children(), *words.winfo_children(),
                           *preview.winfo_children()):
                widget.bind("<Button-1>", lambda _event, family=family: self.open_kind(family), add="+")
                widget.configure(cursor="hand2")
        current = next((row for row in kinds if row[0] == self.kind), None)
        if current is not None:
            family, steps, _lead = current
            name = display_label(FAMILY_NAMES.get(family, (family,) * 3), self.language)
            self.label(page, self.t("steps_of", kind=name), points=15, weight="bold", fill="x",
                       pady=(px(10), px(6)))
            row = tk.Frame(page, bg=colors.shell)
            row.pack(fill="x")
            per_row = 5
            row.columnconfigure(tuple(range(per_row)), weight=1, uniform="steps")
            for index, (style, block) in enumerate(steps):
                card = self.card(row, padx=8, pady=8)
                card.grid(row=index // per_row, column=index % per_row, sticky="nsew", padx=(0, px(6)),
                          pady=(0, px(6)))
                text = short_name(self._name(self.samples[style]) or name, 22)
                self.game_label(card.body, look_of([block]), text, small=True).pack()
                caption = step_label(style, block.tier)
                stack = block.condition("StackSize")
                if stack is not None and stack.values and stack.operator == ">=":
                    caption = " · ".join(filter(None, (caption, self.t("from_stack", n=stack.values[0]))))
                if caption:
                    self.label(card.body, caption, points=10, weight="bold", anchor="center", fill="x",
                               pady=(px(3), 0))
        self.collapsible(page, self.t("pro"), self.pro_open, self.toggle_pro)
        self.pro = tk.Frame(page, bg=colors.shell)
        self.pro.pack(fill="x")
        if self.pro_open:
            self.fill_structure()
        self.swap(self.scroll.body, page)

    def _name(self, base):
        info = base_info(base) if base else None
        return info[0] if info and self.language == "de" else base

    def _changes_by_family(self):
        counts = {}
        if self.filterblade is None:
            return counts
        for rule in self.owner.layer.rules:
            example = rule_example(rule)
            if example is None:
                continue
            block = evaluate(self.filterblade, example, 80).block
            if block is not None and block.style:
                family = style_family(block.style)
                counts[family] = counts.get(family, 0) + 1
        return counts

    def open_kind(self, family):
        self.kind = family
        self.fill_kinds()

    def toggle_pro(self):
        self.pro_open = not self.pro_open
        self.fill_kinds()

    # ---------------------------------------------------------------------------------------- page 2: the changes

    def fill_rules(self):
        colors, px = self.colors, self.px
        page = tk.Frame(self.scroll.body, bg=colors.shell)
        rules = rule_order(self.owner.layer.rules)  # as the game reads them: the first that fits decides
        if self.owner.offers():
            self._offer_card(page)
        if not rules:
            self.label(page, self.t("no_rules", hotkey=self.owner.hotkey_text()), color=colors.muted, fill="x",
                       wrap=700)
        today = datetime.now().date().isoformat()
        groups = (("today", [rule for rule in rules if rule.created.startswith(today)]),
                  ("earlier", [rule for rule in rules if not rule.created.startswith(today)]))
        for key, entries in groups:
            if not entries:
                continue
            self.label(page, self.t(key), color=colors.muted, points=10, fill="x", pady=(px(4), px(6)))
            for rule in entries:
                self._change_card(page, rule)
        if len(rules) > 1:
            self.label(page, self.t("rules_order"), color=colors.muted, points=10, fill="x", pady=(px(2), 0))
        self.collapsible(page, self.t("new_rule_open"), self.builder_open, self.toggle_builder)
        self.builder = tk.Frame(page, bg=colors.shell)
        self.builder.pack(fill="x")
        if self.builder_open:
            self.fill_builder()
        self.swap(self.scroll.body, page)

    def _offer_card(self, parent):
        """The rules of the filter used before, as the pop-up offers them."""
        px = self.px
        card = self.card(parent, padx=14, pady=12)
        card.pack(fill="x", pady=(0, px(14)))
        count = len(self.owner.offers())
        for value, command, tone in (("✕", self.decline, "plain"), (self.t("take_button"), self.take_over, "selected")):
            self.pill(card.body, value, command, tone=tone, size=12, padx=11, pady=4).pack(side="right",
                                                                                         padx=(px(8), 0))
        self.label(card.body, self.t("take_rule" if count == 1 else "take_rules", count=count), points=13,
                   weight="bold", side="left")
        self.label(card.body, self.t("take_hint"), color=self.colors.muted, points=12, side="left",
                   padx=(px(12), 0))

    def take_over(self):
        self._change(self.owner.take_over)
        self.fill_tabs()
        self.fill_page()

    def decline(self):
        try:
            self.owner.decline()
        except Exception as error:  # noqa: BLE001
            self.notice.show(trouble_words(error, self.language))
        self.fill_page()

    def _change_card(self, parent, rule):
        colors, px = self.colors, self.px
        card = self.card(parent, padx=12, pady=10)
        card.pack(fill="x", pady=(0, px(8)))
        body = card.body
        example = rule_example(rule)
        art = item_art(example.base, example.item_class) if example is not None else ""
        self.disc(body, art, 42, glyph="inventory", side="left", padx=(0, px(12)))
        right = tk.Frame(body, bg=body.cget("bg"))
        right.pack(side="right")
        Switch(right, self.looks, "", tk.BooleanVar(self.window, value=rule.enabled),
               lambda: self.toggle_rule(rule)).pack(side="left", padx=(0, px(10)))
        self.pill(right, "↺", lambda: self.delete_rule(rule), size=10, padx=6, pady=2).pack(side="left")
        looks = tk.Frame(body, bg=body.cget("bg"))
        looks.pack(side="right", padx=(px(10), px(10)))
        if example is not None and self.filterblade is not None:
            text = short_name(self._name(example.base), 22)
            if example.stack_size > 1:
                text = f"{example.stack_size}x {text}"
            before = evaluate(self.filterblade, example, 80)
            after = evaluate(self.judged, example, 80) if rule.enabled else before
            for verdict, sign in ((before, " → "), (after, "")):
                shown = verdict.shown is not False
                self.game_label(looks, verdict_look(verdict), text if shown else self.t("step_hide"), small=True,
                                gone=not shown).pack(side="left")
                if sign:
                    self.label(looks, sign, color=colors.muted, points=11, side="left")
        words = tk.Frame(body, bg=body.cget("bg"))
        words.pack(side="left", fill="x", expand=True)
        self.label(words, self.change_title(rule), points=13, weight="bold", fill="x", wrap=420,
                   color=None if rule.enabled else colors.muted)
        detail = self.change_detail(rule)
        if detail:
            self.label(words, detail, color=colors.muted, points=10, fill="x", wrap=420)

    def change_title(self, rule):
        if rule.defence and len(rule.classes) > 1:
            words = self.t("pieces", label=defence_label(rule.defence, self.language))
        else:
            words = describe_rule(replace(rule, defence="", min_tier=None, max_tier=None, min_stack=None,
                                          exceptions=(), label=""), self.language)
        if rule.kind == "hide":
            return self.t("title_hide", what=words)
        if rule.kind == "show":
            return self.t("title_show", what=words)
        if rule.level:  # made by clicking loot (poe2_filter_loot)
            from poe2_filter_state import LEVEL_WORDS

            return f"{words} {display_label(LEVEL_WORDS[rule.level], self.language)}"
        if rule.shift:
            key = "title_up" if rule.shift > 0 else "title_down"
            return self.t(key, what=words, n=abs(rule.shift))
        if rule.min_stack:
            return self.t("title_stack", what=words, n=rule.min_stack, look=rule_look_name(rule, self.language))
        look = rule_look_name(rule, self.language)
        return self.t("title_like" if look else "title_look", what=words, look=look)

    def change_detail(self, rule):
        parts = []
        if rule.defence and len(rule.classes) == 1:
            parts.append(defence_label(rule.defence, self.language))
        if rule.min_tier and rule.min_tier == rule.max_tier:
            parts.append(f"T{rule.min_tier}")
        elif rule.min_tier or rule.max_tier:
            parts += [self.t(key, tier=tier)
                      for key, tier in (("from", rule.min_tier), ("up_to", rule.max_tier)) if tier]
        elif rule.kind != "style" and rule.rarities:
            parts.append(self.t("every_step"))
        if rule.exceptions:
            names = [self._name(base) for base in rule.exceptions]
            parts.append(self.t("except_hint", base=", ".join(dict.fromkeys(names))))
        if rule.keep_bases:
            parts.append(self.t("top_stay", count=len(rule.keep_bases)))
        rarities = ", ".join(display_label(RARITY_NAMES[rarity], self.language) for rarity in rule.rarities
                             if rarity in RARITY_NAMES)
        if rarities and rule.kind != "style":
            parts.append(rarities)
        if rule.endgame:
            parts.append(self.t("endgame"))
        return " · ".join(parts)

    def toggle_builder(self):
        self.builder_open = not self.builder_open
        self.fill_rules()

    def fill_builder(self):
        """The "Neue Regel" card alone: a click on one of its pills rebuilds nothing else."""
        colors, px = self.colors, self.px
        draft = self.draft
        chosen = self._draft_chosen()
        self.builder_shape = self._draft_shape()
        pills = self.builder_pills = {group: [] for group in chosen}
        frame = tk.Frame(self.builder, bg=colors.shell)
        card = self.card(frame)
        card.pack(fill="x", pady=(px(10), 0))
        body = card.body
        self.label(body, self.t("new_rule"), points=12, weight="bold", fill="x", pady=(0, px(6)))
        self.chip_row(body, [("hide", self.t("kind_hide")), ("show", self.t("kind_show"))], chosen["kind"],
                      self.draft_kind, into=pills["kind"]).pack(fill="x")
        names = (lambda klass: german_class(klass)) if self.language == "de" else (lambda klass: klass)
        for key, classes in (("weapons", WEAPON_CLASSES), ("armour", ARMOUR_CLASSES),
                             ("jewellery", JEWELLERY_CLASSES)):
            self.label(body, self.t(key), color=colors.muted, points=11, fill="x", pady=(px(6), 0))
            self.flow(body, [(klass, names(klass)) for klass in classes], chosen["class"], self.draft_class,
                      width=BUILDER_WIDTH, into=pills["class"]).pack(fill="x")
        if any(klass in ARMOUR_CLASSES for klass in draft.classes):
            self.label(body, self.t("defence"), color=colors.muted, points=11, fill="x", pady=(px(6), 0))
            entries = [("", self.t("any_defence"))] + [(key, defence_label(key, self.language)) for key in DEFENCES]
            self.flow(body, entries, chosen["defence"], self.draft_defence, width=BUILDER_WIDTH,
                      into=pills["defence"]).pack(fill="x")
        self.label(body, self.t("rarity"), color=colors.muted, points=11, fill="x", pady=(px(6), 0))
        self.chip_row(body, [(rarity, display_label(RARITY_NAMES[rarity], self.language)) for rarity in GEAR_RARITIES],
                      chosen["rarity"], self.draft_rarity, size=10, into=pills["rarity"]).pack(fill="x")
        self.label(body, self.t("tiers"), color=colors.muted, points=11, fill="x", pady=(px(6), 0))
        if draft.kind == "hide":
            entries = [(None, self.t("all_tiers"))] + [(tier, self.t("up_to", tier=tier)) for tier in (2, 3, 4)]
        else:
            entries = [(None, self.t("all_tiers"))] + [(tier, self.t("from", tier=tier)) for tier in (3, 4, 5)]
        self.chip_row(body, entries, chosen["tier"], self.draft_tier, size=10, into=pills["tier"]).pack(fill="x")
        toggles = [("endgame", self.t("endgame"))]
        top = self._draft_top()
        if top:
            toggles.append(("keep_top", self.t("keep_top", count=len(top))))
        self.chip_row(body, toggles, chosen["toggle"], self.draft_toggle, size=10,
                      into=pills["toggle"]).pack(fill="x", pady=(px(6), 0))
        self.pill(body, self.t("add"), self.add_draft, size=11, padx=12,
                  pady=4).pack(anchor="e", pady=(px(10), 0))
        self.swap(self.builder, frame, 0)

    def _draft_chosen(self):
        draft = self.draft
        return {"kind": {draft.kind}, "class": set(draft.classes), "defence": {draft.defence},
                "rarity": set(draft.rarities), "tier": {draft.max_tier if draft.kind == "hide" else draft.min_tier},
                "toggle": ({"endgame"} if draft.endgame else set()) | ({"keep_top"} if draft.keep_bases else set())}

    def _draft_shape(self):
        """What decides which rows and captions the card has; the chosen pills alone do not."""
        return (self.draft.kind, any(klass in ARMOUR_CLASSES for klass in self.draft.classes), bool(self._draft_top()))

    def update_builder(self):
        """After a click in the card: only the pills change colour, unless a row comes or goes. Rebuilding the card
        for every click took about a fifth of a second."""
        if getattr(self, "builder_shape", None) != self._draft_shape():
            self.fill_builder()
            return
        chosen = self._draft_chosen()
        for group, entries in self.builder_pills.items():
            for key, pill in entries:
                pill.set_tone("selected" if key in chosen[group] else "plain")
                if key == "keep_top":
                    pill.button.configure(text=self.t("keep_top", count=len(self._draft_top())))

    def _draft_top(self):
        if self.document is None or self.draft.kind != "hide":
            return ()
        found = []
        for klass in self.draft.classes:
            found += top_bases(self.document, klass)
        return tuple(sorted(set(found)))

    def draft_kind(self, kind):
        self.draft.kind = kind
        self.draft.max_tier = self.draft.min_tier = None
        self.draft.keep_bases = ()
        self.fill_builder()

    def draft_class(self, klass):
        classes = list(self.draft.classes)
        classes.remove(klass) if klass in classes else classes.append(klass)
        self.draft.classes = tuple(classes)
        if klass in classes and klass not in ARMOUR_CLASSES:
            self.draft.defence = ""  # a weapon or jewellery has no armour type
        if not any(item in ARMOUR_CLASSES for item in classes):
            self.draft.defence = ""
        if self.draft.keep_bases:
            self.draft.keep_bases = self._draft_top()
        self.update_builder()

    def draft_defence(self, defence):
        self.draft.defence = defence
        if defence:  # a defence only armour has: weapons and jewellery would silently drop out of the rule
            self.draft.classes = tuple(klass for klass in self.draft.classes if klass in ARMOUR_CLASSES)
        self.update_builder()

    def draft_rarity(self, rarity):
        chosen = set(self.draft.rarities) ^ {rarity}
        self.draft.rarities = tuple(item for item in GEAR_RARITIES if item in chosen) or (rarity,)
        self.update_builder()

    def draft_tier(self, tier):
        if self.draft.kind == "hide":
            self.draft.max_tier = tier
        else:
            self.draft.min_tier = tier
        self.update_builder()

    def draft_toggle(self, key):
        if key == "endgame":
            self.draft.endgame = not self.draft.endgame
        elif key == "keep_top":
            self.draft.keep_bases = () if self.draft.keep_bases else self._draft_top()
        self.update_builder()

    def _new_draft(self):
        """An empty rule; in the campaign it counts there, too, like a rule made in the pop-up."""
        return Rule("", classes=(), rarities=GEAR_RARITIES, endgame=self.owner.area_level() >= 65)

    def add_draft(self):
        draft = self.draft
        if not draft.classes:
            self.notice.show(self.t("need_class"))
            return
        rule = replace(draft, id="", created="")
        if rule.kind == "show":
            rule.style = "gear_highlightedsize"
            if self.document is not None:
                for block in self.document.blocks:
                    if block.enabled and block.type_path == "ut->rare" and block.kind == "Show" and block.style:
                        rule.style = block.style
                        break
        self._change(lambda: self.owner.add_rule(rule))
        self.draft = self._new_draft()
        self.fill_tabs()
        self.fill_rules()

    def toggle_rule(self, rule):
        def switch():
            rule.enabled = not rule.enabled
            self.owner.write()

        self._change(switch)
        self.fill_page()

    def delete_rule(self, rule):
        self._change(lambda: self.owner.remove_rule(rule))
        self.fill_tabs()
        self.fill_page()

    def choose_source(self, source):
        """Another filter from the menu, with the rules and colours it has of its own; nothing is written."""
        self.owner.pick(source)
        self.owner.tell_popup()
        self.refresh()

    def _change(self, action):
        started = time.perf_counter()
        try:
            with self.host.state.layer_step():
                action()
        except Exception as error:  # noqa: BLE001
            logging.exception("Itemfilter: Schreiben fehlgeschlagen.")
            self.notice.show(trouble_words(error, self.language))
            return False
        logging.info("Itemfilter: Filter geschrieben in %.0f ms.", (time.perf_counter() - started) * 1000)
        if self.document is not None:
            judged = self.owner.effective(self.source)
            if judged is not self.judged:  # the rules or the colours changed
                self.judged = judged
                self.filterblade = without_rules(judged)
        name, active = self.owner.in_game()
        self.notice.show((self.t("written", name=name) + "\n" if active else "") + self.after_change(), seconds=6)
        self.host.state.rules_changed()
        return True

    # ---------------------------------------------------------------------------------------- structure column

    def fill_structure(self):
        colors, px = self.colors, self.px
        holder = getattr(self, "pro", None)
        if holder is None or not holder.winfo_exists():
            return
        column = tk.Frame(holder, bg=colors.shell)
        self.label(column, self.t("test"), points=15, weight="bold", fill="x", pady=(0, px(6)))
        test = self.card(column, pady=8)
        test.pack(fill="x", pady=(0, px(12)))
        self.label(test.body, self.t("test_hint"), color=colors.muted, points=11, fill="x")
        entry = tk.Text(test.body, height=3, bg=colors.field, fg=colors.text, insertbackground=colors.text, bd=0,
                        highlightthickness=0, font=self.font(10), wrap="word")
        entry.pack(fill="x", pady=(px(4), 0))
        if self.test_text:
            entry.insert("1.0", self.test_text)
        result = tk.Frame(test.body, bg=test.body.cget("bg"))
        result.pack(fill="x")

        def tested(_event=None):
            self.test_text = entry.get("1.0", "end").strip()
            self.clear(result)
            item = read_item(self.test_text)
            if item is None or self.judged is None:
                return
            item, identified = as_dropped(item)
            level = self.owner.area_level()
            verdict = evaluate(self.judged, replace(item, unid_tier=5) if identified else item, level)
            what, where = explain(verdict.block, self.language)
            shown = verdict.shown is not False
            self.label(result, ("● " if shown else "○ ") + self.t("shown" if shown else "hidden"),
                       color=SHOWN_COLOR if shown else HIDDEN_COLOR, weight="bold", fill="x", pady=(px(4), 0))
            self.label(result, f"{item.base} · {item.item_class}", color=colors.text, fill="x")
            if identified:
                self.label(result, self.t("as_dropped"), color=colors.muted, points=11, fill="x")
            self.label(result, what + (f" — {where}" if where else ""), color=colors.muted, points=11, fill="x",
                       wrap=560)
            for tier, outcome in tier_outcomes(self.judged, item, level).items():
                sign, block = "✓" if outcome.shown else "–", explain(outcome.block, self.language)[0]
                self.label(result, f"T{tier}: {sign}  {block}", color=colors.muted, points=11, fill="x")

        entry.bind("<KeyRelease>", lambda _event: self.window.after_idle(tested), add="+")
        entry.bind("<<Paste>>", lambda _event: self.window.after(20, tested), add="+")
        tested()
        self.label(column, self.t("structure"), points=15, weight="bold", fill="x", pady=(0, px(6)))
        self.sections = {}  # number -> (title, counts and blocks)
        self.structure = None
        if self.judged is None:
            self.swap(holder, column)
            return
        counts = {}
        for block in self.judged.blocks:
            entry_count = counts.setdefault(block.section, {"show": 0, "hide": 0, "off": 0, "blocks": []})
            entry_count["blocks"].append(block)
            if not block.enabled:
                entry_count["off"] += 1
            elif block.kind == "Hide":
                entry_count["hide"] += 1
            else:
                entry_count["show"] += 1
        titles = {number: title for number, title, _ in self.judged.sections}
        self.sections = {number: (titles.get(number, ""), entry_count) for number, entry_count in counts.items()
                         if number}
        # One text widget holds every section and opened block: a widget per line made this column 260 widgets,
        # most of the time the window took to open, and each opened section another hundred.
        card = self.card(column, pady=8)
        card.pack(fill="x")
        fill = card.body.cget("bg")
        box = tk.Frame(card.body, bg=fill, height=1)
        box.pack_propagate(False)
        box.pack(fill="x")
        text = tk.Text(box, bg=fill, fg=colors.text, bd=0, highlightthickness=0, wrap="word", font=self.font(9),
                       cursor="arrow", padx=0, pady=0, takefocus=False, selectbackground=colors.line,
                       inactiveselectbackground=colors.line, insertwidth=0)
        text.pack(fill="both", expand=True)
        text.tag_configure("section", font=self.font(11, "bold"), spacing1=px(7), spacing3=px(2), lmargin2=px(18))
        text.tag_configure("first", spacing1=0)
        text.tag_configure("counts", font=self.font(9), foreground=colors.muted)
        text.tag_configure("block", spacing1=px(4), lmargin1=px(14), lmargin2=px(14))
        try:
            text.tag_configure("block", lmargincolor=fill)  # the swatch's background stays off the indent
        except tk.TclError:
            pass  # Tk before 8.6.6
        text.tag_configure("show", font=self.font(9, "bold"), foreground=SHOWN_COLOR)
        text.tag_configure("hide", font=self.font(9, "bold"), foreground=HIDDEN_COLOR)
        text.tag_configure("off", font=self.font(9, "bold"), foreground=colors.muted)
        text.tag_configure("muted", foreground=colors.muted)
        text.tag_configure("conditions", foreground=colors.muted, lmargin1=px(18), lmargin2=px(18))
        for name in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            text.bind(name, lambda event: (self.wheel(event), "break")[1])
        text.bind("<Configure>", lambda event: self._fit_structure(event.width))
        self.structure = (box, text)
        self._fill_sections()
        self.swap(holder, column)

    def _fill_sections(self):
        box, text = self.structure
        px = self.px
        text.configure(state="normal")
        text.delete("1.0", "end")
        for index, (number, (title, entry_count)) in enumerate(self.sections.items()):
            opened = number in self.open_sections
            tag = f"section:{number}"
            tags = ("section", tag) + (("first",) if index == 0 else ())
            text.insert("end", ("▾ " if opened else "▸ ") + f"[{number}] {title}", tags)
            # One unit with non-breaking spaces: beside a long title the counts move whole to the next line.
            counts = self.t("section_counts", show=entry_count["show"], hide=entry_count["hide"],
                            off=entry_count["off"]).replace(" ", "\u00a0")
            text.insert("end", "\t" + counts, (tag, "counts"))
            text.insert("end", "\n", tags)
            text.tag_bind(tag, "<Button-1>", lambda _event, number=number: self.toggle_section(number))
            text.tag_bind(tag, "<Enter>", lambda _event: text.configure(cursor="hand2"))
            text.tag_bind(tag, "<Leave>", lambda _event: text.configure(cursor="arrow"))
            if opened:
                for block in entry_count["blocks"][:60]:
                    self._block_line(text, block)
        if text.get("end-2c") == "\n":
            text.delete("end-2c")
        text.configure(state="disabled")
        self._fit_structure(text.winfo_width())

    def _fit_structure(self, width):
        """The list is as tall as its lines at the column's width; the column scrolls, not the list."""
        box, text = self.structure
        if width <= 1:
            return  # not laid out yet: at one pixel wide every letter would wrap; <Configure> comes with the width
        text.configure(tabs=(width - self.px(2), "right"))
        height = int(text.tk.call(text._w, "count", "-update", "-ypixels", "1.0", "end"))
        if abs(box.winfo_reqheight() - height) > 1:
            box.configure(height=max(1, height))

    def _block_line(self, text, block):
        kind = ("show" if block.kind != "Hide" else "hide") if block.enabled else "off"
        swatch = block.colors()
        if swatch:
            fg = _hex(swatch.get("SetTextColor", (200, 200, 200)))
            bg = _hex(swatch.get("SetBackgroundColor", (0, 0, 0)))
            tag = f"swatch:{fg}:{bg}"
            text.tag_configure(tag, foreground=fg, background=bg, font=self.font(9, "bold"))
            text.insert("end", " Aa ", ("block", tag))
            text.insert("end", " ", "block")
        word = ("Show" if kind == "show" else "Hide") if block.enabled else self.t("off")
        text.insert("end", word + "  ", ("block", kind))
        # The list shows the file as it stands: only here FilterBlade's name of the tier tells two rules apart.
        words = " · ".join(filter(None, (explain(block, self.language)[0], block.tier))) \
            if block.type_path or block.tier else "—"
        text.insert("end", words + "\n", ("block",) if block.enabled else ("block", "muted"))
        conditions = " · ".join(self._condition_text(statement) for statement in block.conditions[:5])
        if conditions:
            text.insert("end", conditions + "\n", "conditions")

    def _condition_text(self, statement):
        values = statement.values
        shown = ", ".join(values[:3]) + (f" +{len(values) - 3}" if len(values) > 3 else "")
        return f"{statement.keyword} {statement.operator} {shown}".replace("  ", " ")

    def toggle_section(self, number):
        self.open_sections ^= {number}
        if getattr(self, "structure", None) is not None and number in self.sections \
                and self.structure[1].winfo_exists():
            self._fill_sections()
        else:
            self.fill_structure()


# -------------------------------------------------------------------------------------------- hooks for the overlay


def press(app, item_text=None):
    """Alt+F: the copied item (or None) goes to the app's item filter."""
    try:
        controller(app).press(item_text)
    except Exception:  # noqa: BLE001 - the hotkey must never take the Runbook down
        logging.exception("Itemfilter: Öffnen fehlgeschlagen.")


def start(app):
    """Runbook start: take a new FilterBlade export over with the player's rules."""
    try:
        # Nothing opens the old rules any more (Alt+F is FilterBlade now). A copy "… (Runbook)" of an online filter keeps
        # them and takes what is new in FilterBlade, choosing the filter itself leaves them. A local one has no such way
        # out, so a new export of it stays as it is.
        controller(app).sync_in_background(local=False)
    except Exception:  # noqa: BLE001
        logging.warning("Itemfilter: Start-Abgleich fehlgeschlagen.", exc_info=True)


