"""A small sign at the upper edge of the screen while the assistant uses the mouse and the keyboard, or while the user
moves the mouse with their hand in front of the camera.

The page may be covered by the very program that is used. So this lies on top of everything, says what is going on,
and ends it with one click. While the assistant is at work, pressing Escape twice does the same.
"""

import logging
import shutil
import struct
import subprocess
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from functools import cache
from typing import Any, Literal

from PIL import Image, ImageDraw, ImageFont
from Xlib import XK, X
from Xlib.display import Display
from Xlib.ext import ge, xinput

log = logging.getLogger(__name__)

type Whose = Literal["assistant", "hand", "eye"]

_WORDS: dict[Whose, dict[str, tuple[str, str]]] = {
    "assistant": {
        "uz": ("Argus kompyuterni ishlatyapti", "Toʻxtatish (Esc ×2)"),
        "ru": ("Argus управляет компьютером", "Остановить (Esc ×2)"),
        "en": ("Argus is using the computer", "Stop (Esc ×2)"),
    },
    "hand": {
        "uz": ("Qoʻl bilan boshqaruv", "Oʻchirish"),
        "ru": ("Управление рукой", "Выключить"),
        "en": ("Hand control", "Turn off"),
    },
    "eye": {
        "uz": ("Argus ekranni koʻrib turibdi", "Oʻchirish"),
        "ru": ("Argus видит экран", "Выключить"),
        "en": ("Argus is watching the screen", "Turn off"),
    },
}
_HEIGHT, _EDGE, _SIZE = 38, 16, 14
#: The other two are there for long: while the camera is on, or while it may watch. So after some seconds only a small
#: tab of them is left at the edge, and they come out again when the pointer comes near.
_TAB, _READ, _LEAVE = (46, 11), 5.0, 0.8
#: The colours of the interface: graphite, its light, and its ink.
_GROUND, _LINE, _INK, _LIGHT, _BUTTON = "#15171b", "#343942", "#e9ebee", "#8ab4ff", "#262a31"


@cache
def letters() -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if finder := shutil.which("fc-match"):
        with suppress(OSError, subprocess.SubprocessError):
            found = subprocess.run(  # noqa: S603
                [finder, "-f", "%{file}", "Onest,Noto Sans,DejaVu Sans"],
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            )
            return ImageFont.truetype(found.stdout.strip(), _SIZE)
    return ImageFont.load_default(_SIZE)


def draw(language: str, whose: Whose = "assistant") -> tuple[Image.Image, int]:
    """The sign, and from where on it is the button."""
    said, stop = _WORDS[whose].get(language, _WORDS[whose]["en"])
    font = letters()
    first, second = (round(font.getlength(text)) for text in (said, stop))
    width = _EDGE + 14 + first + _EDGE + second + 2 * _EDGE
    image = Image.new("RGB", (width, _HEIGHT), _GROUND)
    pen = ImageDraw.Draw(image)
    middle = _HEIGHT // 2
    pen.ellipse((_EDGE - 2, middle - 4, _EDGE + 6, middle + 4), fill=_LIGHT)
    pen.text((_EDGE + 14, middle), said, font=font, fill=_INK, anchor="lm")
    left = width - second - 2 * _EDGE
    pen.rectangle((left, 0, width, _HEIGHT), fill=_BUTTON)
    pen.text((left + _EDGE, middle), stop, font=font, fill=_INK, anchor="lm")
    pen.rectangle((0, 0, width - 1, _HEIGHT - 1), outline=_LINE)
    return image, left


def _draw_tab(whose: Whose) -> Image.Image:
    width, height = _TAB
    image = Image.new("RGB", _TAB, _GROUND)
    pen = ImageDraw.Draw(image)
    if whose == "eye":
        middle = width // 2
        pen.ellipse((middle - 9, 1, middle + 8, height - 3), outline=_LIGHT)
        pen.ellipse((middle - 3, 3, middle + 2, height - 5), fill=_LIGHT)
    else:
        pen.rounded_rectangle((13, 4, width - 14, 6), 1, fill=_LIGHT)
    pen.rectangle((0, -1, width - 1, height - 1), outline=_LINE)
    return image


