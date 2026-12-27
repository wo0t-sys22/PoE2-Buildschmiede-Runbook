"""The hideout's block "Fortschritt" of the SSF mode, in the place of the market report (Fabi, 23.12.2026: who plays
without trade has no use for prices when the character enters the hideout).

It says what brings one's own game on, only from what the Runbook knows: the next step on the way through the Atlas in
the order for SSF, the campaign's permanent bonuses still open, and the items of the build guide's phase with where they
drop. A unique or a Lineage Support without a documented place stays away instead of a guess; a base says from which
item level it drops and opens in the crafting workbench.

"Meine Liste" shows the points of one's own notes (poe2_note_format) in the hideout as a reminder: a click ticks one.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import tkinter as tk

from poe2_language import display_label

ITEMS = 5
TEXT = {
    "way": ("Dein Weg im Atlas", "Dein Weg im Atlas", "Your way through the Atlas"),
    "bonuses": ("Dauerhafte Boni", "Permanente Boni", "Permanent bonuses"),
    "bonus_count": ("{done} von {total} geholt", "{done} von {total} geholt", "{done} of {total} collected"),
    "items": ("Für deinen Build", "Für deinen Build", "For your build"),
    "no_build": ("Wähle einen Build, dann stehen hier seine Items und wo sie droppen.",
                 "Wähle einen Build, dann stehen hier seine Items und wo sie droppen.",
                 "Pick a build and its items and where they drop show here."),
    "no_items": ("Für diese Phase nennt der Build keine neuen Items.", "Für diese Phase nennt der Build keine neuen Items.",
                 "The build names no new items for this phase."),
    "choose_build": ("Build wählen", "Build wählen", "Pick a build"),
    "bench": ("Crafting-Werkbank", "Crafting-Werkbank", "Crafting workbench"),
    "atlas": ("Atlas-Fortschritt", "Atlas-Fortschritt", "Atlas progress"),
    "tasks": ("Offen", "Offen", "Open"),
    "tasks_done": ("Alles erledigt.", "Alles erledigt.", "All done."),
    "no_tasks": ("Schreib in deine Notizen Punkte mit [] davor, dann stehen sie hier zum Abhaken.",
                 "Schreib in deine Notizen Punkte mit [] davor, dann stehen sie hier zum Abhaken.",
                 "Write points with [] in front into your notes and they show here to tick off."),
    "notes": ("Notizen öffnen", "Notizen öffnen", "Open notes"),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


@dataclass(frozen=True)
class Wanted:
    """An item of the phase: its name, the line on where it drops, its picture and what a click opens: the place's
    Lexicon entry or the base in the workbench."""
    title: str
    line: str
    art: str
    place: str = ""
    base: str = ""


def atlas_steps(panel, checklist):
    """[(step, state, title, note, picture, quest)]: the step of now and the one after it in SSF. panel: the HUD's Atlas
    pages, whose checks count; `checklist` the run's, which the panel has only once one opened it."""
    from poe2_endgame_atlas_ui import PATH_ART, atlas_path, path_text

    if panel.data is None:  # the pages load their data once one opens
        panel._load()
    if panel.data is None:
        return []
    language = panel.get_language()
    kept, panel.checklist = panel.checklist, checklist
    try:
        tier = next((index for index in range(3) if not panel.tier_done(index)), 2)
        order, states, now = atlas_path(tier, "ssf", panel.path_progress())
    finally:
        panel.checklist = kept
    later = next((step for step in order[order.index(now) + 1:] if states[step] != "done"), None)
    return [(step, states[step], path_text(step, "title", language, "ssf", states),
             path_text(step, "note", language, "ssf", states), PATH_ART[step])
            for step in (now, later) if step]


def _drop_line(places=(), level=0, *, language):
    from poe2_item_source import Source, chip_words

    return "".join(chip_words(Source(tuple(places), level), language))


def wanted_items(build, stage, language, limit=ITEMS):
    """The items of the phase one can look for: uniques and Lineage Supports with a documented place first, then the
    bases that are new in the phase, weapons and armour before the rest, with the item level they drop from."""
    from poe2_build_art import item_art_ref
    from poe2_build_gear_ui import JEWELLERY, _items, bench_base, phase_news
    from poe2_build_loadout import slot_label, stage_loadout
    from poe2_build_loadout_ui import _item_caption
    from poe2_crafting_engine import bench
    from poe2_item_source import support_places, unique_places
    from poe2_lexicon import is_lineage_support

    def art(slot):
        name = (slot.item.record or {}).get("name") or slot.item.name if slot.item else ""
        return item_art_ref(name or slot.base, slot.base) or (slot.item.icon if slot.item else "") or ""

    found, slots = {}, _items(stage, language)
    for slot in slots.values():
        name = (slot.item.record or {}).get("name") or slot.item.name if slot.item else ""
        if places := unique_places(name):
            found.setdefault(name, Wanted(_item_caption(slot), _drop_line(places, language=language), art(slot),
                                          place=places[0].ident))
    for group in stage_loadout(stage, language).gems:
        for gem in group.sockets if group.enabled else ():
            if gem.record and is_lineage_support(gem.record) and (places := support_places(gem.id)):
                found.setdefault(gem.id, Wanted(gem.name, _drop_line(places, language=language), gem.icon or "",
                                                place=places[0].ident))
    db, bases = bench(), []
    # The first phase has nothing before it: there every item of it is new.
    news = [(key, slot) for key, _old, slot in phase_news(build, stage, language)] or list(slots.items())
    for key, slot in news:
        if key.startswith(("flask", "charm")) or key in ("lifeFlask", "manaFlask"):
            continue
        base = bench_base(db, ((stage.get("plannerGear") or {}).get(key) or {}).get("base") or slot.base)
        if not base or unique_places((slot.item.record or {}).get("name") or slot.item.name if slot.item else ""):
            continue
        level = db.bases[base].get("dropLevel") or 0
        line = _drop_line(level=level, language=language) if level > 1 else slot_label(key, language)
        bases.append((key in JEWELLERY, Wanted(_item_caption(slot), line, art(slot), base=base)))
    bases.sort(key=lambda row: row[0])
    return [*found.values(), *(row for _minor, row in bases)][:limit]


