"""Reads PDF files."""

import io
import logging
import re
from collections import Counter
from typing import Any

from ..errors import ErrorCode
from .reading import COUNT, Chapter, Text, Unreadable, line, progress

MEDIA_TYPE = "application/pdf"
_MOST_CHAPTERS = 400
#: So few letters on a page are a page number or dirt, not text.
_FEW = 3
#: Smaller pictures on a page are symbols and decoration. In pixels.
_SMALLEST_PICTURE = 60_000
#: A word that was divided at the end of a line. In one piece it can be found again.
_DIVIDED = re.compile(r"(?<=[a-zа-яёўқғҳʻʼ])-\n(?=[a-zа-яёўқғҳ])")


def read_pdf(data: bytes, *, scans: bool = False) -> Text:
    """`scans` says that pages without text are welcome, because somebody will look at them."""
    from pypdf import PdfReader

    logging.disable(logging.CRITICAL)
    reader = PdfReader(io.BytesIO(data), strict=False)
    # Many files are encrypted with an empty password only to forbid printing. Those open normally.
    if reader.is_encrypted and not reader.decrypt(""):
        raise Unreadable(ErrorCode.FILE_LOCKED)
    found = Text(MEDIA_TYPE, "", pages=len(reader.pages))
    pages = found.pages or 0
    parts: list[str] = []
    length = letters = 0
    pictures: dict[int, list[object]] = {}
    for number in range(1, pages + 1):
        try:
            page = reader.pages[number - 1]
            text = _DIVIDED.sub("", page.extract_text().strip())
        except MemoryError:
            raise
        except Exception:
            text = ""  # One damaged page should not hide the others.
            found.damaged.append(number)
        else:
            if sum(char.isalnum() for char in text[:200]) < _FEW:
                found.empty.append(number)
            elif scans:
                pictures[number] = _pictures_on(page)
        if text:
            letters += len(text)
            parts.append(f"[Page {number}]\n{text}")
            length += len(parts[-1]) + 2
        if number % 10 == 0:
            progress(number, pages)
        if length > COUNT:
            break
    # Scans often contain a few stray characters, but no text worth reading.
    if letters < _FEW * min(pages, 20):
        if not scans or not pages:
            raise Unreadable(ErrorCode.FILE_NO_TEXT)
        found.empty = [number for number in range(1, pages + 1) if number not in found.damaged]
        parts, pictures = [], {}
    found.pictured = _with_own_pictures(pictures)
    found.text = "\n\n".join(parts)
    _describe(reader, found)
    return found


def _pictures_on(page: Any) -> list[object]:
    """What tells the larger pictures of a page apart. They are not decoded here."""
    found: list[object] = []
    widths: set[int] = set()
    try:
        shape = float(page.mediabox.width) / float(page.mediabox.height)
        for name, item in page["/Resources"].get_object()["/XObject"].get_object().items():
            picture = item.get_object()
            width, height = int(picture.get("/Width", 0)), int(picture.get("/Height", 0))
            if picture.get("/Subtype") != "/Image" or picture.get("/ImageMask") or width * height < _SMALLEST_PICTURE:
                continue
            if width * height > 800_000 and abs(width / height / shape - 1) < 0.04:
                return []  # The whole page was scanned, and its text recognised already.
            found.append(getattr(item, "idnum", None) or name)
            widths.add(width)
    except Exception:
        return found  # Whoever needs the text does not care.
    # Some programs cut a scan into many strips.
    return [] if len(found) > 6 and len(widths) == 1 else found


def _with_own_pictures(pictures: dict[int, list[object]]) -> list[int]:
    """Pages with a picture that is not on many others too, like a logo or a background."""
    counts = Counter(picture for page in pictures.values() for picture in set(page))
    often = max(3, len(pictures) // 10)
    return [number for number, page in pictures.items() if any(counts[picture] <= often for picture in page)]


def _describe(reader: Any, found: Text) -> None:
    """The title, the author and the bookmarks. Often missing, and never worth failing for."""
    try:
        about = reader.metadata
        if about is not None:
            found.title, found.author = line(about.title), line(about.author)
    except Exception:
        found.title = None
    try:
        _chapters(reader, reader.outline, found.chapters, 0)
    except Exception:
        found.chapters = []
    found.chapters.sort(key=lambda chapter: chapter.page)


def _chapters(reader: Any, outline: list[Any], into: list[Chapter], depth: int) -> None:
    for entry in outline:
        if len(into) >= _MOST_CHAPTERS:
            return
        if isinstance(entry, list):
            if depth < 2:
                _chapters(reader, entry, into, depth + 1)
            continue
        title, page = line(entry.title, 160), reader.get_destination_page_number(entry)
        if title and page is not None and page >= 0:
            into.append(Chapter(title, page + 1))