class _Escape:
    """Notices when Escape is pressed twice in a row, in whichever program, on a keyboard that the user has."""

    _WITHIN = 0.7

    def __init__(self, display: Display) -> None:
        self._key = display.keysym_to_keycode(XK.XK_Escape)
        self._ours = own_keyboards(display)
        self._last = float("-inf")
        # Only from this version on, open menus do not keep the keys to themselves.
        major = display.display.get_extension_major(xinput.extname)
        xinput.XIQueryVersion(display=display.display, opcode=major, major_version=2, minor_version=2)
        display.screen().root.xinput_select_events([(xinput.AllMasterDevices, xinput.RawKeyPressMask)])
        display.sync()

    def is_meant(self, event: Any) -> bool:
        if event.type != ge.GenericEventCode or event.evtype != xinput.RawKeyPress:
            return False
        _, _, key, source = struct.unpack_from("=HIIH", event.data)
        if source in self._ours:
            return False  # The assistant itself has pressed it.
        now = time.monotonic()
        twice = key == self._key and now - self._last < self._WITHIN
        self._last = now if key == self._key else float("-inf")
        return twice


def own_keyboards(display: Display) -> set[int]:
    """The keyboards that only programs type on."""
    devices = display.xinput_query_device(xinput.AllDevices).devices
    return {device.deviceid for device in devices if "XTEST" in device.name}


class Sign:
    """Has a thread and a connection of its own, so that a click on it counts even while something is typed."""

    def __init__(self, display: str, language: str, on_stop: Callable[[], None], whose: Whose = "assistant") -> None:
        self._on_stop = on_stop
        self._whose = whose
        self._ends = threading.Event()
        self._hides = threading.Event()
        self.area = (0, 0, 0, 0)
        self._thread = threading.Thread(target=self._live, args=(display, language), daemon=True, name="sign")
        self._thread.start()

    def covers(self, x: int, y: int) -> bool:
        left, top, width, height = self.area
        return left <= x < left + width and top <= y < top + height

    def hide(self, away: bool) -> None:
        """While a picture of the screen is taken, or something below it is clicked."""
        (self._hides.set if away else self._hides.clear)()

    def end(self) -> None:
        self._ends.set()
        self._thread.join(2)

    def _live(self, name: str, language: str) -> None:
        try:
            display = Display(name)
        except Exception:
            log.exception("The sign could not be shown")
            return
        try:
            self._show(display, *draw(language, self._whose))
        except Exception:
            log.exception("The sign has failed")
        finally:
            with suppress(Exception):
                display.close()

    def _show(self, display: Display, image: Image.Image, button: int) -> None:
        screen, stays = display.screen(), self._whose != "assistant"
        middle = screen.width_in_pixels * {"hand": 1, "assistant": 2, "eye": 3}[self._whose] // 4
        area = (max(0, middle - image.width // 2), 0 if stays else 14, image.width, image.height)
        tab, tab_area = _draw_tab(self._whose), (middle - _TAB[0] // 2, 0, *_TAB)
        self.area = area
        window = screen.root.create_window(
            *area,
            0,
            screen.root_depth,
            X.InputOutput,
            X.CopyFromParent,
            background_pixel=screen.black_pixel,
            override_redirect=True,
            event_mask=X.ExposureMask | X.ButtonPressMask,
        )
        window.set_wm_name("Argus")
        window.set_wm_class("argus-sign", "argus-sign")
        pen = window.create_gc()
        window.map()
        seen, large_until = True, time.monotonic() + _READ
        escape = None
        with suppress(Exception):  # Without it, there is still the sign itself.
            escape = None if stays else _Escape(display)
        while not self._ends.wait(0.05):
            if self._hides.is_set() == seen:
                seen = not seen
                (window.map if seen else window.unmap)()
            if stays:
                pointer, now = screen.root.query_pointer(), time.monotonic()
                if self.covers(pointer.root_x, pointer.root_y):
                    large_until = max(large_until, now + _LEAVE)
                wanted = area if now < large_until else tab_area
                if wanted != self.area:
                    self.area = wanted
                    window.configure(x=wanted[0], y=wanted[1], width=wanted[2], height=wanted[3])
                    window.clear_area(0, 0, 0, 0, True)
            window.configure(stack_mode=X.Above)
            display.sync()
            while display.pending_events():
                event = display.next_event()
                if event.type == X.Expose:
                    window.put_pil_image(pen, 0, 0, image if self.area == area else tab)
                # Its words may just lie in the way of something that was to be clicked.
                elif (
                    event.type == X.ButtonPress and (not stays or (self.area == area and event.event_x >= button))
                ) or (escape is not None and escape.is_meant(event)):
                    self._on_stop()
        window.destroy()
        display.sync()
