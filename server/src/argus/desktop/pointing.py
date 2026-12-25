"""Shows the user a place on their screen: a line around it, and a few words beside it.

It lies on top of everything, and clicks go through it to what lies below. It goes by itself.
"""

import logging
import threading
import time
from contextlib import suppress
from typing import Any

from PIL import Image, ImageDraw
from Xlib import X
from Xlib.display import Display
from Xlib.ext import shape

from .ring import as_points, see_through, spans
from .sign import letters

log = logging.getLogger(__name__)

type Area = tuple[int, int, int, int]
_LIGHT, _DARK, _GROUND, _INK = (138, 180, 255), (10, 12, 16), (21, 23, 27), (233, 235, 238)
_ROOM, _LINE, _WIDEST, _FINER = 10, 4, 340, 2
#: A place without a size of its own.
_POINT = 34


def _lines(words: str, widest: int) -> list[str]:
    found, now = [], ""
    for word in words.split():
        longer = f"{now} {word}".strip()
        if now and letters().getlength(longer) > widest:
            found.append(now)
            longer = word
        now = longer
    return [*found, now] if now else found


def draw(place: Area, words: str, screen: tuple[int, int]) -> tuple[Image.Image, tuple[int, int]]:
    """The picture, and where its upper left corner belongs. `place`: x, y, width and height."""
    x, y, width, height = place
    # Something small is easier to find with more room around it, and what is only flat stays as wide as it is.
    if width < _POINT:
        x, width = x + width // 2 - _POINT // 2, _POINT
    if height < _POINT:
        y, height = y + height // 2 - _POINT // 2, _POINT
    left, top = max(0, x - _ROOM), max(0, y - _ROOM)
    right, bottom = min(screen[0], x + width + _ROOM), min(screen[1], y + height + _ROOM)
    lines = _lines(words, _WIDEST)
    label = (round(max(map(letters().getlength, lines))) + 28, 22 * len(lines) + 16) if lines else (0, 0)
    # Below the place, or above it if there is no room.
    under = bottom + 8 + label[1] <= screen[1]
    label_top = bottom + 8 if under else max(0, top - 8 - label[1])
    label_left = max(0, min(left, screen[0] - label[0]))
    area = (
        min(left, label_left),
        min(top, label_top),
        max(right, label_left + label[0]),
        max(bottom, label_top + label[1]),
    )
    size = area[2] - area[0], area[3] - area[1]
    large = Image.new("RGBA", (size[0] * _FINER, size[1] * _FINER))
    pen = ImageDraw.Draw(large)
    box = [(left - area[0]) * _FINER, (top - area[1]) * _FINER]
    box += [(right - area[0]) * _FINER - 1, (bottom - area[1]) * _FINER - 1]
    pen.rounded_rectangle(box, 12 * _FINER, outline=(*_DARK, 170), width=(_LINE + 3) * _FINER)
    inner = [box[0] + _FINER, box[1] + _FINER, box[2] - _FINER, box[3] - _FINER]
    pen.rounded_rectangle(inner, 11 * _FINER, outline=(*_LIGHT, 255), width=_LINE * _FINER)
    image = large.resize(size, Image.Resampling.BOX)
    if lines:
        pen = ImageDraw.Draw(image)
        at = label_left - area[0], label_top - area[1]
        pen.rounded_rectangle((*at, at[0] + label[0] - 1, at[1] + label[1] - 1), 9, (*_GROUND, 255), (*_LIGHT, 255))
        for number, line in enumerate(lines):
            pen.text((at[0] + 14, at[1] + 19 + 22 * number), line, font=letters(), fill=(*_INK, 255), anchor="lm")
    return image, (area[0], area[1])


class Mark:
    """Has a thread and a connection of its own, so that it stays while something else goes on."""

    def __init__(self, display: str, place: Area, words: str, seconds: float) -> None:
        self._ends = threading.Event()
        self._shown = threading.Event()
        self._thread = threading.Thread(
            target=self._live, args=(display, place, words, seconds), daemon=True, name="mark"
        )
        self._thread.start()

    def is_shown(self) -> bool:
        """Whether it has come up."""
        return self._shown.wait(3)

    def end(self) -> None:
        self._ends.set()
        self._thread.join(2)

    def _live(self, name: str, place: Area, words: str, seconds: float) -> None:
        display: Any = None
        try:
            display = Display(name)
            screen = display.screen()
            image, corner = draw(place, words, (screen.width_in_pixels, screen.height_in_pixels))
            window = see_through(display, image.size, "argus-mark")
            picture = window.create_pixmap(*image.size, 32)
            pen, data, row = picture.create_gc(), as_points(image), image.width * 4
            # One request can carry only so much.
            rows = max(1, 200_000 // row)
            for top in range(0, image.height, rows):
                part = data[top * row : (top + rows) * row]
                picture.put_image(pen, 0, top, image.width, len(part) // row, X.ZPixmap, 32, 0, part)
            window.change_attributes(background_pixmap=picture)
            window.shape_rectangles(shape.SO.Set, shape.SK.Bounding, X.YXBanded, 0, 0, spans(image))
            window.configure(x=corner[0], y=corner[1])
            window.map()
            display.sync()
            self._shown.set()
            until = time.monotonic() + seconds
            while time.monotonic() < until and not self._ends.wait(0.1):
                window.configure(stack_mode=X.Above)
                display.sync()
        except Exception:
            log.exception("The place could not be shown")
        finally:
            if display is not None:
                with suppress(Exception):
                    display.close()
