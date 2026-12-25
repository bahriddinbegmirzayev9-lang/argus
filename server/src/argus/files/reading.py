"""What the readers of files have in common. They run only inside `worker`, never in the server."""

import re
import sys
from dataclasses import dataclass, field
from xml.etree import ElementTree

from ..errors import ErrorCode

#: After this many characters of a text nobody needs to know how much more there is.
COUNT = 12_000_000
LARGEST_XML = 64 * 1024 * 1024

_LIGATURES = {0xFB00: "ff", 0xFB01: "fi", 0xFB02: "fl", 0xFB03: "ffi", 0xFB04: "ffl", 0xFB05: "st", 0xFB06: "st"}
_INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u2060\ufeff"))


class Unreadable(Exception):
    def __init__(self, code: ErrorCode) -> None:
        super().__init__(code.value)
        self.code = code


@dataclass(slots=True)
class Chapter:
    """A heading that a file has beside its text, such as in the bookmarks of a PDF file."""

    title: str
    page: int


@dataclass(slots=True)
class CodeFile:
    path: str
    text: str


@dataclass(slots=True)
class Text:
    """What a reader found in a file."""

    media_type: str
    text: str
    title: str | None = None
    author: str | None = None
    language: str | None = None
    #: When the author last changed it, as far as the file says.
    version: str | None = None
    pages: int | None = None
    #: Pages without text. They may be pictures.
    empty: list[int] = field(default_factory=list)
    #: Pages, or chapters if there are no pages.
    damaged: list[int] = field(default_factory=list)
    #: Pages that have pictures beside their text.
    pictured: list[int] = field(default_factory=list)
    #: The pictures inside of it. `text` has a mark at the place of each (see `album`).
    pictures: list[bytes] = field(default_factory=list)
    #: How many other pictures there are, which cannot be shown to anybody.
    unseen: int = 0
    chapters: list[Chapter] = field(default_factory=list)
    #: Where a web page leads to, as it is written there.
    links: list[str] = field(default_factory=list)
    #: The files of an archive. Then `text` is empty.
    files: list[CodeFile] = field(default_factory=list)
    #: Names of files that were left out, by the reason. And how many there were.
    skipped: dict[str, list[str]] = field(default_factory=dict)
    skipped_count: dict[str, int] = field(default_factory=dict)


def word_set(text: str) -> frozenset[str]:
    """Many short words, which are easier to read as one text."""
    return frozenset(text.split())


def clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # The bullet of the Symbol font, which office programs use in PDF files. No other font has it there.
    text = text.replace("\uf0b7", "•").translate(_LIGATURES).translate(_INVISIBLE)
    # Control characters have no meaning in a document, and could confuse a model or a terminal.
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)


def tidy(text: str) -> str:
    return re.sub(r"\n{4,}", "\n\n\n", clean(text)).strip()


def line(text: str | None, limit: int = 200) -> str | None:
    """A title or a name from a file, on one line. None if there is nothing in it."""
    found = " ".join(clean(text or "").split())
    return found[:limit].strip() or None


def parse_xml(data: bytes) -> ElementTree.Element:
    """Office programs and publishers never declare entities. Attacks on XML parsers do."""
    if len(data) > LARGEST_XML:
        raise Unreadable(ErrorCode.FILE_TOO_LARGE)
    if b"<!ENTITY" in data:
        raise Unreadable(ErrorCode.FILE_DAMAGED)
    # Without the document type, which only names the kind of document, there is nothing left to expand.
    return ElementTree.fromstring(re.sub(rb"<!DOCTYPE[^>\[]*>", b"", data, count=1))  # noqa: S314


def progress(done: int, total: int) -> None:
    """Tells the server how far a long file has been read."""
    print(done, total, file=sys.stderr, flush=True)
