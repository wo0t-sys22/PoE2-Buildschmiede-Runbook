"""The boss guide of the HUD in three states (draft boss.png, Fabi's choice L286, 22.12.2026).

"before": the boss's picture, his attacks as rows and the reward. "attack": one attack large, what he does and what
you do. "fight": only a sign for the attack, a sign for the answer and two to four words. Pictures and clips come from
images/bosses/<boss id>.png, the bundled GIFs and the website's MP4s (poe2_boss_clips); an attack without one shows its
sign, and a clip that arrives later takes that place by itself.
"""

from functools import lru_cache, partial
import logging
from pathlib import Path
from shutil import which
import subprocess
from threading import Thread
import tkinter as tk
import webbrowser

from poe2_boss_clips import clip_id
from poe2_boss_icons import ANSWER_INK, ATTACK_INK, answer_sign, attack_sign
from poe2_boss_short import short
from poe2_boss_stage import CLIP_IMAGES, Stage, clip_still
from poe2_gif import load_gif
from poe2_hud_cards import (
    GAP, HERO_RADIUS, STEP_INK, TICK, TICK_INK, Hero, MainButton, activate_card, arrow_label, caption_label, card,
    card_button, column, cover_photo, fit_font, pager, photo_pixels, picture_label, sign_card, sign_disc, sign_tile,
    tint, turn_page, unit, view_width,
)
from poe2_language import BOSS_LANGUAGES, area_label, boss_text, guide_edit, ui_text
from poe2_overlay_controls import FlowRow
from poe2_r18_features import term_aliases, term_key
from poe2_round_art import RoundPill, fold_disc, round_check
from poe2_term_tooltip import tooltip_art_ref

BOSS_SHOTS = Path(__file__).resolve().parent / "images" / "bosses"
BEFORE, ATTACK, FIGHT = "before", "attack", "fight"
WIDE = 640  # from this width on (draft pixels) the picture stands beside the rows
ANSWER_WIDTH = 330  # what one answer of the fight needs, else the next one stands below it
TIGHT = 345  # below this width pictures and signs are smaller so that the words keep their room
# The surfaces of "he does" and "you do" and their discs, from the draft.
ATTACK_FILL, ATTACK_DISC, ANSWER_FILL, ANSWER_DISC = "#2b1f1e", "#472a27", "#1b2a1f", "#274330"
FIGHT_DISCS = "#36211f", "#1d2f22"
# The frame of a bundled clip that shows the attack best, and its part: (frame, middle x, middle y, share of the
# width in a row, share as the large picture). Every other clip shows the middle of its middle frame.
STILLS = {
    "miller-ansturm.gif": (20, .75, .25, .3, .56),
    "miller-nahkampfschlag.gif": (11, .47, .45, .3, .56),
}
# The boss's own picture until there is a screenshot of him: (clip, frame, middle x, middle y, share).
PORTRAITS = {"miller": ("miller-nahkampfschlag.gif", 22, .59, .46, .42)}
REWARD = {"drop": ("Belohnung", "Reward", "gem"), "quest": ("Belohnung", "Reward", "gem"),
          "progress": ("Danach", "Next", "quest"), "nearby": ("In der Nähe", "Nearby", "lookup")}


# These fields may name items for the player; everywhere else a ring lies on the ground and a sword is the boss's.
ITEM_FIELDS = {"prep", "rewardText", "afterFight"}


@lru_cache(maxsize=None)
def everyday_words(language):
    """The names of the equipment classes: "Wand" and "Ring" are a wall and a circle in the texts about a fight."""
    return frozenset(term_key(name) for name, ident in term_aliases(language).items() if ident.startswith("equipment."))