def open_bonuses(view, language):
    """(done, total) of the campaign's permanent bonuses while some are open: in the campaign, and later only for a run
    that ticks them."""
    from poe2_campaign_bonuses import bonus_page
    from poe2_campaign_book import current_act
    from poe2_overlay_base import campaign_index

    app = view.app
    if not app.checklist_enabled:
        return None
    index = campaign_index(app.state.get("routeClues", ()))
    page = bonus_page(app.state, index, language, app.checklist["checked"], current_act(app.state, index))
    done, total = page["done"], page["total"]
    return (done, total) if 0 < done < total else None


def render_progress(view, parent, language, facts):
    """Draws the block with the hideout's own lines (HideoutViewMixin.hideout_row)."""
    from poe2_build_gear_ui import open_workbench
    from poe2_campaign_bonuses import CAMPAIGN_BONUS_PAGE
    from poe2_endgame_atlas_ui import PATH_STATES

    body = view._hideout_card(parent, "progress", language)
    left, right = view._hideout_columns(body)
    app = view.app
    part = view._hideout_part(left, text("way", language))
    if view.section_available("endgame"):
        steps = atlas_steps(view.endgame, app.checklist if app.checklist_enabled else None)
        for index, (step, state, title, note, art) in enumerate(steps):
            view.hideout_row(part, title, lambda: view.open_atlas_tab("progression"), art=art,
                             subtitle=note if not index else "", chip=display_label(PATH_STATES[state], language),
                             good=not index)
        body.hideout_steps = tuple(step for step, *_ in steps)
    try:
        bonuses = open_bonuses(view, language)
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        logging.warning("Permanente Boni für den Hideout nicht lesbar: %s", error)
        bonuses = None
    if bonuses:
        view.hideout_row(part, text("bonuses", language),
                         lambda: view.open_hideout_lookup("campaign", CAMPAIGN_BONUS_PAGE),
                         art="topics/book-of-specialisation.webp",
                         subtitle=text("bonus_count", language, done=bonuses[0], total=bonuses[1]))
    body.hideout_bonuses = bonuses
    part = view._hideout_part(right, text("items", language))
    build, stage, items = facts["build"], facts["stage"], []
    if build is None or stage is None:
        view.notice_card(part, text("no_build", language))
    else:
        try:
            items = wanted_items(build, stage, language)
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            logging.warning("Items der Build-Phase für den Hideout nicht lesbar: %s", error)
        for item in items:
            action = (lambda item=item: view.open_link(("term", item.place))) if item.place else \
                (lambda item=item: open_workbench(view, item.base, view._hideout_level(), ()))
            view.hideout_row(part, item.title, action, art=item.art, glyph="build", subtitle=item.line)
        if not items:
            view.notice_card(part, text("no_items", language))
    body.hideout_items = tuple(items)
    buttons = [(text("bench", language), app.open_crafting_window)]
    if build is None:
        buttons.insert(0, (text("choose_build", language), view._open_hideout_build))
    view._hideout_buttons(body, buttons)


def listed_tasks(view):
    """The points the page shows: the open ones and those ticked since one entered the hideout, so a wrong click can be
    taken back."""
    entry = view._hideout_entry()
    if getattr(view, "hideout_ticked_entry", None) != entry:
        view.hideout_ticked_entry, view.hideout_ticked = entry, set()
    return tuple(task for task in view.note_tasks() if not task.done or (task.group, task.text) in view.hideout_ticked)


def render_tasks(view, parent, language, facts):
    """Draws the points of the notes as large lines with their box."""
    from poe2_note_format import box_picture
    from poe2_overlay_theme_art import mix_color

    theme, px = view.theme, view.layout.px
    body = view._hideout_card(parent, "list", language)
    shown = facts["tasks"]
    group = None
    size = view._hideout_icon(20)
    rows = []

    def tick(task):
        view.hideout_ticked.add((task.group, task.text))
        view.tick_note(task.line, not task.done)
        view.update(view.app.state, force=True)

    for task in shown:
        if task.group != group:
            group = task.group
            view._hideout_part(body, group or text("tasks", language))
        shell, inner, surface = view._hideout_surface(body, 12)
        shell.pack(fill="x", pady=(0, px(4)))
        box = box_picture(view.window, size, px(9), task.done, surface, mix_color(surface, theme.text, .55))
        ink = mix_color(surface, theme.text, .5) if task.done else theme.text
        look = dict(bg=surface, activebackground=surface, bd=0, highlightthickness=0, relief="flat", overrelief="flat",
                    cursor="hand2", command=lambda task=task: tick(task))
        words = tk.Button(inner, text=task.text, image=box, compound="left", anchor="w", justify="left", fg=ink,
                          activeforeground=ink, font=view.struck_font(11) if task.done else view.ui_font(11), padx=px(6),
                          pady=px(5), **look)
        words.pack(fill="x")
        words.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(60, event.width - size - px(26))))
        words.task = task
        shell.activate(words)
        rows.append(words)
    if not shown:
        view.notice_card(body, text("tasks_done" if view.note_tasks() else "no_tasks", language))
    body.hideout_tasks = rows
    view._hideout_buttons(body, [(text("notes", language), view.toggle_notes)])
