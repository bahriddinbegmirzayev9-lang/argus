"""Pictures of windows as models are given them, and what is different between two of them."""

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageStat

from ..providers import base

_LARGEST = 1400
#: How much a place may differ on average, of 255, to count as the same.
_SAME = 24
#: How much two pictures may differ in one place, of 255, and how large a cursor is there, once four points are one.
_FAINT, _CURSOR = 22, (2, 8)
#: The usual arrow of a mouse, from its tip.
_ARROW = ((0, 0), (0, 24), (6, 18), (10, 28), (14, 26), (10, 17), (18, 17))


@dataclass(frozen=True, slots=True)
class Shot:
    """A picture of a window or of the whole screen, as it is sent to a model."""

    image: base.Image
    width: int
    height: int
    #: Where it lies on the screen, and how many of the screen's points one of its own has.
    left: int
    top: int
    scale: float

    @property
    def mark(self) -> str:
        return hashlib.sha256(self.image.data).hexdigest()[:24]

    def on_screen(self, x: float, y: float) -> tuple[int, int]:
        return round(self.left + x * self.scale), round(self.top + y * self.scale)

    def in_picture(self, point: tuple[int, int]) -> tuple[int, int]:
        return round((point[0] - self.left) / self.scale), round((point[1] - self.top) / self.scale)


def looks_alike(before: Shot, now: Shot, point: tuple[int, int]) -> bool:
    """Whether a place still looks as it did. A cursor that blinks or a button that lights up makes no difference."""
    if (before.width, before.height) != (now.width, now.height):
        return False
    x, y = (point[0] - before.left) / before.scale, (point[1] - before.top) / before.scale
    area = (max(0, int(x - 60)), max(0, int(y - 24)), min(now.width, int(x + 60)), min(now.height, int(y + 24)))
    if area[0] >= area[2] or area[1] >= area[3]:
        return False
    first, second = (Image.open(io.BytesIO(one.image.data)).convert("L").crop(area) for one in (before, now))
    return bool(ImageStat.Stat(ImageChops.difference(first, second)).mean[0] < _SAME)


def has_changed(before: Shot | None, now: Shot | None) -> bool:
    """Whether two pictures of a window show something different. A cursor that blinks does not count."""
    if before is None or now is None:
        return before is not now
    if (before.width, before.height) != (now.width, now.height):
        return True
    first, second = (Image.open(io.BytesIO(one.image.data)).convert("RGB").reduce(4) for one in (before, now))
    # A light that turns from red to green may be as bright as before.
    red, green, blue = ImageChops.difference(first, second).split()
    most = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    area = most.point(lambda value: 255 * (value > _FAINT)).getbbox()
    return area is not None and (area[2] - area[0] > _CURSOR[0] or area[3] - area[1] > _CURSOR[1])


def with_mouse(shot: Shot, point: tuple[int, int]) -> base.Image:
    """The same picture with the mouse, which no window has in its own."""
    image = Image.open(io.BytesIO(shot.image.data)).convert("RGB")
    x, y = shot.in_picture(point)
    ImageDraw.Draw(image).polygon([(x + a, y + b) for a, b in _ARROW], fill="#ffffff", outline="#000000", width=2)
    return _light(image)


def shot_of(image: Image.Image, left: int, top: int) -> Shot:
    """Not larger than models look at anyway, and light: it goes through the internet with every step."""
    scale = max(1.0, max(image.size) / _LARGEST)
    if scale > 1:
        image = image.resize((round(image.width / scale), round(image.height / scale)), Image.Resampling.BICUBIC)
    return Shot(_light(image), image.width, image.height, left, top, scale)


def _light(image: Image.Image) -> base.Image:
    kept = io.BytesIO()
    # Small letters in colour stay sharp only if the colours are kept as exactly as the light.
    image.save(kept, "JPEG", quality=85, subsampling=0)
    return base.Image("image/jpeg", kept.getvalue())
