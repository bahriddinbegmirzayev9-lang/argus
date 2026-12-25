"""A ring around the pointer while the user's hand moves it.

In the air there is no button to feel. So the ring shows what the camera has understood: it closes along with the
fingers, is filled while they press, and has two arrows while they pull at the page. Clicks go through it.
"""

import logging
from contextlib import suppress
from typing import Any, Literal

from PIL import Image, ImageChops, ImageDraw
from Xlib import X
from Xlib.display import Display
from Xlib.ext import shape

log = logging.getLogger(__name__)

#: How far the fingers have closed, in steps, or what they do.
type Look = Literal[0, 1, 2, 3, 4, 5, "pressed", "pulled"]
LOOKS: tuple[Look, ...] = (0, 1, 2, 3, 4, 5, "pressed", "pulled")
STEPS = 5

_SIZE = 64
#: Drawn larger, and made smaller afterwards. That gives it smooth edges.
_FINER = 4
_LIGHT, _DARK = (138, 180, 255), (10, 12, 16)
#: What is fainter than this does not belong to the window at all.
_FAINT = 10


def draw(look: Look) -> Image.Image:
    image = Image.new("RGBA", (_SIZE * _FINER, _SIZE * _FINER))
    pen = ImageDraw.Draw(image)
    middle = _SIZE / 2

    def ring(radius: float, width: float, colour: tuple[int, int, int, int], fill: Any = None) -> None:
        reach = (radius + width / 2) * _FINER
        box = [middle * _FINER - reach, middle * _FINER - reach, middle * _FINER + reach, middle * _FINER + reach]
        pen.ellipse(box, fill=fill, outline=colour, width=round(width * _FINER))

    def arrow(up: int) -> None:
        tip = middle + up * 28
        points = [(middle - 6, tip - up * 6), (middle, tip), (middle + 6, tip - up * 6)]
        for width, colour in ((5.5, (*_DARK, 130)), (2.6, (*_LIGHT, 255))):
            pen.line(
                [(x * _FINER, y * _FINER) for x, y in points], fill=colour, width=round(width * _FINER), joint="curve"
            )

    if look == "pressed":
        ring(12, 5.5, (*_DARK, 130), fill=(*_LIGHT, 95))
        ring(12, 3, (*_LIGHT, 255), fill=(*_LIGHT, 95))
    elif look == "pulled":
        ring(15, 5.5, (*_DARK, 130))
        ring(15, 3, (*_LIGHT, 255))
        arrow(-1)
        arrow(1)
    else:
        radius = 22 - 10 * look / STEPS
        ring(radius, 4.5, (*_DARK, 110))
        ring(radius, 2, (*_LIGHT, 235))
    return image.resize((_SIZE, _SIZE), Image.Resampling.BOX)


def spans(image: Image.Image) -> list[tuple[int, int, int, int]]:
    """Where there is anything of it, row by row: x, y, width and height."""
    alpha = image.getchannel("A")
    found = []
    for y in range(image.height):
        start: int | None = None
        for x in range(image.width + 1):
            there = x < image.width and alpha.getpixel((x, y)) > _FAINT  # type: ignore[operator]
            if there and start is None:
                start = x
            elif not there and start is not None:
                found.append((start, y, x - start, 1))
                start = None
    return found


def as_points(image: Image.Image) -> bytes:
    """As displays want it: blue first, and every colour already as faint as the point itself."""
    red, green, blue, alpha = image.split()
    faded = [ImageChops.multiply(one, alpha) for one in (blue, green, red)]
    return Image.merge("RGBA", (*faded, alpha)).tobytes()


def see_through(display: Display, size: tuple[int, int], name: str) -> Any:
    """A window that is only there where something is drawn, and that clicks go through."""
    screen = display.screen()
    deep = (visual for depth in screen.allowed_depths if depth.depth == 32 for visual in depth.visuals)
    visual = next((one for one in deep if one.visual_class == X.TrueColor), None)
    if visual is None or not display.has_extension("SHAPE"):
        raise RuntimeError("this display has no windows that one can see through")
    window = screen.root.create_window(
        0,
        0,
        *size,
        0,
        32,
        X.InputOutput,
        visual.visual_id,
        background_pixel=0,
        border_pixel=0,
        colormap=screen.root.create_colormap(visual.visual_id, X.AllocNone),
        override_redirect=True,
    )
    window.set_wm_name("Argus")
    window.set_wm_class(name, name)
    atom = display.intern_atom
    # Nothing that floats in, throws a shadow or fades.
    window.change_property(atom("_NET_WM_WINDOW_TYPE"), atom("ATOM"), 32, [atom("_NET_WM_WINDOW_TYPE_DND")])
    # What is clicked is what lies below.
    window.shape_rectangles(shape.SO.Set, shape.SK.Input, X.Unsorted, 0, 0, [])
    return window


class Ring:
    """Belongs to one thread, like the connection that it has."""

    def __init__(self, name: str) -> None:
        self._display = Display(name)
        try:
            self._window, self._looks = self._make()
        except BaseException:
            self.close()
            raise
        self._look: Look | None = None
        self._place: tuple[int, int] | None = None

    def _make(self) -> tuple[Any, dict[Look, tuple[Any, list[tuple[int, int, int, int]]]]]:
        window = see_through(self._display, (_SIZE, _SIZE), "argus-ring")
        looks = {}
        for look in LOOKS:
            image = draw(look)
            picture = window.create_pixmap(_SIZE, _SIZE, 32)
            pen = picture.create_gc()
            picture.put_image(pen, 0, 0, _SIZE, _SIZE, X.ZPixmap, 32, 0, as_points(image))
            pen.free()
            looks[look] = (picture, spans(image))
        return window, looks

    def show(self, place: tuple[int, int], look: Look | None) -> None:
        """None: there is nothing to show."""
        if (look, place) == (self._look, self._place):
            return
        if look is None:
            if self._look is not None:
                self._window.unmap()
        else:
            if look != self._look:
                picture, spans = self._looks[look]
                self._window.change_attributes(background_pixmap=picture)
                self._window.shape_rectangles(shape.SO.Set, shape.SK.Bounding, X.YXBanded, 0, 0, spans)
                self._window.clear_area(0, 0, 0, 0)
            left, top = (one - _SIZE // 2 for one in place)
            self._window.configure(x=left, y=top, stack_mode=X.Above)
            if self._look is None:
                self._window.map()
        self._look, self._place = look, place
        self._display.flush()

    def close(self) -> None:
        with suppress(Exception):
            self._display.close()


def ring_for(name: str) -> Ring | None:
    """Without it, the hand works as well."""
    try:
        return Ring(name)
    except Exception as error:
        log.info("There is no ring around the pointer: %s", error)
        return None
