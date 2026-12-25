"""Pictures inside of documents, such as the diagrams of a textbook.

Each leaves a mark in the text at its place, so that later its description can stand there.
"""

import hashlib
import io
import re
from collections.abc import Callable

#: A line of its own in the text.
MARK = re.compile(r"^\[Picture (\d+)\]$", re.M)
_LARGEST = 20 * 1024 * 1024
_MOST_BYTES = 150 * 1024 * 1024
_MOST = 1000
#: Smaller ones are symbols and decoration. The length of the shorter side, and the area.
_SHORTEST_SIDE = 90
_SMALLEST_AREA = 40_000
_FORMATS = ("PNG", "JPEG", "GIF", "WEBP", "BMP", "TIFF")


class Album:
    """The pictures of one document, in their order."""

    def __init__(self) -> None:
        self.pictures: list[bytes] = []
        #: Those that are large enough to matter, but cannot be shown to anybody.
        self.left_out = 0
        self._known: set[bytes] = set()
        self._bytes = 0

    def add(self, read: Callable[[], bytes]) -> str:
        """The mark for the text. It is empty for a picture that is too small, or was there before."""
        try:
            data = read()
        except KeyError:  # The document speaks of a picture that it does not have.
            return ""
        digest = hashlib.sha256(data).digest()
        if digest in self._known:
            return ""
        self._known.add(digest)
        size = _size_of(data)
        if size is None:
            self.left_out += len(data) > 4000
            return ""
        if min(size) < _SHORTEST_SIDE or size[0] * size[1] < _SMALLEST_AREA:
            return ""
        self._bytes += len(data)
        if len(data) > _LARGEST or self._bytes > _MOST_BYTES or len(self.pictures) >= _MOST:
            self.left_out += 1
            return ""
        self.pictures.append(data)
        return f"[Picture {len(self.pictures)}]"


def _size_of(data: bytes) -> tuple[int, int] | None:
    """Width and height. None if Argus cannot read it, for example a drawing in the format of Windows."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data), formats=_FORMATS) as picture:
            return picture.size
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
