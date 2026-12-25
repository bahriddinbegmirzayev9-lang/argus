"""Reads electronic books: EPUB and FictionBook."""

import posixpath
import re
import zipfile
from urllib.parse import unquote
from xml.etree import ElementTree

from ..errors import ErrorCode
from .album import Album
from .html import Pictures, read_chapter
from .office import part
from .reading import COUNT, Text, Unreadable, line, parse_xml, progress, tidy

EPUB_TYPE = "application/epub+zip"
FB2_TYPE = "application/x-fictionbook+xml"
CONTAINER = "META-INF/container.xml"

_CONTAINER = "{urn:oasis:names:tc:opendocument:xmlns:container}"
_PACKAGE = "{http://www.idpf.org/2007/opf}"
_DUBLIN = "{http://purl.org/dc/elements/1.1/}"
_FB2 = "{http://www.gribuser.ru/xml/fictionbook/2.0}"


def read_epub(archive: zipfile.ZipFile) -> Text:
    root = parse_xml(part(archive, CONTAINER)).find(f".//{_CONTAINER}rootfile")
    place = root.get("full-path", "") if root is not None else ""
    try:
        package = parse_xml(part(archive, place))
    except KeyError:
        raise Unreadable(ErrorCode.FILE_DAMAGED) from None
    about = package.find(f"{_PACKAGE}metadata")
    found = Text(EPUB_TYPE, "")
    if about is not None:
        found.title = line(about.findtext(f"{_DUBLIN}title"))
        found.author = line(", ".join(e.text or "" for e in about.findall(f"{_DUBLIN}creator")[:4]))
        found.language = (about.findtext(f"{_DUBLIN}language") or "")[:2].lower() or None
    folder = posixpath.dirname(place)
    files = {
        item.get("id", ""): posixpath.normpath(posixpath.join(folder, unquote(item.get("href", ""))))
        for item in package.iter(f"{_PACKAGE}item")
        if "html" in item.get("media-type", "")
    }
    order = [files[ref.get("idref", "")] for ref in package.iter(f"{_PACKAGE}itemref") if ref.get("idref") in files]
    locked = _locked(archive)
    if any(name in locked for name in order):
        raise Unreadable(ErrorCode.FILE_LOCKED)
    parts: list[str] = []
    length = 0
    album = Album()

    def pictures_of(chapter: str) -> Pictures:
        def mark(address: str) -> str:
            place = posixpath.normpath(posixpath.join(posixpath.dirname(chapter), unquote(address)))
            return album.add(lambda: part(archive, place))

        return mark

    for number, name in enumerate(order, 1):
        try:
            text = read_chapter(part(archive, name), pictures_of(name))
        except (KeyError, RecursionError, zipfile.BadZipFile):
            found.damaged.append(number)
            continue
        if text.strip():
            parts.append(text)
            length += len(text)
        if number % 10 == 0:
            progress(number, len(order))
        if length > COUNT:
            break
    found.text = "\n\n".join(parts)
    found.pictures, found.unseen = album.pictures, album.left_out
    numbers = [int(number) for number in re.findall(r"^\[Page (\d+)\]$", found.text, re.M)]
    # Page numbers of the printed edition, if the book has them.
    found.pages = max(numbers) if len(numbers) > 4 else None
    if found.pages is None:
        found.text = re.sub(r"^\[Page \d+\]\n*", "", found.text, flags=re.M)
    return found


def _locked(archive: zipfile.ZipFile) -> set[str]:
    """Files that only a certain reading program may open. Fonts are often scrambled without any meaning for us."""
    try:
        listing = part(archive, "META-INF/encryption.xml").decode("utf-8", "replace")
    except KeyError:
        return set()
    names = re.findall(r"CipherReference[^>]+URI=\"([^\"]+)\"", listing)
    return {posixpath.normpath(unquote(name)) for name in names}


def is_fb2(head: bytes) -> bool:
    return b"<FictionBook" in head[:2048]


def read_fb2(data: bytes) -> Text:
    root = parse_xml(data)
    about = root.find(f"{_FB2}description/{_FB2}title-info")
    found = Text(FB2_TYPE, "")
    if about is not None:
        found.title = line(about.findtext(f"{_FB2}book-title"))
        writer = about.find(f"{_FB2}author")
        if writer is not None:
            names = (writer.findtext(f"{_FB2}{name}") for name in ("first-name", "middle-name", "last-name"))
            found.author = line(" ".join(filter(None, names)))
        found.language = (about.findtext(f"{_FB2}lang") or "")[:2].lower() or None
    parts: list[str] = []
    for body in root.findall(f"{_FB2}body"):
        _section(body, 1, parts)
    found.text = tidy("\n\n".join(parts))
    return found


def _section(node: ElementTree.Element, depth: int, parts: list[str]) -> None:
    for child in node:
        name = child.tag.removeprefix(_FB2)
        words = " ".join("".join(child.itertext()).split())
        if name == "section":
            _section(child, depth + 1, parts)
        elif name in ("title", "subtitle") and words:
            parts.append("#" * min(depth, 6) + " " + words)
        elif name in ("epigraph", "cite", "poem", "stanza"):
            _section(child, depth, parts)
        elif name in ("p", "v", "text-author") and words:
            parts.append(words)
