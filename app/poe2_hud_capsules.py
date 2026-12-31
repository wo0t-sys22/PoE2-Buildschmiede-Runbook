"""Level and speedrun clock of the HUD as two round capsules of their own (Fabi, 30.12.2026: "A2 mit A3").

The level capsule says in plain words how much experience the area gives, with a small scale: the green part is the
good range, the dot the player's level. The clock starts and pauses at its round button, a click on the time opens the
timer window. Pointing at a capsule opens a card with a button that hides just this one: both show from the start, so
switching one off has to be as easy as reading it."""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont

import server
from poe2_language import display_label
from poe2_overlay_base import HUD_COLLAPSED_RED, QUEST, SUCCESS
from poe2_overlay_controls import RoundButton
from poe2_overlay_theme_art import mix_color, status_color
from poe2_hud_icons import hud_icon
from poe2_round_art import PILL_RADIUS, disc, disc_icon, draw_box, smooth_edges

SEVERITY = {"green": SUCCESS, "amber": QUEST, "red": HUD_COLLAPSED_RED}
SCALE_MARGIN = 6  # levels the scale shows on each side of the good range
SCALE_WIDTH, SCALE_LEAST = 61, 34  # logical pixels
CARD_WIDTH = 252
# "Level" is the word of the English client, "Stufe" that of the German one.
LEVEL = ("Stufe", "Level", "Level")
AGAIN = ("Wieder an unter Optionen → Bosse und Level", "Wieder an unter Optionen → Bosse und Level",
         "Back on under Settings → Bosses and level")
HIDE = ("Ausblenden", "Ausblenden", "Hide")
CLOCK_TITLE = ("Speedrun-Timer", "Speedrun-Timer", "Speedrun timer")  # as the options call it
CLOCK_LINES = (
    (("Runder Knopf:", "Runder Knopf:", "Round button:"), ("Start und Pause", "Start und Pause", "start and pause")),
    (("Klick auf die Zeit:", "Klick auf die Zeit:", "Click the time:"),
     ("Timer-Fenster mit deinen Zwischenzeiten", "Timer-Fenster mit deinen Zwischenzeiten",
      "timer window with your splits")),
)


