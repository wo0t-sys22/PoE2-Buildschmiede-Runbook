"""Persistent window geometry and per-monitor typography."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from tkinter import TclError
from tkinter import font as tkfont
from poe2_files import replace_file
from poe2_round_art import hold_font
from plattform import frame_origin, place_window


HUD_SIZE = (432, 368)
HUD_MIN_SIZE = (340, 275)
# How often enforce_width puts a HUD back to its width that came out narrower than its smallest width, until the
# next time it has that width again.
NARROW_REPAIR_LIMIT = 3
VERTICAL_HUD_MIN_HEIGHT = 54
# Share of the monitor height a compact vertical HUD page may cover, header included.
VERTICAL_COMPACT_SHARE = .28
SECOND_MONITOR_DEFAULT_SIZE = (680, 520)
SECOND_MONITOR_CONTENT_SCALE = 1.15
# A large window there is read from further away: larger words and pictures, and the page keeps to a column in the
# middle instead of lines across the whole screen (Fabi, 23.12.2026).
SECOND_MONITOR_LARGE = 1050  # the width it begins at
LARGE_CONTENT_SCALE = 1.35
PAGE_WIDTH = 760
# Text and icons a size closer to the game's own (Dom and Fabi, 18.12.2026: hard to read before). The user's HUD
# scale still applies on top; spacing in px stays, so the bigger text fills the tiles instead of spreading them.
TEXT_BOOST = 1.15
# The writing alone, beside the zoom of everything (Fabi, 24.12.2026): the range of the options in per cent.
TEXT_SIZE_PREF, TEXT_SIZES = "text_size", (80, 130)
ICON_BOOST = 1.4
ABSOLUTE_WINDOW_GEOMETRY = re.compile(r"\d+x\d+\+(-?\d+)\+(-?\d+)")


def text_size(prefs):
    """The size of the writing the player chose, in per cent of what fits the zoom."""
    value = (prefs or {}).get(TEXT_SIZE_PREF)
    return min(TEXT_SIZES[1], max(TEXT_SIZES[0], value)) if type(value) is int else 100


def text_share(app):
    """That size as a factor, for a window outside the HUD; 1 without a Runbook."""
    return text_size(getattr(app, "prefs", None)) / 100


class OverlayLayout:
    # The writing alone in per cent; the HUD takes it from the options.
    text_size = 100

    def __init__(self, window, directory: Path, native=None, *, second_monitor=False, top_bar_edge="top"):
        self.window = window
        self.path = directory / "poe2_overlay_window.json"
        self.native = native
        self.fonts = {}
        self.gesture = None
        self.extra_height = lambda: 0  # pixels the HUD may be taller than height_limit
        self.scale = 100
        self.detailed_zoom_initialized = False
        self.dpi = 96
        self.x, self.y = 26, 26
        self.width, self.height = HUD_SIZE
        self.has_geometry = False
        self.collapsed_height = None
        # True once Tk sized the HUD on its own (see enforce_width): from then on Tk gets each size, too.
        self.tk_size_pinned = False
        self._narrow_repairs = 0
        self._standard_geometry = None
        self._top_bar_sizes = {}
        self._top_bar_position = None
        self._bottom_bar_position = None
        self.top_bar_edge = "bottom" if top_bar_edge == "bottom" else "top"
        self.top_bar_content_height = 0
        self.second_monitor = second_monitor
        self.unrestricted_preview = False
        self._classic_geometry = None
        self._desktop_geometry = None
        # Called with the new height when the bottom edge HUD resizes; keeps content resting on that edge in place.
        self.edge_follower = None
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                for key in ("x", "y", "width", "height", "scale"):
                    if type(saved.get(key)) is int:
                        setattr(self, key, saved[key])
                self.detailed_zoom_initialized = saved.get("detailed_zoom_initialized") is True
                self.has_geometry = all(type(saved.get(key)) is int for key in ("x", "y", "width", "height"))
                for dimension in ("width", "height"):
                    value = saved.get(f"top_bar_{dimension}")
                    if type(value) in (int, float) and 0 < value < 10000:
                        self._top_bar_sizes[dimension] = value
                x, y = saved.get("top_bar_x"), saved.get("top_bar_y")
                if type(x) is int and type(y) is int:
                    self._top_bar_position = x, y
                x, bottom = saved.get("bottom_bar_x"), saved.get("bottom_bar_bottom")
                if type(x) is int and type(bottom) is int:
                    self._bottom_bar_position = x, bottom
                desktop = tuple(saved.get(f"second_monitor_{key}") for key in ("x", "y", "width", "height"))
                if all(type(value) is int for value in desktop) and min(desktop[2:]) > 0:
                    self._desktop_geometry = desktop
                elif type(desktop[2]) is int and desktop[2] > 0:
                    # Older profiles saved only the independent desktop width.
                    self._desktop_geometry = self.x, self.y, desktop[2], self.height
        except (OSError, ValueError):
            pass
        self.scale = min(160, max(80, self.scale))
        if second_monitor:
            self._classic_geometry = self.x, self.y, self.width, self.height
            self.x, self.y, self.width, self.height = self._desktop_start_geometry()
        self._drawn_scale = self.content_scale

    def px(self, length):
        return max(1, round(length * self.dpi / 96))

    @property
    def content_scale(self):
        if not self.second_monitor:
            return 1.0
        return LARGE_CONTENT_SCALE if self.width >= self.px(SECOND_MONITOR_LARGE) else SECOND_MONITOR_CONTENT_SCALE

    def page_inset(self, width):
        """The room left of the page and right of it in a window `width` wide."""
        return max(0, (width - self.content_px(PAGE_WIDTH)) // 2) if self.second_monitor else 0

    def content_px(self, length):
        return self.px(length * self.content_scale)

    def font(self, family, points, weight="normal", underline=False):
        key = (family, points, weight) if not underline else (family, points, weight, True)
        if key not in self.fonts:
            self.fonts[key] = hold_font(self.window, tkfont.Font(
                root=self.window, family=family, size=self._font_pixels(points), weight=weight,
                underline=underline,
            ))
        return self.fonts[key]

    def _font_pixels(self, points):
        # The vertical icon bars keep their compact rows of fixed height: the larger text is for the HUD pages.
        boost = 1 if self.top_bar else TEXT_BOOST
        return -max(8, round(points * boost * self.dpi / 72 * self.text_scale / 100 * self.content_scale))

    @property
    def text_scale(self):
        """The zoom of the writing: that of the HUD and the size of the writing alone."""
        return self.scale * self.text_size / 100

    def set_text_size(self, value):
        """True where the writing changed its size."""
        if value == self.text_size:
            return False
        self.text_size = value
        self._resize_fonts()
        return True

    def sync_dpi(self):
        dpi = self.native.dpi_for_window(self.native.hwnd(self.window)) if self.native else 0
        if not dpi:
            dpi = round(self.window.winfo_fpixels("1i"))
        if dpi <= 0 or dpi == self.dpi:
            return False
        self.dpi = dpi
        self._resize_fonts()
        return True

    def sync_content_scale(self):
        """True when the window grew or shrank past SECOND_MONITOR_LARGE: words and pictures change their size."""
        if self.content_scale == self._drawn_scale:
            return False
        self._resize_fonts()
        return True

    def _resize_fonts(self):
        self._drawn_scale = self.content_scale
        for (_, points, *_), font in self.fonts.items():
            font.configure(size=self._font_pixels(points))

    def restore(self):
        self.window.update_idletasks()
        if self.has_geometry or self.second_monitor and self._desktop_geometry is not None:
            self.place(self.x, self.y, self.width, self.height)
            self.sync_dpi()
            return

        self.sync_dpi()
        point = self.native.pointer() if self.native else None
        work = self.native.work_area(point=point or (0, 0)) if self.native else None
        left, top, right, bottom = work or self._screen()
        width, height = HUD_SIZE
        for _ in range(2):
            desired_width = self.width if self.second_monitor else self.px(width)
            desired_height = self.height if self.second_monitor else self.px(height)
            w = min(desired_width, self._width_limit(left, right, bottom - top))
            h = min(desired_height, round((bottom - top) * .63))
            x, y = (left + right - w) // 2, (top + bottom - h) // 2
            self.place(x, y, w, h)
            if not self.sync_dpi():
                break
        self.has_geometry = True

    @property
    def top_bar(self):
        return self._standard_geometry is not None

    def set_standard_width(self, width):
        if self.top_bar:
            x, y, _, height = self._standard_geometry
            self._standard_geometry = x, y, width, height
        else:
            self.place(self.x, self.y, width, self.height,
                       monitor_geometry=(self.x, self.y, self.width, self.height))
        self.save()

    def set_second_monitor(self, enabled):
        if enabled == self.second_monitor:
            return
        if enabled:
            if self.top_bar:
                self.set_top_bar(False, 0)
            else:
                self.finish()
            normal_height = self.expanded_height if self.collapsed_height is not None else self.height
            self._classic_geometry = self.x, self.y, self.width, normal_height
            bounds = self._desktop_start_geometry()
        else:
            self.capture_desktop_geometry()
            bounds = self._classic_geometry
            self._classic_geometry = None
        self.second_monitor = enabled
        self._resize_fonts()
        self.collapsed_height = None
        if self.has_geometry:
            self.place(*bounds)
        else:
            self.x, self.y, self.width, self.height = bounds
        self.sync_content_scale()

    def _desktop_start_geometry(self):
        if self._desktop_geometry is not None:
            return self._desktop_geometry
        width, height = (self.px(dimension) for dimension in SECOND_MONITOR_DEFAULT_SIZE)
        return self.x, self.y, max(width, self.width), max(height, self.height)

    def capture_desktop_geometry(self):
        """Record normal window bounds from the window manager without re-placing it."""
        if not self.second_monitor or not self.window.winfo_ismapped() or self._desktop_window_not_normal():
            return False
        width, height = self.window.winfo_width(), self.window.winfo_height()
        if min(width, height) <= 1:
            return False
        # X11 winfo_x/y can include the client offset inside the WM's frame. KWin under Wayland frames the
        # window without reparenting it, so Tk reports it below the title bar; frame_origin knows the frame.
        position = ABSOLUTE_WINDOW_GEOMETRY.fullmatch(self.window.wm_geometry())
        x, y = frame_origin(self.window) or (map(int, position.groups()) if position else
                                             (self.window.winfo_x(), self.window.winfo_y()))
        bounds = x, y, width, height
        if bounds == self._desktop_geometry:
            return False
        self._desktop_geometry = bounds
        self.x, self.y, self.width, self.height = bounds
        return True

    def _desktop_window_not_normal(self):
        if self.window.state() != "normal":
            return True
        try:
            # X11 window managers report maximized windows as normal in wm state.
            return bool(self.window.attributes("-zoomed"))
        except TclError:
            return False

    def standard_width_limits(self):
        x, y, width, height = self._standard_geometry or (self.x, self.y, self.width, self.height)
        left, top, right, bottom = self._work_area(x, y, width, height)
        maximum = self._width_limit(left, right, bottom - top)
        minimum = min(width, self.px(HUD_MIN_SIZE[0] * self.scale / 100), maximum)
        return minimum, maximum, min(width, maximum)

    def reset_second_monitor_geometry(self):
        self._desktop_geometry = None

    def _top_bar_work_area(self):
        x, y, width, height = self._standard_geometry or (self.x, self.y, self.width, self.height)
        if self.top_bar_edge == "bottom" and self._bottom_bar_position is not None:
            x, bottom = self._bottom_bar_position
            width = self.width if self.top_bar else width
            y, height = bottom - 1, 1
        elif self.top_bar_edge == "top" and self._top_bar_position is not None:
            x, y = self._top_bar_position
            if self.top_bar:
                width, height = self.width, self.height
        rect = (x, y, x + width, y + height)
        return (self.native.work_area(rect=rect) if self.native else None) or self._screen()

    def _top_bar_minimum_height(self, work):
        return min(work[3] - work[1], max(self.px(VERTICAL_HUD_MIN_HEIGHT), self.top_bar_content_height))

    def _bottom_bar_anchor(self, work):
        _, top, _, bottom = work
        preferred = self._bottom_bar_position[1] if self._bottom_bar_position is not None else bottom
        return min(bottom, max(top + self._top_bar_minimum_height(work), preferred))

    def top_bar_available_height(self):
        work = self._top_bar_work_area()
        if self.top_bar_edge == "bottom":
            return self._bottom_bar_anchor(work) - work[1]
        return max(1, work[3] - self.y)

    def _top_bar_dimensions(self, work):
        left, top, right, bottom = work
        width, height = right - left, bottom - top
        width_min = min(width, self.px(510))
        width_max = max(width_min, round(width * .90))
        width_default = min(round(width * .54), self.px(1120))
        height_min = self._top_bar_minimum_height(work)
        height_max = min(height, max(height_min, self.px(320), round(height * .35)))
        preferred_width = self.px(self._top_bar_sizes["width"]) if "width" in self._top_bar_sizes else width_default
        preferred_height = self.px(self._top_bar_sizes["height"]) if "height" in self._top_bar_sizes else height_min
        if self.top_bar_edge == "bottom":
            height_max = min(height_max, self._bottom_bar_anchor(work) - top)
        elif self._top_bar_position is not None:
            top_bar_y = max(top, self._top_bar_position[1])
            height_max = min(height_max, max(height_min, bottom - top_bar_y))
        return {
            "width": (width_min, width_max, min(width_max, max(width_min, preferred_width))),
            "height": (height_min, height_max, min(height_max, max(height_min, preferred_height))),
        }

    def top_bar_dimensions(self):
        return self._top_bar_dimensions(self._top_bar_work_area())

    @property
    def top_bar_height(self):
        return self.top_bar_dimensions()["height"][2]

    def set_top_bar_size(self, dimension, pixels):
        low, high, _ = self.top_bar_dimensions()[dimension]
        self._top_bar_sizes[dimension] = round(min(high, max(low, pixels)) * 96 / self.dpi, 2)
        if self.top_bar:
            self.place(self.x, self.y, self.width, self.height)
        self.save()

    def reset_top_bar_geometry(self):
        self._top_bar_sizes.clear()
        self._top_bar_position = None
        self._bottom_bar_position = None
        self.top_bar_content_height = 0

    def set_top_bar_edge(self, edge):
        if edge not in ("top", "bottom") or edge == self.top_bar_edge:
            return
        self.finish()
        if self.top_bar:
            _, top, _, bottom = self._top_bar_work_area()
            if edge == "bottom" and self._bottom_bar_position is None:
                self._bottom_bar_position = self.x, bottom
            elif edge == "top" and self._top_bar_position is None:
                self._top_bar_position = self.x, top
        self.top_bar_edge = edge
        if self.top_bar:
            self.place(self.x, self.y, self.width, self.height)

    def set_top_bar(self, enabled, height):
        if self.second_monitor:
            return
        if enabled == self.top_bar:
            return
        self.finish()
        if enabled:
            standard_height = self.expanded_height if self.collapsed_height is not None else self.height
            self._standard_geometry = self.x, self.y, self.width, standard_height
            self.place(self.x, self.y, self.width, height)
        else:
            standard = self._standard_geometry
            self._standard_geometry = None
            self.expanded_height = standard[3]
            self.place(*standard)
        self._resize_fonts()

    def _screen(self):
        return 0, 0, self.window.winfo_screenwidth(), self.window.winfo_screenheight()

    def _work_area(self, x, y, width, height):
        rect = (x, y, x + max(1, width), y + max(1, height))
        work = (self.native.work_area(rect=rect) if self.native else None) or self._screen()
        display = self.native.work_area(rect=rect, full_monitor=True) if self.native else None
        # Allow the HUD to meet the physical left edge even with a docked taskbar.
        return (display[0], *work[1:]) if display and not (self.second_monitor or self.unrestricted_preview) else work

    def _width_limit(self, left, right, work_height):
        available = max(1, right - left)
        if self.second_monitor or self.unrestricted_preview:
            return available
        preferred_limit = available // (2 if work_height > available else 5)
        # Leave room to resize even when DPI and zoom raise the minimum width.
        minimum = self.px(HUD_MIN_SIZE[0] * self.scale / 100)
        return min(available, max(preferred_limit, minimum + self.px(160)))

    def height_limit(self, rect):
        if self.second_monitor:
            left, top, right, bottom = rect
            _, work_top, _, work_bottom = self._work_area(left, top, right - left, bottom - top)
            return max(1, work_bottom - work_top)
        display = self.native.work_area(rect=rect, full_monitor=True) if self.native else None
        _, top, _, bottom = display or self._screen()
        return max(1, round((bottom - top) * 1500 / 2160))

    def compact_height_limit(self, rect):
        """Height of a compact vertical HUD page, a share of the monitor it sits on."""
        display = self.native.work_area(rect=rect, full_monitor=True) if self.native else None
        _, top, _, bottom = display or self._screen()
        return max(1, round((bottom - top) * VERTICAL_COMPACT_SHARE))

    def place(self, x, y, width, height, *, monitor_geometry=None):
        if self.second_monitor:
            if self.window.winfo_ismapped() and self._desktop_window_not_normal():
                return
            left, top, right, bottom = self._work_area(x, y, width, height)
            self.width = min(max(width, self.px(HUD_MIN_SIZE[0])), right - left)
            self.height = min(max(height, self.px(HUD_MIN_SIZE[1])), bottom - top)
            self.x = min(max(x, left), right - self.width)
            self.y = min(max(y, top), bottom - self.height)
            self._desktop_geometry = self.x, self.y, self.width, self.height
            # An initial "+" makes signed coordinates absolute rather than right/bottom-relative.
            place_window(self.window, self.x, self.y, self.width, self.height)
            return
        if self.top_bar:
            work = self._top_bar_work_area()
            left, top, right, bottom = work
            dimensions = self._top_bar_dimensions(work)
            self.width = dimensions["width"][2]
            preferred_height = self.collapsed_height or max(height, dimensions["height"][2])
            center = (left + right - self.width) // 2
            if self.top_bar_edge == "bottom":
                anchor = self._bottom_bar_anchor(work)
                self.height = min(max(1, preferred_height), anchor - top)
                x = self._bottom_bar_position[0] if self._bottom_bar_position is not None else center
                self.y = anchor - self.height
            else:
                self.height = min(max(1, preferred_height), bottom - top)
                x, y = self._top_bar_position or (center, top)
                self.y = min(max(y, top), bottom - self.height)
            self.x = min(max(x, left), right - self.width)
            self._apply_geometry()
            return
        # A proposed resize can overlap the next monitor more than the current one.
        monitor_x, monitor_y, monitor_width, monitor_height = monitor_geometry or (x, y, width, height)
        left, top, right, bottom = self._work_area(monitor_x, monitor_y, monitor_width, monitor_height)
        min_width, min_height = HUD_MIN_SIZE
        self.width = min(max(width, self.px(min_width * self.scale / 100)),
                         self._width_limit(left, right, bottom - top))
        monitor_rect = (monitor_x, monitor_y, monitor_x + monitor_width, monitor_y + monitor_height)
        self.height = min(max(height, self.px(min_height * self.scale / 100)), bottom - top,
                          self.height_limit(monitor_rect) + self.extra_height())
        if self.collapsed_height is not None:
            self.height = min(self.collapsed_height, bottom - top)
        self.x = min(max(x, left), right - self.width)
        self.y = min(max(y, top), bottom - self.height)
        self._apply_geometry()

    def _apply_geometry(self):
        if self.native:
            follow = self.edge_follower if self.top_bar and self.top_bar_edge == "bottom" else None
            # Windows keeps a resized window's pixels at its top edge. Move the content first when the
            # window shrinks and afterwards when it grows, so it never leaves the bottom edge.
            shrinking = follow is not None and self.height < self.window.winfo_height()
            if shrinking:
                follow(self.height)
            self.native.place(self.native.hwnd(self.window), self.x, self.y, self.width, self.height)
            if self.tk_size_pinned:
                self._pin_tk_geometry()
            if follow is not None and not shrinking:
                follow(self.height)
        else:
            self.window.geometry(f"{self.width}x{self.height}+{self.x}+{self.y}")
            if self.edge_follower is not None and self.top_bar and self.top_bar_edge == "bottom":
                self.edge_follower(self.height)

    def enforce_width(self):
        if self.top_bar or self.second_monitor:
            return
        if self.native:
            rect = self.native.positioned_at(self.native.hwnd(self.window))
        else:
            rect = (self.window.winfo_rootx(), self.window.winfo_rooty(),
                    self.window.winfo_width(), self.window.winfo_height())
        if rect:
            x, y, width, height = rect
            left, top, right, bottom = self._work_area(x, y, width, height)
            if width > self._width_limit(left, right, bottom - top):
                # The window manager may still report the top bar's previous bounds.
                self.place(self.x, self.y, self.width, self.height)
            else:
                self._repair_narrow(rect)

    def repair_narrow(self):
        """The narrow check of enforce_width alone, for each time the HUD window changed its size."""
        if self.top_bar or self.second_monitor or not self._real_window_rect:
            return
        rect = self.native.positioned_at(self.native.hwnd(self.window))
        if rect:
            self._repair_narrow(rect)

    @property
    def _real_window_rect(self):
        """The backend places the HUD past Tk and reads its rectangle from the system at once (Windows). Tk's own
        sizes (no backend, X11) arrive only with the next ConfigureNotify: a window just placed still reads as
        its natural size there and is not too narrow."""
        return self.native is not None and getattr(self.native, "real_window_rect", False) is True

    def _repair_narrow(self, rect):
        """A HUD narrower than its smallest width gets its own size back, and Tk gets it as well.

        Tk sizes a window to what its widgets ask for for as long as it never took a size of its own. A size set
        natively that does not reach Tk leaves the HUD at that natural size at every layout pass (ThomasFr82,
        21.12.2026, Windows, Build 259: the HUD stayed "miniklein" at every start, header "…", four squeezed tiles).
        """
        if self.gesture or not self._real_window_rect:
            return
        width = rect[2]
        if width + self.px(4) >= min(self.width, self.px(HUD_MIN_SIZE[0] * self.scale / 100)):
            self._narrow_repairs = 0
            return
        if self._narrow_repairs >= NARROW_REPAIR_LIMIT:
            return
        self._narrow_repairs += 1
        if self._narrow_repairs in (1, NARROW_REPAIR_LIMIT):
            try:
                tk_state = self.window.state(), self.window.wm_geometry(), (self.window.winfo_reqwidth(),
                                                                            self.window.winfo_reqheight())
            except TclError:
                tk_state = None
            logging.warning("HUD zu schmal (%s/%s): Fenster %s, gespeichert %s, dpi %s, Zoom %s, Tk %s.",
                            self._narrow_repairs, NARROW_REPAIR_LIMIT, rect,
                            (self.x, self.y, self.width, self.height), self.dpi, self.scale, tk_state)
        self.tk_size_pinned = True
        self.place(self.x, self.y, self.width, self.height)

    def _pin_tk_geometry(self):
        """Tell Tk the size and place just set natively, so its next layout pass keeps them."""
        try:
            self.window.wm_geometry(f"{self.width}x{self.height}+{self.x}+{self.y}")
        except TclError:
            pass

    def pointer(self, event):
        return (self.native.pointer() if self.native else None) or (event.x_root, event.y_root)

    def begin(self, operation, event):
        if self.second_monitor or self.top_bar and operation != "move":
            return
        if self.native:
            rect = self.native.positioned_at(self.native.hwnd(self.window))
            if rect:
                self.x, self.y, self.width, self.height = rect
        self.gesture = operation, self.pointer(event), (self.x, self.y, self.width, self.height)

    def move(self, event):
        if not self.gesture:
            return
        operation, (start_x, start_y), origin = self.gesture
        x, y, width, height = origin
        pointer_x, pointer_y = self.pointer(event)
        dx, dy = pointer_x - start_x, pointer_y - start_y
        if self.top_bar:
            if dx or dy or (self.x, self.y) != (x, y):
                if self.top_bar_edge == "bottom":
                    self._bottom_bar_position = x + dx, y + height + dy
                else:
                    self._top_bar_position = x + dx, y + dy
                self.place(x, y, width, height)
        elif operation == "resize":
            self.place(x, y, width + dx, height + dy, monitor_geometry=origin)
        else:
            self.place(x + dx, y + dy, width, height)

    def finish(self, *, persist=True):
        if self.gesture:
            self.gesture = None
            if self.top_bar:
                if self.top_bar_edge == "bottom" and self._bottom_bar_position is not None:
                    self._bottom_bar_position = self.x, self.y + self.height
                elif self.top_bar_edge == "top" and self._top_bar_position is not None:
                    self._top_bar_position = self.x, self.y
            if persist:
                self.save()

    def zoom(self, step):
        current = self.scale
        self.scale = min(160, max(80, self.scale + step))
        if self.scale != current:
            self._resize_fonts()
            if not self.second_monitor:
                self.place(self.x, self.y, self.width, self.height)
            self.save()

    def save(self):
        if self.second_monitor:
            x, y, width, height = self._classic_geometry
        elif self.top_bar:
            x, y, width, height = self._standard_geometry
        else:
            x, y, width, height = self.x, self.y, self.width, self.height
            if self.collapsed_height is not None:
                height = self.expanded_height
        geometry = {"x": x, "y": y, "width": width, "height": height, "scale": self.scale,
                    "detailed_zoom_initialized": self.detailed_zoom_initialized}
        if self._desktop_geometry is not None:
            geometry.update(dict(zip(("second_monitor_x", "second_monitor_y", "second_monitor_width",
                                      "second_monitor_height"), self._desktop_geometry)))
        geometry.update({f"top_bar_{dimension}": size for dimension, size in self._top_bar_sizes.items()})
        if self._top_bar_position is not None:
            geometry.update(dict(zip(("top_bar_x", "top_bar_y"), self._top_bar_position)))
        if self._bottom_bar_position is not None:
            geometry.update(dict(zip(("bottom_bar_x", "bottom_bar_bottom"), self._bottom_bar_position)))
        temporary = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(geometry, indent=2) + "\n", encoding="utf-8")
            replace_file(temporary, self.path)
        except OSError:
            logging.exception("Fensterposition konnte nicht gespeichert werden.")
