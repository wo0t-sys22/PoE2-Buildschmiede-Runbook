"""The run checklists put aside before, to take up again or to drop (Fabi, 01.01.2027, L357: in the options below "Neue
Run-Checkliste" and in the campaign book). Both places show what earlier_runs() says and do what this module does, so
they stay alike. A list is known by how far it came and by its ticks: older files hold neither a name nor a day."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
import re
from typing import NamedTuple

import server
from poe2_campaign_bonuses import act_label
from poe2_language import CATALOG, pair_text
from poe2_r18_features import hud_check_id
from poe2_shared_content import campaign_section_rows

EARLIER_RUNS = ("Frühere Durchläufe", "Earlier runs")
OPEN_AGAIN = ("Wieder öffnen", "Open again")
DELETE = ("Löschen", "Delete")
STAYS = ("Deine jetzige Liste bleibt dabei gespeichert.", "Your current list stays saved.")
TIPS = {
    "runs": ("Alte Checklisten wieder öffnen oder löschen.", "Open old checklists again or delete them."),
    "pick": ("Welche alte Checkliste du öffnen oder löschen willst.", "Which old checklist to open or delete."),
    "new": ("Startet eine leere Checkliste. Die jetzige bleibt gespeichert.",
            "Starts an empty checklist. The current one stays saved."),
    "open": STAYS,
    "delete": ("Fragt vorher nach. Deine anderen Listen bleiben.", "Asks first. Your other lists stay."),
}
ACT_IN_KEY = re.compile(r"(?<![a-z0-9])a([1-6])-")


class Run(NamedTuple):
    id: str
    name: str  # "Akt 4 · 86 Haken"
    when: str  # the day it was used last, in a sentence


@lru_cache(maxsize=1)
def act_of_checks():
    """check ID -> act, from the areas the steps stand in, also for the rows that carry no ID of their own."""
    acts = {}
    for ident, layout in CATALOG["areaLayouts"].items():
        act = ACT_IN_KEY.match(ident)
        if act is None or "sections" not in layout:
            continue
        number = int(act[1])
        acts[hud_check_id("layout", ident)] = number
        for mode in ("basis", "veteran"):
            for section, _meta, rows in campaign_section_rows(layout, mode):
                untracked = 0
                for row in rows:
                    check = row.get("checkId")
                    if not check:
                        check = hud_check_id("area", ident, section["heading"], untracked)
                        untracked += 1
                    acts[check] = max(number, acts.get(check, 0))
    return acts


def furthest_act(ticks):
    """The last act with a tick, 0 where none of them belongs to one."""
    acts = act_of_checks()
    return max((acts.get(key) or int((ACT_IN_KEY.search(key) or (0, 0))[1]) for key in ticks), default=0)


def _day(left):
    try:
        return date.fromisoformat(left)
    except ValueError:
        return None


def run_of(saved, language):
    """A saved list (Checklists.earlier) in the words both places show."""
    from poe2_atlas_strategy_ui import day_label
    act, count, day = furthest_act(saved["checked"]), len(saved["checked"]), _day(saved["left"])
    english = language == "en"
    parts = [act_label(f"Act {act}", language)] if act else []
    parts.append((f"{count} tick{'' if count == 1 else 's'}") if english else f"{count} Haken")
    when = pair_text("Wann du die Liste zuletzt benutzt hast, ist nicht gespeichert.",
                     "When you last used this list was not saved.", language)
    if day is not None:
        short = day_label(day.isoformat(), language)
        parts.append(short)
        when = f"Last used on {short}, {day.year}." if english else f"Zuletzt benutzt am {short}{day.year}."
    return Run(saved["id"], " · ".join(parts), when)


class EarlierRunsMixin:
    """The earlier runs in the StandaloneOverlay."""

    earlier_run = ""  # the one chosen in the options and in the campaign book

    def earlier_runs(self):
        return [run_of(saved, self.language) for saved in server.earlier_checklists(self.state)]

    def chosen_run(self, runs):
        """The one of them that is chosen, at first the one put aside last; None without any."""
        return next((run for run in runs if run.id == self.earlier_run), runs[0] if runs else None)

    def choose_earlier_run(self, ident):
        if ident != self.earlier_run:
            self.earlier_run = ident
            self.earlier_runs_changed()

    def earlier_runs_changed(self):
        """The options and the campaign book show the lists as they are now."""
        if self.settings_open():
            self.settings.sync_option("checklist_runs")
        if page := self._book_page():
            page.show_runs()

    def _book_page(self):
        """The campaign book (AreaBook) where the HUD has it open."""
        page = getattr(getattr(self.current, "route_rows", None), "campaign_page", None)
        return page if hasattr(page, "show_runs") and page.winfo_exists() else None

    def _played(self):
        """Whose list is being played, and which: the server changes nothing where that is no longer so."""
        return {key: self.checklist[key] for key in ("character", "runId")}

    def _change_run(self, action, run, played, title, parent):
        try:
            snapshot = server.change_checklist({"action": action, "run": run.id, **played})
        except (OSError, ValueError):
            self.inform(pair_text(*title, self.language), pair_text(
                "Das hat nicht geklappt. Deine Listen und Haken sind unverändert.",
                "That did not work. Your lists and ticks are unchanged.", self.language), parent=parent)
            self.earlier_runs_changed()
            return False
        self.checklist = self.confirmed_checklist(snapshot)
        self.earlier_run = ""
        return True

    def open_earlier_run(self, run, *, parent=None):
        """Takes up an earlier list; the one being played is put aside with its ticks. No character is asked about a
        fresh one then, and the speedrun timer runs on."""
        if not self._change_run("open", run, self._played(), OPEN_AGAIN, parent):
            return False
        self.keep_checklist()
        self.current.refresh_guide(in_place=True)
        self.earlier_runs_changed()
        page = self._book_page()
        say = page.tell if page and page.winfo_viewable() else self.current.flash
        say(pair_text(f"Wieder offen: {run.name}", f"Open again: {run.name}", self.language))
        return True

    def delete_earlier_run(self, run, *, parent=None):
        """Drops one earlier list, always after a question. Every character can have a list of the same ID: where
        another one is played by the time of the answer, nothing is dropped."""
        english, played = self.language == "en", self._played()
        if not self.ask("Delete run?" if english else "Durchlauf löschen?",
                        f"“{run.name}” is gone after that. Your other lists stay." if english else
                        f"„{run.name}“ ist danach weg. Deine anderen Listen bleiben.", parent=parent,
                        accept=DELETE[english], cancel="Keep" if english else "Behalten", danger=True):
            return False
        if not self._change_run("delete", run, played, DELETE, parent):
            return False
        self.earlier_runs_changed()
        return True