def clock_text(seconds):
    """0:45, 12:07, 1:23:45: no leading zeros that nobody needs to read."""
    hours, rest = divmod(max(0, int(seconds or 0)), 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def widest_time(text, font):
    """The time in the widest digits of the font: those of Fontin and Constantia differ, and the capsule would change
    its width every second."""
    digit = max("0123456789", key=font.measure)
    return "".join(digit if sign.isdigit() else sign for sign in text)


def xp_text(check, language):
    share = check["xpMultiplier"]
    if share == 1:
        return display_label(("Volle XP", "Volle XP", "Full XP"), language)
    # A loss never reads as 100 %.
    percent = max(1, min(99, round(share * 100)))
    return f"{percent}% XP" if language == "en" else f"{percent} % XP"


def level_text(level, language):
    return f"{display_label(LEVEL, language)} {level if level is not None else '?'}"


def level_words(check, compare, language):
    """(title, text) of the level's card in whole sentences."""
    def say(*texts):
        return display_label(texts, language)

    level, area = check.get("characterLevel"), check.get("areaLevel")
    if level is None:
        return (say("Deine Stufe ist noch nicht bekannt", "Dein Level ist noch nicht bekannt",
                    "Your level is not known yet"),
                say("Das Runbook liest sie beim nächsten Stufenaufstieg aus dem Spiel-Log. Unter Optionen → Bosse und "
                    "Level trägst du sie auch von Hand ein.",
                    "Das Runbook liest es beim nächsten Level-up aus dem Spiel-Log. Unter Optionen → Bosse und Level "
                    "trägst du es auch von Hand ein.",
                    "The Runbook reads it from the game log at your next level-up. You can also enter it by hand under "
                    "Settings → Bosses and level."))
    own = say("Deine Stufe", "Dein Level", "Your level")
    if not compare:
        return own, say(f"Du bist Stufe {level}. In den Gebieten der Kampagne siehst du hier, ob das passt und wie viel "
                        "Erfahrung du bekommst.",
                        f"Du bist Level {level}. In den Gebieten der Kampagne siehst du hier, ob das passt und wie viel "
                        "Erfahrung du bekommst.",
                        f"You are level {level}. In campaign areas you see here whether that fits and how much "
                        "experience you get.")
    if not check.get("severity"):
        return own, say(f"Du bist Stufe {level}. Wie stark die Gegner hier sind, ist noch nicht bekannt.",
                        f"Du bist Level {level}. Wie stark die Gegner hier sind, ist noch nicht bekannt.",
                        f"You are level {level}. How strong the enemies are here is not known yet.")
    start = say(f"Du bist Stufe {level}, die Gegner hier sind Stufe {area}.",
                f"Du bist Level {level}, die Gegner hier sind Stufe {area}.",
                f"You are level {level}, the enemies here are level {area}.")
    if check["severity"] == "green":
        return (say("Deine Stufe passt zum Gebiet", "Dein Level passt zum Gebiet", "Your level fits this area"),
                f"{start} " + say("Du bekommst volle Erfahrung.", "Du bekommst volle Erfahrung.",
                                  "You get full experience."))
    low, _ = server.full_xp_levels(area)
    under, slight = check["status"] == "under", check["severity"] == "amber"
    title = {
        (True, True): ("Etwas zu niedrig für dieses Gebiet",) * 2 + ("Slightly too low for this area",),
        (True, False): ("Zu niedrig für dieses Gebiet",) * 2 + ("Too low for this area",),
        (False, True): ("Etwas zu hoch für dieses Gebiet",) * 2 + ("Slightly too high for this area",),
        (False, False): ("Zu hoch für dieses Gebiet",) * 2 + ("Too high for this area",),
    }[under, slight]
    share = xp_text(check, language).removesuffix(" XP")
    loss = say(f"Du bekommst nur {share} Erfahrung.", f"Du bekommst nur {share} Erfahrung.",
               f"You only get {share} of the experience.")
    way = say(f"Ab Stufe {low} ist es wieder die volle.", f"Ab Level {low} ist es wieder die volle.",
              f"From level {low} on it is full again.") if under else say(
        "In den nächsten Gebieten wird es wieder mehr.", "In den nächsten Gebieten wird es wieder mehr.",
        "It gets more again in the next areas.")
    return say(*title), f"{start} {loss} {way}"


def draw_scale(canvas, x, middle, width, bar, dot, check, theme, fill):
    """The levels around the area: the green part gives full experience, the dot is the player. Returns its pictures."""
    low, high = server.full_xp_levels(check["areaLevel"])
    first, last = max(1, low - SCALE_MARGIN), high + SCALE_MARGIN

    def place(level):
        return x + dot / 2 + (width - dot) * (min(max(level, first), last) - first) / (last - first)

    good, own = (status_color(theme, SEVERITY[name]) for name in ("green", check["severity"]))
    top = round(middle - bar / 2)
    with smooth_edges():
        images = draw_box(canvas, x, top, x + width, top + bar, bar / 2, mix_color(fill, theme.text, .13))
        start = x if low <= first else place(low)
        images += draw_box(canvas, start, top, place(high), top + bar, bar / 2, mix_color(fill, good, .55))
        gap = max(2, round(dot / 5))
        for size, colour in ((dot + 2 * gap, fill), (dot, own)):
            images.append(disc(canvas, size, colour))
            canvas.create_image(round(place(check["characterLevel"]) - size / 2), round(middle - size / 2),
                                image=images[-1], anchor="nw")
    return images


class Capsule(tk.Canvas):
    """A round pill on the HUD's ground. It draws itself again only when something on it changed."""

    def __init__(self, parent):
        super().__init__(parent, bd=0, highlightthickness=0, width=1, height=1, takefocus=False)
        self.look = None
        self.text = ""  # what one reads on it, also for the tests
        self.images = []

    def _draw(self, look, width, height, ground, fill):
        self.look = look
        self.delete("all")
        self.configure(bg=ground, width=width, height=height)
        self.images = draw_box(self, 0, 0, width, height, height / 2, fill)

    @staticmethod
    def height_for(font, px):
        return font.metrics("linespace") + 2 * px(3)


def capsule_fill(theme, ground):
    """The grey of the cards, or that of the buttons where the capsule lies on a card."""
    return theme.button_color if ground == theme.control else theme.control


class LevelCapsule(Capsule):
    def show(self, check, compare, *, theme, language, font, px, ground, width):
        """Fills at most width pixels: the scale gives way first, then the level's number; the experience stays."""
        level = check.get("characterLevel")
        rated = compare and bool(check.get("severity"))
        words = [level_text(level, language)]
        if rated:
            words.append(xp_text(check, language))
        look = (tuple(words), level, check.get("areaLevel"), check.get("severity"), rated, theme, language, str(font),
                font.metrics("linespace"), ground, width)
        if look == self.look:
            return
        pad, gap, scale = px(10), px(7), 0
        needed = 2 * pad + sum(map(font.measure, words)) + gap * (len(words) - 1)
        if rated:
            room = min(px(SCALE_WIDTH), width - needed - gap)
            if room >= px(SCALE_LEAST):
                scale = room
            elif needed > width:
                words = words[1:]
        needed = 2 * pad + sum(map(font.measure, words)) + gap * (len(words) - 1 + bool(scale)) + scale
        height, fill = self.height_for(font, px), capsule_fill(theme, ground)
        self._draw(look, needed, height, ground, fill)
        self.text = " · ".join(words)
        x, middle = pad, height / 2
        for index, word in enumerate(words):
            # Without the scale the colour of the experience says what its dot would.
            told = rated and not scale and word is words[-1]
            colour = status_color(theme, SEVERITY[check["severity"]]) if told else theme.text
            self.create_text(x, middle, text=word, font=font, fill=colour, anchor="w")
            x += font.measure(word) + gap
            if scale and not index:
                self.images += draw_scale(self, x, middle, scale, max(3, px(4.5)), px(10), check, theme, fill)
                x += scale + gap


class TimeCapsule(Capsule):
    """A time to read, such as that of a boss fight. Clicks on it go to the game."""

    button = False

    def __init__(self, parent):
        super().__init__(parent)
        self.running, self.split = False, 0

    def show(self, text, running, *, theme, font, px, ground):
        """Whether its size changed."""
        self.text = text  # also where it looks the same: the vertical HUD empties it to hide the clock
        look = text, running, theme, str(font), font.metrics("linespace"), ground
        if look == self.look:
            return False
        before = int(self.cget("width")), int(self.cget("height"))
        self.running, self.font = running, font
        height, fill = self.height_for(font, px), capsule_fill(theme, ground)
        button = height - 2 * px(3) if self.button else 0
        x = px(3) + button + px(6) if button else px(10)
        width = x + font.measure(widest_time(text, font)) + px(10)
        self._draw(look, width, height, ground, fill)
        if button:
            with smooth_edges():
                self.images.append(disc_icon(self, button, glyph="pause" if running else "play", color=theme.text,
                                             ground=mix_color(fill, theme.text, .12)))
            self.create_image(px(3), px(3), image=self.images[-1], anchor="nw")
        self.split = x - px(3)
        self.create_text(x, height / 2, text=text, font=font, anchor="w",
                         fill=theme.text if running else mix_color(fill, theme.text, .6))
        return before != (width, height)


class ClockCapsule(TimeCapsule):
    """The speedrun timer: its round button starts and pauses it, a click on the time opens its window."""

    button = True

    def __init__(self, parent, *, toggle, details):
        super().__init__(parent)
        self.toggle, self.details, self.pressed = toggle, details, None
        self.configure(cursor="hand2")
        self.bind("<ButtonPress-1>", lambda event: self.overlay_pointer("press", event))
        self.bind("<ButtonRelease-1>", lambda event: self.overlay_pointer("release", event))

    def rest(self):
        """Only to look at, in the preview of the welcome."""
        self.toggle = self.details = lambda: None
        self.configure(cursor="arrow")

    def _part(self, event):
        x, y = event.x_root - self.winfo_rootx(), event.y_root - self.winfo_rooty()
        if not (0 <= x < self.winfo_width() and 0 <= y < self.winfo_height()):
            return None
        return self.toggle if x < self.split else self.details

    def overlay_pointer(self, phase, event):
        """Clicks of the game's click window and of Tk alike: the round button or the time, whichever was pressed."""
        if phase == "press":
            self.pressed = self._part(event)
        elif phase == "release":
            pressed, self.pressed = self.pressed, None
            if pressed is not None and pressed == self._part(event):
                pressed()


class CapsuleCard:
    """What a capsule means, and the button that hides it (poe2_term_tooltip shows it below the capsule)."""

    clickable = True

    def __init__(self, guide, kind, widget):
        self.guide, self.kind, self.widget = guide, kind, widget
        self.align = "right" if kind == "timer" else "left"
        check = guide.app.state.get("levelCheck", {}) if kind == "level" else {}
        self.check, self.compare = check, guide._can_compare_level(check)
        self.identity = ("hud-capsule", kind, check.get("characterLevel"), check.get("areaLevel"),
                         guide.display_language, guide.app.theme_name)

    def hide(self):
        app = self.guide.app
        app.term_tips.hide()
        (app.set_timer if self.kind == "timer" else app.set_level_visible)(False)

    def build_card(self, window, px, family):
        theme, language = self.guide.theme, self.guide.display_language
        fill = mix_color(theme.control, theme.text, .07)
        muted, width = mix_color(fill, theme.text, .62), px(CARD_WIDTH)
        window.configure(bg=fill, padx=0, pady=0)
        card = tk.Frame(window, bg=fill, padx=px(12), pady=px(10))
        card.columnconfigure(0, weight=1, minsize=width)

        def label(parent, text, size=10, *, colour=theme.text, weight="normal", wrap=width):
            return tk.Label(parent, text=text, bg=fill, fg=colour, font=(family, size, weight), bd=0, padx=0, pady=0,
                            justify="left", anchor="w", wraplength=wrap)

        if self.kind == "timer":
            label(card, display_label(CLOCK_TITLE, language), 11, weight="bold").grid(sticky="w", pady=(0, px(2)))
            for lead, text in CLOCK_LINES:
                row = tk.Frame(card, bg=fill)
                row.grid(sticky="w")
                first = label(row, display_label(lead, language), weight="bold")
                first.pack(side="left", anchor="n", padx=(0, px(4)))
                label(row, display_label(text, language), wrap=width - first.winfo_reqwidth() - px(4)).pack(side="left")
        else:
            self._level(card, label, px, family, theme, language, fill, muted, width)
        foot = tk.Frame(card, bg=fill)
        foot.grid(sticky="ew", pady=(px(10), 0))
        foot.columnconfigure(0, weight=1)
        icon = hud_icon(foot, "eye_off", px(13), theme.text)
        grey = mix_color(fill, theme.text, .1)
        self.button = button = RoundButton(
            foot, radius=px(PILL_RADIUS), smooth=True, text=" " + display_label(HIDE, language), image=icon,
            compound="left", command=self.hide, bg=grey, fg=theme.text, activebackground=mix_color(fill, theme.text, .18),
            activeforeground=theme.text, bd=0, highlightthickness=0, relief="flat", cursor="hand2", takefocus=False,
            font=(family, 9, "bold"), padx=px(10), pady=px(4))
        button.icon = icon
        button.grid(row=0, column=1, sticky="e")
        label(foot, display_label(AGAIN, language), 8, colour=muted,
              wrap=width - button.winfo_reqwidth() - px(10)).grid(row=0, column=0, sticky="w")
        return card

    def _level(self, card, label, px, family, theme, language, fill, muted, width):
        check = self.check
        rated = self.compare and check.get("severity") and check.get("characterLevel") is not None
        title, text = level_words(check, self.compare, language)
        label(card, title, 11, weight="bold",
              colour=status_color(theme, SEVERITY[check["severity"]]) if rated else theme.text).grid(
            sticky="w", pady=(0, px(2)))
        label(card, text).grid(sticky="w")
        if not rated:
            return
        small = tkfont.Font(root=card, font=(family, 8))
        row = px(18)
        scale = tk.Canvas(card, bg=fill, bd=0, highlightthickness=0, width=width,
                          height=row + small.metrics("linespace"))
        scale.grid(sticky="w", pady=(px(8), 0))
        scale.images = draw_scale(scale, 0, px(8), width, px(6), px(13), check, theme, fill)
        low, high = server.full_xp_levels(check["areaLevel"])
        range_text = display_label((f"Stufe {low} bis {high}: volle XP", f"Level {low} bis {high}: volle XP",
                                    f"Level {low} to {high}: full XP"), language)
        words = [(width, "ne", ("zu hoch", "zu hoch", "too high"))]
        if low > 1:
            words.append((0, "nw", ("zu niedrig", "zu niedrig", "too low")))
        for x, anchor, texts in words:
            scale.create_text(x, row, text=display_label(texts, language), font=small, fill=muted, anchor=anchor)
        scale.create_text(width / 2, row, text=range_text, font=small, fill=muted, anchor="n")
        scale.small = small
