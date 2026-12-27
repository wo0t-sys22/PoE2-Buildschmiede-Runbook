"""The page of an endgame area that is no Atlas map, such as Atziri's Temple: in the HUD while the character is there,
and in the Lexicon (poe2_places, tools/build_places.py).

A map card without a run: on top the area's picture with its name and what it is, one card with the few steps that
count, its bosses as closed bars, and folded what one looks up on the spot, such as the temple's rooms with the pictures
of the Temple Console. The arenas of Breach, Abyss and Ritual that the map Lexicon already knows use the same page.
"""
from pathlib import Path
import tkinter as tk

from poe2_farm_steps import whole_words
from poe2_hud_cards import column, muted
from poe2_language import display_label
from poe2_lexicon_sheet import LexiconSheet
from poe2_lexicon_ui import (WEB_ENTRY_LABEL, _lineage_location_entries, _localized_url as localized_url,
                             _native_guide_action, _related_tile)
from poe2_map_tips_ui import _screenshots, atlas_state, boss_bar, map_screenshots, shot_banner
from poe2_overlay_theme_art import mix_color
from poe2_round_art import disc_icon
from poe2_temple_play import played_at
from poe2_website_content import localized_text

IMAGES = Path(__file__).resolve().parent / "images"
STEPS_HEADING = ("So läuft es ab", "So läuft es ab", "How it goes")
QUEST_LABEL = ("Atlas-Quest", "Atlas-Quest", "Atlas quest")
RELATED_HEADING = ("Passt dazu", "Passt dazu", "Related")
LINEAGE_LABEL = ("Abstammung", "Lineage Supports", "Lineage Supports")
ROW_ART = 40  # the picture of a room or medallion, in the draft's pixels


def place_pictures(record):
    """The area's own screenshots (images/places/<name>.png, or a map's), else the game's loading screen of its
    kind."""
    ident = record["id"]
    own = _screenshots(IMAGES / "places", ident.removeprefix("place.")) if ident.startswith("place.") else map_screenshots(ident)
    if own:
        return own
    path = IMAGES / f"{record['place'].get('picture')}.png"
    return [path] if path.is_file() else []


def _row(sheet, parent, row, language):
    """One room, medallion or reward: its picture, its name and what it is for."""
    window, px, fill = sheet.window, sheet.window.layout.px, parent.cget("bg")
    line = column(parent)
    line.pack(fill="x", padx=px(3), pady=(px(3), px(4)))
    if row.get("icon"):
        picture = disc_icon(line, window._icon_pixels(ROW_ART), art=row["icon"], ground=mix_color(fill, "#000000", .3))
        disc = tk.Label(line, image=picture, bg=fill, bd=0)
        disc.image = picture
        disc.pack(side="left", anchor="n", padx=(0, px(9)))
    texts = column(line)
    texts.pack(side="left", fill="x", expand=True)
    title = tk.Label(texts, text=localized_text(row["title"], language), bg=fill, fg=window.theme.text, anchor="w",
                     justify="left", font=window.ui_font(10, "bold"), bd=0, padx=0, pady=0)
    note = tk.Label(texts, text=localized_text(row["text"], language), bg=fill, fg=muted(window, fill), anchor="w",
                    justify="left", font=window.ui_font(10), bd=0, padx=0, pady=0)
    for label in (title, note):
        label.pack(fill="x")
        label.bind("<Configure>", lambda event, said=label.cget("text"): event.widget.configure(
            wraplength=max(1, event.width),
            text=whole_words(event.widget, event.widget.cget("font"), said, max(1, event.width))))
    line.place_title, line.place_text = title, note
    return line


def _fold(sheet, fold, language, place=None):
    with sheet.section(localized_text(fold["title"], language), fold=True, place=place) as surface:
        body = surface.sheet_body
        if fold.get("numbered"):
            sheet.steps([localized_text(row["text"], language) for row in fold["rows"]])
            return
        for row in fold["rows"]:
            if row.get("title"):
                _row(sheet, body, row, language)
            else:
                sheet.prose(body, localized_text(row["text"], language), points=10)


def _quest(window, ident, language):
    """The way to the Atlas quest the area belongs to as a tile, None where the player hides that part."""
    action = _native_guide_action(window, {"kind": "atlas", "id": ident}, "", language) if ident else None
    title = next((step["title"] for quest in window.endgame._questlines() for step in quest["steps"]
                  if step["id"] == ident), None) if action else None
    return {"title": localized_text(title, language), "action": action, "icon": "atlas_quests",
            "subtitle": display_label(QUEST_LABEL, language)} if title else None


def _tile(entry, language, pick):
    """A related entry; the drops of a boss carry its name and what they are below it ("Styrn · Abstammungs-
    Unterstützungen" as one title has no room in a tile)."""
    tile = _related_tile(entry, language, pick)
    if entry.target["row"]["id"].endswith("-lineage"):
        tile.update(title=entry.title.partition(" · ")[0], subtitle=display_label(LINEAGE_LABEL, language))
    return tile


def render_place(window, parent, entry, language, prose, into, *, pick=None):
    """Draws the page; entry is the lexicon entry, pick opens an entry it links to."""
    pick = pick or window._pick_lookup
    record, page = entry.target["row"], entry.target["row"]["place"]
    sheet = LexiconSheet(window, parent, language, prose, into, group="terms")
    title = entry.title
    subtitle = record["title"].get("de") if language == "hybrid" and record["title"].get("de") != title else None
    surface = sheet.header(title, None, window.theme.accent, [(display_label(record["topicLabel"], language), None, None)],
                           subtitle=subtitle)
    shot_banner(window, surface, place_pictures(record), ("place", record["id"]))
    if record["kind"] == "place":  # the summary of an arena of the map lexicon only names its bosses
        sheet.lead_lines([localized_text(record["summary"], language)])
    website = window.app.website_lexicon()
    found = _lineage_location_entries(record.get("related", ()), language, website)
    linked = [found[ident] for ident in dict.fromkeys(record.get("related", ())) if ident in found]
    bosses = [item for item in linked if item.target["row"].get("kind") == "boss"]
    if page["steps"]:
        never, heading = "", display_label(STEPS_HEADING, language)
        steps = [localized_text(step, language) for step in page["steps"]]
        if played := played_at(atlas_state(window), record["id"], language):
            # The chosen farm plays the place its own way: the snake must not use the benches or kill the Architect.
            heading, steps, never = f"{heading} · {played[0]}", *played[1:]
        with sheet.section(heading):
            sheet.steps(steps, never)
    # What one looks up on the spot with pictures (the temple's rooms) comes before the bosses' tall bars.
    looked_up = [fold for fold in page["folds"] if any(row.get("icon") for row in fold["rows"])]
    for fold in looked_up:
        _fold(sheet, fold, language, "body")
    for boss in bosses:
        boss_bar(window, sheet, boss, language, lambda boss=boss: pick(boss))
    for fold in page["folds"]:
        if fold not in looked_up:
            _fold(sheet, fold, language)
    tiles = [_tile(item, language, pick) for item in linked if item not in bosses]
    if quest := _quest(window, page.get("quest"), language):
        tiles.insert(0, quest)
    sheet.tiles(display_label(RELATED_HEADING, language), tiles)
    if record.get("url"):
        sheet.links(None, [(display_label(WEB_ENTRY_LABEL, language), localized_url(record["url"], language))],
                    external=True)
    return sheet
