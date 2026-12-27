"""One attack of the boss guide large: the picture of its clip with a play button, the running clip, or its sign."""

from functools import partial
import logging
from pathlib import Path
from shutil import which
import subprocess
import tkinter as tk
import webbrowser

from poe2_atlas_looks import LookCanvas
from poe2_boss_icons import ATTACK_INK, boss_icon
from poe2_clip_player import ClipPreview
from poe2_gif import AnimatedGif
from poe2_hud_cards import HERO_RADIUS, clip_corners, cover_photo, rounded, unit
from poe2_overlay_theme_art import mix_color

CLIP_IMAGES = Path(__file__).resolve().parent / "web" / "images"
CLIP_SIZE = 480, 270  # the bundled GIFs
CLIP_STRETCH = 1.5


class RoundGif(AnimatedGif):
    """A clip with round corners in the colour of its ground."""

    def __init__(self, parent, path, *, corners, **options):
        self.corners = corners
        super().__init__(parent, path, **options)

    def _update_preview(self):
        super()._update_preview()
        rounded(self.preview, self.corners)


class RoundPreview(ClipPreview):
    def __init__(self, *args, corners):
        self.corners = corners
        super().__init__(*args)

    def _next(self):
        super()._next()
        rounded(self.image, self.corners)


def clip_still(executable, path):
    """A telling frame of an MP4 as PNG bytes, through FFmpeg."""
    result = subprocess.run(
        [executable, "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(path), "-an", "-sn", "-dn",
         "-vf", "thumbnail=120,scale=640:-2", "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "pipe:1"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode or not result.stdout:
        raise OSError("FFmpeg hat kein Bild geliefert.")
    return result.stdout


class Stage(tk.Frame):
    def __init__(self, view, parent, boss, attack, sign):
        super().__init__(parent, bg=parent.cget("bg"), width=1)
        self.view, self.window, self.boss, self.attack = view, view.window, boss, attack
        self.media = view.media(boss, attack)
        self.found = view.still(self.media, large=True)
        self.clip = self.ready = None
        self.poster = StagePoster(self, sign)
        self.poster.pack(fill="x")
        if view.playing:
            # The page was drawn anew while the clip ran, such as after a tick in the checklist.
            self.ready = self.after_idle(self.play)
        self.bind("<Destroy>", self._gone, add="+")

    def _gone(self, event):
        if event.widget is self and self.ready is not None:
            self.after_cancel(self.ready)
            self.ready = None

    def press(self):
        """The play button: runs the clip here, opens it in the browser, or loads it from the website."""
        kind = self.media and self.media[0]
        if kind == "download":
            self.download()
        elif kind == "mp4" and not which("ffmpeg"):
            self.browser()
        elif kind:
            self.play()

    def play(self):
        self.ready = None
        if self.clip is not None or not self.media or self.media[0] == "download":
            return
        window, (kind, path), ground = self.window, self.media, self.cget("bg")
        solid = "#%02x%02x%02x" % tuple(value // 257 for value in self.winfo_rgb(ground))
        corners = clip_corners(self, unit(window, HERO_RADIUS), solid)
        try:
            if kind == "gif":
                self.clip = RoundGif(self, path, corners=corners, background=ground, max_stretch=CLIP_STRETCH)
            elif executable := which("ffmpeg"):
                self.clip = RoundPreview(self, executable, path, min(1280, max(2, self.winfo_width())), ground,
                                         corners=corners)
                # The player ends with its first <Unmap>, for example when the HUD is folded away.
                self.clip.bind("<Unmap>", lambda _event: window.window.after_idle(
                    lambda: self.winfo_exists() and self.stop()), add="+")
            else:
                return
        except (OSError, ValueError, tk.TclError) as error:
            logging.warning("Boss-Clip %s konnte nicht geladen werden: %s", path, error)
            self.view.playing = False
            window.flash(self.view.tr("Clip konnte nicht geladen werden.", "Could not load the clip."))
            return
        self.view.playing = True
        self.poster.pack_forget()
        self.clip.invoke = self.stop
        self.clip.configure(cursor="hand2")
        self.clip.bind("<ButtonRelease-1>", lambda _event: self.stop(), add="+")
        self.clip.pack(fill="x")
        window._refit_route()
        window._schedule_targets()

    def stop(self):
        self.view.playing = False
        if self.clip is not None:
            clip, self.clip = self.clip, None
            clip.destroy()
            self.poster.pack(fill="x")
            self.window._refit_route()
            self.window._schedule_targets()

    def enlarge(self):
        kind, path = self.media
        if kind == "mp4":
            self.browser()
            return
        try:
            clip = AnimatedGif(self, path, background=self.cget("bg"))
        except (OSError, ValueError, tk.TclError) as error:
            logging.warning("Boss-Clip %s konnte nicht geladen werden: %s", path, error)
            return
        self.window.open_gif_viewer(clip, self.attack.get("name") or self.boss["name"])

    def browser(self):
        if not webbrowser.open(self.media[1].resolve().as_uri()):
            self.window.flash(self.view.tr("MP4 konnte nicht geöffnet werden.", "Could not open the MP4."))

    def download(self):
        app, tr = self.window.app, self.view.tr
        self.window.flash(tr("Clip wird geladen …", "Downloading clip …"))
        app.run_clip_job(lambda: app.boss_clips.download([self.media[1]]), lambda ok, _: self.window.flash(
            tr("Clip bereit", "Clip ready") if ok else tr("Download fehlgeschlagen", "Download failed")))


class StagePoster(LookCanvas):
    """What a Stage shows while no clip runs."""

    def __init__(self, stage, sign):
        window = stage.window
        super().__init__(stage, ground=stage.cget("bg"), px=window.layout.px, font=window.ui_font)
        self.stage, self.sign = stage, sign

    def render(self, width):
        stage, window, paint = self.stage, self.stage.window, self.paint
        u, theme, middle = partial(unit, window), window.theme, width / 2
        dark = mix_color(theme.panel, "#000000", .1)
        kind = stage.media and stage.media[0]
        if stage.found:
            photo, focus = stage.found
            # As large as the clip will run, so the page does not jump when it starts.
            shown = min(width, round(CLIP_SIZE[0] * CLIP_STRETCH))
            height, left = round(shown * CLIP_SIZE[1] / CLIP_SIZE[0]), (width - shown) / 2
            paint.image(cover_photo(self, photo, shown, height, radius=u(HERO_RADIUS), focus=focus), left, 0, "nw",
                        ("play",))
        else:
            height, left, shown = u(168), 0, width
            paint.box(0, 0, width, height, u(HERO_RADIUS), theme.field_color, tags=("play",))
            paint.image(boss_icon(self, self.sign, u(104), ATTACK_INK), middle, height / 2, tags=("play",))
        if kind:
            size, x, y = (u(74), middle, height / 2) if stage.found else (u(46), left + shown - u(35), height - u(35))
            paint.disc(x, y, size, dark, over=theme.panel, tags=("play",))
            if kind == "download":
                paint.image(boss_icon(self, "download", size * .52, theme.text), x, y, tags=("play",))
            else:
                reach = size * .2
                self.create_polygon(x - reach * .75, y - reach, x - reach * .75, y + reach, x + reach * 1.1, y,
                                    fill=theme.text, outline=theme.text, width=max(1, reach / 6), joinstyle="round",
                                    tags=("play",))
            self.click("play", stage.press)
            if stage.found:
                size, x, y = u(38), left + shown - u(29), u(29)
                paint.disc(x, y, size, dark, over=theme.panel, tags=("expand",))
                paint.image(boss_icon(self, "external" if kind == "mp4" else "expand", size * .5, theme.text), x, y,
                            tags=("expand",))
                self.click("expand", stage.enlarge)
        if phase := stage.view.phase(stage.attack):
            font = window.ui_font(10, "bold")
            tall, wide = font.metrics("linespace") + 2 * u(5), font.measure(phase) + 2 * u(12)
            paint.box(left + u(12), u(12), left + u(12) + wide, u(12) + tall, tall // 2, dark, over=theme.panel)
            self.create_text(left + u(12) + wide / 2, u(12) + tall / 2, text=phase, font=font, fill=theme.text)
        return height