class BossView:
    """Draws the boss page of a CompanionPanel and remembers what it shows."""

    def __init__(self, panel):
        self.panel = panel
        self.window = panel.overlay
        self.context = None
        self.laid_bare = False
        self.small = 1  # the share pictures and signs have on a tight page
        self.stills = {}  # MP4 path: PNG bytes, None while FFmpeg works or when it failed
        self.reset()

    # What the page shows --------------------------------------------------------------------------------------------
    def reset(self):
        self.state, self.index = BEFORE, 0
        self.understood = set()
        self.playing = False
        self.tactics = None  # open or closed by hand; else as the player's detail level wants it

    def sync(self, context):
        """A new boss, area or character starts at the overview, as does the page once it was left."""
        if context != self.context:
            self.reset()
            self.context = context
        self.lay_out()

    def lay_out(self):
        """Hides the tabs with a bare page and brings them back after it."""
        if self.bare != self.laid_bare:
            self.laid_bare = not self.laid_bare
            self.window._layout_controls()

    @property
    def key(self):
        return self.state, self.index, len(self.understood)

    @property
    def bare(self):
        """With an attack or in the fight the HUD shows only its head and the page, without tabs and search."""
        window = self.window
        return (self.state != BEFORE and window.guide_section == "boss" and not window.notes_open
                and not (window.vertical_hud or window.desktop_mode or window.welcome_sample))

    @property
    def narrow(self):
        """The bare page of the fight: its way back stands below the answers."""
        return self.state == FIGHT and self.bare

    def show(self, state, index=0):
        if (state, index) == (self.state, self.index):
            return
        self.state, self.index, self.playing = state, index, False
        window = self.window
        window.route_canvas.yview_moveto(0)
        window.update(window.app.state)

    def back(self):
        """From an attack or the fight to the overview; False there, the page then closes."""
        if self.state == BEFORE:
            return False
        self.show(BEFORE)
        return True

    def follow_fight(self, fighting):
        """The boss timer switches the open page."""
        window = self.window
        if window.guide_section != "boss" or window.notes_open or self.boss() is None:
            return
        if fighting:
            self.show(FIGHT)
        elif self.state == FIGHT:
            self.show(BEFORE)

    def title(self):
        """What the HUD's head names while an attack or the fight shows, "" for the area as everywhere else."""
        if self.state == BEFORE or self.window.notes_open or (boss := self.boss()) is None:
            return ""
        attacks = boss.get("attacks") or ()
        return self.name(boss, self.index) if self.state == ATTACK and self.index < len(attacks) else boss["name"]

    # Texts ----------------------------------------------------------------------------------------------------------
    def boss(self):
        row = next((row for row in self.panel.data.get("bosses", ()) if row["id"] == self.panel.boss_id), None)
        return boss_text(row, self.window.display_language) if row else None

    def value(self, boss, path, original):
        text = guide_edit("bossEdits", boss["id"], *path).get(self.window.display_language, original)
        return text.strip() if text else ""

    def name(self, boss, index):
        return self.value(boss, ("attacks", index, "name"), boss["attacks"][index].get("name")) or boss["name"]

    @staticmethod
    def brief(boss):
        """[(path, line)] that sum up the whole fight."""
        if steps := boss.get("compactSteps"):
            return [(("compactSteps", index), step) for index, step in enumerate(steps)]
        return [(("quick",), boss.get("quick"))]

    def phase(self, attack):
        return ui_text(attack.get("phase") or "", self.window.display_language)

    def text(self, parent, boss, path, original, **options):
        """A text of the guide with its glossary tooltips, links and the editor's colours; None without one."""
        window = self.window
        text = self.value(boss, path, original)
        if not text:
            return None
        return window.pack_message(parent, text, term_colors=window.route_term_colors([boss]),
                                   manual_colors=window.editor_colors(guide_edit("bossEdits", boss["id"], *path)),
                                   everyday=() if path[0] in ITEM_FIELDS else
                                   everyday_words(window.display_language), **options)

    def answer(self, boss, index):
        """(sign of the attack, sign of the answer, words) of an attack in the fight. Without checked short words, or
        when the editor changed the answer, the words are "" and the full answer stands there."""
        attack = boss["attacks"][index]
        entry = short(boss["id"], attack["id"]) if attack.get("id") else None
        if entry is None:
            return attack_sign(""), answer_sign(""), ""
        original = (attack.get("answer") or "").strip()
        edited = self.value(boss, ("attacks", index, "answer"), original) != original
        return (attack_sign(entry.get("attackIcon")), answer_sign("" if edited else entry.get("answerIcon")),
                "" if edited else entry.get(self.window.display_language) or "")

    def tr(self, german, english):
        return english if self.window.display_language == "en" else german

    # Pictures -------------------------------------------------------------------------------------------------------
    def media(self, boss, attack):
        """(kind, source) of an attack's clip: ("gif", path), ("mp4", path), ("download", catalogue entry) for one
        that lies on the website only, or None."""
        name = attack.get("animation")
        if name and (CLIP_IMAGES / name).is_file():
            return "gif", CLIP_IMAGES / name
        key, store = clip_id(boss, attack), getattr(self.window.app, "boss_clips", None)
        if key and store is not None and (path := store.playable(key)):
            return "mp4", path
        if attack.get("pilot_video") and (CLIP_IMAGES / attack["pilot_video"]).is_file():
            return "mp4", CLIP_IMAGES / attack["pilot_video"]
        if key and store is not None and key in store.catalogue and self.window.allows("endgame"):
            return "download", store.catalogue[key]
        return None

    def still(self, media, *, large=False):
        """(photo, part) of a clip for cover_photo, None while there is no picture of it."""
        if media is None or media[0] == "download":
            return None
        kind, path = media
        if kind == "gif":
            frame, x, y, row_share, large_share = STILLS.get(path.name, (None, .5, .5, .8, 1))
            photo = self._gif_photo(path, frame)
            return photo and (photo, (x, y, large_share if large else row_share))
        if path not in self.stills:
            self._read_still(path)
        data, root = self.stills[path], self.window.window
        photo = data and photo_pixels(root, ("mp4", str(path)),
                                      lambda: tk.PhotoImage(master=root, data=data, format="png"))
        return photo and (photo, None)

    def _gif_photo(self, path, frame):
        root = self.window.window

        def load():
            frames = load_gif(path)[3]
            chosen = frames[len(frames) // 2 if frame is None else min(frame, len(frames) - 1)]
            return tk.PhotoImage(master=root, data=chosen.image, format="gif")

        return photo_pixels(root, ("gif", str(path), frame), load)

    def _read_still(self, path):
        """Reads the picture of an MP4 beside the Tk thread and draws the page again once it is there."""
        self.stills[path] = None
        executable, window, found = which("ffmpeg"), self.window, []
        if not executable:
            return

        def work():
            try:
                found.append(clip_still(executable, path))
            except (OSError, subprocess.SubprocessError) as error:
                logging.warning("Boss-Clip %s ohne Vorschaubild: %s", path.name, error)

        thread = Thread(target=work, name="boss-clip-still", daemon=True)

        def finish():
            if window.app.closed:
                return
            if thread.is_alive():
                window.window.after(100, finish)
            elif found:
                self.stills[path] = found[0]
                if window.guide_section == "boss":
                    window.refresh_guide()

        thread.start()
        window.window.after(100, finish)

    def portrait(self, boss):
        """The boss's picture for the head of the page as a function of its size, None without one."""
        window = self.window
        root, shot, focus = window.window, BOSS_SHOTS / f"{boss['id']}.png", None
        if shot.is_file():
            photo = photo_pixels(root, ("png", str(shot), shot.stat().st_mtime_ns),
                                 lambda: tk.PhotoImage(master=root, file=str(shot)))
        elif boss["id"] in PORTRAITS and (CLIP_IMAGES / PORTRAITS[boss["id"]][0]).is_file():
            name, frame, *focus = PORTRAITS[boss["id"]]
            photo, focus = self._gif_photo(CLIP_IMAGES / name, frame), tuple(focus)
        else:
            photo, focus = next((still for attack in boss.get("attacks") or ()
                                 if (still := self.still(self.media(boss, attack), large=True))), (None, None))
        if not photo:
            return None
        return lambda width, height: cover_photo(root, photo, width, height, radius=unit(window, HERO_RADIUS),
                                                 focus=focus, fade=(window.theme.panel, unit(window, 120)))

    # The page -------------------------------------------------------------------------------------------------------
    def render(self, parent):
        window, boss = self.window, self.boss()
        if boss is None:
            window.pack_message(parent, self.tr("Dieser Boss-Guide ist nicht verfügbar.",
                                                "This boss guide is unavailable."), tone="muted")
            return
        attacks = boss.get("attacks") or ()
        if self.state != BEFORE and self.index >= len(attacks):
            self.state, self.index = BEFORE, 0
        page = tk.Frame(parent, bg=window.hud_bg)
        page.guide_card_color, page.boss_view = window.hud_bg, self
        page.pack(fill="x", pady=(unit(window, 7) if self.narrow else 0, 0))
        width = view_width(window)
        page.columns = self._columns(width)
        page.wide = page.columns > 1
        page.room = round(width * .55) - unit(window, GAP) if page.wide else width  # what the cards' side has
        self.small = .7 if width < unit(window, TIGHT) else 1
        page.bind("<Configure>", partial(self._resized, page))
        {BEFORE: self._render_before, ATTACK: self._render_attack, FIGHT: self._render_fight}[self.state](page, boss)

    def _columns(self, width):
        if self.state == FIGHT:
            return max(1, min(3, int(width / unit(self.window, ANSWER_WIDTH))))
        return 2 if width >= unit(self.window, WIDE) else 1

    def _resized(self, page, event):
        """A window dragged past the width of another column lays the page out again, a little late so that it does
        not go back and forth at the edge. In a HUD without its final width a new page would come out the same."""
        if (event.width > 1 and all(self._columns(event.width * share) != page.columns for share in (.97, 1.03))
                and self._columns(view_width(self.window)) != page.columns and turn_page(self.window, page)):
            page.columns = self._columns(event.width)

    def _halves(self, page):
        """The picture's place and the rows' place: one below the other, side by side where the page is wide."""
        if not page.wide:
            return page, page
        halves = []
        for number, weight in enumerate((9, 11)):
            half = tk.Frame(page, bg=page.cget("bg"), width=1)
            half.guide_card_color = page.guide_card_color
            half.grid(row=0, column=number, sticky="new", padx=(unit(self.window, GAP) if number else 0, 0))
            page.columnconfigure(number, weight=weight, uniform="boss")
            halves.append(half)
        return halves

    def _add(self, widget):
        widget.pack(fill="x", pady=(0, unit(self.window, GAP)))
        return widget

    # Before the fight -----------------------------------------------------------------------------------------------
    def _render_before(self, page, boss):
        window = self.window
        left, right = self._halves(page)
        attacks = boss.get("attacks") or ()
        chips = []
        if boss["id"] not in {row["id"] for row in self.panel.bosses_here(window.app.state["progress"]["currentAct"])}:
            # In his own area the HUD's head names it already.
            link = partial(window.show_boss_area, boss) if window.section_available("lookup") else None
            chips.append((area_label(boss["zone"], window.display_language), link, "pin"))
        if not boss.get("required"):
            chips.append(("Optional", None, None))
        action = (self.tr("Im Kampf", "In the fight"), "compact", partial(self.show, FIGHT)) if attacks else None
        page.hero = self._add(Hero(window, left, boss["name"], picture=self.portrait(boss), ink=ATTACK_INK, chips=chips,
                                   action=action))
        if window.display_language not in ("hybrid", *BOSS_LANGUAGES.get(boss["id"], {})):
            window.pack_message(left, ui_text("Hybridtext · Übersetzung ausstehend", window.display_language),
                                tone="muted", points=9)
        if self.value(boss, ("prep",), boss.get("prep")):
            shell, texts = sign_card(window, right, sign="inventory", caption=self.tr("Vorbereitung", "Preparation"),
                                     size=50 * self.small, share=.56)
            self.text(texts, boss, ("prep",), boss.get("prep"), points=11, padding=1)
            self._add(shell)
        page.rows = [self._attack_row(right, boss, index) for index in range(len(attacks))]
        side = left if page.wide else right
        page.reward = self._reward(side, boss)
        page.tactics = self._tactics(side, boss)

    def _attack_row(self, parent, boss, index):
        window, attack = self.window, boss["attacks"][index]
        u = partial(unit, window)
        shell = card(window, parent, pad=9)
        body, media, sign = shell.body, self.media(boss, attack), self.answer(boss, index)[0]
        width, height = u(138 * self.small), u(80 * self.small)
        if found := self.still(media):
            picture = cover_photo(body, found[0], width, height, radius=u(11), focus=found[1])
        else:
            picture = sign_tile(body, width, height, u(11), window.theme.field_color, sign, u(50 * self.small),
                                ATTACK_INK)
        picture_label(body, picture).pack(side="left")
        done = index in self.understood
        mark = (picture_label(body, round_check(body, u(26), True, TICK, TICK_INK)) if done
                else arrow_label(window, body))
        mark.pack(side="right", padx=(u(6), u(5)))
        texts = column(body)
        texts.pack(side="left", fill="x", expand=True, padx=(u(14), 0))
        button = card_button(window, texts, self.name(boss, index), partial(self.show, ATTACK, index))
        button.pack(fill="x")
        if note := self.phase(attack) or (self.tr("Clip ansehen", "Watch the clip") if media else ""):
            caption_label(window, texts, note).pack(anchor="w")
        activate_card(window, shell, button)
        shell.button, shell.media, shell.sign, shell.done = button, media, sign, done
        return self._add(shell)

    def _reward(self, parent, boss):
        window, kind = self.window, boss.get("rewardKind", "drop")
        original = "" if kind == "none" else boss.get("rewardText") or boss.get("reward")
        reward = self.value(boss, ("rewardText",), original) if kind != "none" else ""
        after = self.value(boss, ("afterFight",), boss.get("afterFight"))
        if not (reward or after):
            return None
        german, english, sign = REWARD.get(kind, REWARD["drop"])
        shell, texts = sign_card(window, parent, sign=sign, art=self._reward_art(reward), bare=True,
                                 size=50 * self.small, share=.56, caption=self.tr(german, english) if reward else "")
        if reward:
            self.text(texts, boss, ("rewardText",), original, points=11, padding=1, font=window.ui_font(11, "bold"))
        if after:
            self.text(texts, boss, ("afterFight",), boss.get("afterFight"), points=11, padding=1,
                      lead=self.tr("Nach dem Sieg", "After the win"), lead_tone="text")
        return self._add(shell)

    def _reward_art(self, text):
        """The game's picture of the first item the reward names, "" without one."""
        try:
            for _start, _end, record in self.window.app.term_tips.term_entries(text):
                if ref := tooltip_art_ref(record or {}):
                    return ref
        except (AttributeError, KeyError, TypeError, ValueError):
            pass
        return ""

    def _tactics(self, parent, boss):
        """The fight in a sentence, its plan and its sources, folded away unless the player reads in detail."""
        window, u = self.window, partial(unit, self.window)
        brief = [(path, line) for path, line in self.brief(boss) if self.value(boss, path, line)]
        plan, counter = (self.value(boss, (field,), boss.get(field)) for field in ("plan", "window"))
        sources = [source for code in boss.get("sources") or ()
                   if (source := self.panel.data.get("sources", {}).get(code))]
        if not (brief or plan or counter or sources):
            return None
        shell = card(window, parent, pad=9)
        body = shell.body
        head = column(body)
        head.pack(fill="x")
        picture_label(head, sign_disc(head, u(34), window.theme.field_color, sign="detailed", ink=STEP_INK,
                                      share=.56)).pack(side="left", padx=(u(2), 0))
        fold = picture_label(head, "")
        fold.pack(side="right", padx=(u(6), u(3)))
        names, content = column(head), column(body)
        names.pack(side="left", fill="x", expand=True, padx=(u(11), 0))

        def paint():
            fold.picture = fold_disc(fold, u(26), shell.opened, window.theme.control, window.theme.text)
            fold.configure(image=fold.picture)
            if shell.opened:
                content.pack(fill="x", pady=(u(7), u(2)))
            else:
                content.pack_forget()

        def toggle():
            self.tactics = shell.opened = not shell.opened
            paint()
            window._refit_route()
            window._schedule_targets()

        button = card_button(window, names, self.tr("Taktik", "Tactics") if brief or plan or counter else
                             self.tr("Quellen", "Sources"), toggle, points=11.5)
        button.pack(fill="x")
        for path, line in brief:
            self.text(content, boss, path, line, points=11, font=window.ui_font(11, "bold"))
        self.text(content, boss, ("plan",), boss.get("plan"), points=11)
        self.text(content, boss, ("window",), boss.get("window"), points=11, lead=self.tr("Konter", "Counter"),
                  lead_tone="success")
        if sources:
            row = FlowRow(content, bg=content.guide_card_color, gap=u(6))
            row.pack(fill="x", padx=window.layout.px(4), pady=(u(6), 0))
            for source in sources:
                RoundPill(window, row, source["label"], partial(webbrowser.open, source["url"]), toggle=True)
        activate_card(window, shell, button)
        shell.button, shell.content = button, content
        shell.opened = window.view_mode == "basis" if self.tactics is None else self.tactics
        paint()
        return self._add(shell)

    # One attack -----------------------------------------------------------------------------------------------------
    def _render_attack(self, page, boss):
        window, index = self.window, self.index
        attack, count = boss["attacks"][index], len(boss["attacks"])
        left, right = self._halves(page)
        sign, answer, _words = self.answer(boss, index)
        page.stage = self._add(Stage(self, left, boss, attack, sign))
        page.facts = {}
        for field, caption, icon, ink, disc, fill in (
                ("tell", self.tr("Der Boss macht", "Boss does"), sign, ATTACK_INK, ATTACK_DISC, ATTACK_FILL),
                ("answer", self.tr("Du machst", "You do"), answer, ANSWER_INK, ANSWER_DISC, ANSWER_FILL)):
            path, size = ("attacks", index, field), 64 * self.small
            if words := self.value(boss, path, attack.get(field)):
                shell, texts = sign_card(window, right, sign=icon, ink=ink, ground=disc, fill=tint(window, fill),
                                         caption=caption, size=size)
                font = fit_font(texts, window.ui_font, 13, words, page.room - unit(window, size + 40))
                self.text(texts, boss, path, attack.get(field), points=13, padding=1, font=font)
                page.facts[field] = self._add(shell)
        page.pager = self._add(pager(window, right, index, count, partial(self.show, ATTACK))) if count > 1 else None

        def understood():
            self.understood.add(index)
            self.show(*((ATTACK, index + 1) if index + 1 < count else (BEFORE,)))

        page.main = self._add(MainButton(window, right, self.tr("Verstanden", "Got it"), understood))

    # In the fight ---------------------------------------------------------------------------------------------------
    def _render_fight(self, page, boss):
        window, u = self.window, partial(unit, self.window)
        attacks = boss["attacks"]
        rows = tk.Frame(page, bg=page.cget("bg"), width=1)
        rows.pack(fill="x")
        columns = min(page.columns, len(attacks), 2 if len(attacks) == 4 else 3)
        for number in range(columns):
            rows.columnconfigure(number, weight=1, uniform="boss-fight")
        page.rows = []
        for index, attack in enumerate(attacks):
            sign, answer, words = self.answer(boss, index)
            shell = card(window, rows, pad=11)
            body, size = shell.body, u(60 * self.small)
            picture_label(body, sign_disc(body, size, FIGHT_DISCS[0], sign=sign, ink=ATTACK_INK)).pack(side="left")
            arrow_label(window, body).pack(side="left", padx=u(9 * self.small))
            picture_label(body, sign_disc(body, size, FIGHT_DISCS[1], sign=answer, ink=ANSWER_INK)).pack(side="left")
            texts = column(body)
            texts.pack(side="left", fill="x", expand=True, padx=(u(14), 0))
            name = self.name(boss, index)
            button = card_button(window, texts, words or name, partial(self.show, ATTACK, index), points=13)
            button.pack(fill="x")
            if words:
                caption_label(window, texts, name).pack(anchor="w")
            else:
                field = "answer" if self.value(boss, ("attacks", index, "answer"), attack.get("answer")) else "tell"
                full = column(texts)
                # pack_message keeps 4 px at the left, the name above has none.
                full.pack(fill="x")
                self.text(full, boss, ("attacks", index, field), attack.get(field), points=10, padding=1)
            activate_card(window, shell, button)
            shell.button, shell.signs, shell.words = button, (sign, answer), words
            row, place = divmod(index, columns)
            shell.grid(row=row, column=place, sticky="nsew", pady=(0, u(GAP)), padx=(u(GAP) if place else 0, 0))
            page.rows.append(shell)
        page.back = None
        if self.narrow:
            page.back = RoundPill(window, page, self.tr("Zurück", "Back"), self.back, art=("back", window.theme.text))
            page.back.pack(anchor="w")
