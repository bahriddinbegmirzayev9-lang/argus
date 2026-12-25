"""Reads Word and PowerPoint files. Both are archives of XML."""

import re
import zipfile
from collections.abc import Callable
from functools import partial
from xml.etree import ElementTree

from ..errors import ErrorCode
from .album import Album
from .reading import LARGEST_XML, Text, Unreadable, line, parse_xml

WORD_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SLIDES_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
WORD_PART = "word/document.xml"
SLIDES_PART = "ppt/presentation.xml"

_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_SLIDE = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_EMBEDDED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
_LINK = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_DUBLIN = "{http://purl.org/dc/elements/1.1/}"


def part(archive: zipfile.ZipFile, name: str) -> bytes:
    with archive.open(name) as entry:
        data = entry.read(LARGEST_XML + 1)
    if len(data) > LARGEST_XML:
        raise Unreadable(ErrorCode.FILE_TOO_LARGE)
    return data


def _about(archive: zipfile.ZipFile, found: Text) -> Text:
    try:
        core = parse_xml(part(archive, "docProps/core.xml"))
    except (KeyError, Unreadable, ElementTree.ParseError):
        return found
    found.title = line(core.findtext(f"{_DUBLIN}title"))
    found.author = line(core.findtext(f"{_DUBLIN}creator"))
    return found


# Word


type _Pictures = Callable[[ElementTree.Element], list[str]]


def read_word(archive: zipfile.ZipFile, *, pictures: bool = False) -> Text:
    body = parse_xml(part(archive, WORD_PART)).find(f"{_WORD}body")
    album = Album()
    marks = _marks(archive, WORD_PART, album) if pictures else _no_marks
    found = Text(WORD_TYPE, "\n".join(_blocks(body, marks)) if body is not None else "")
    found.pictures, found.unseen = album.pictures, album.left_out
    return _about(archive, found)


def _no_marks(_: ElementTree.Element) -> list[str]:
    return []


def _marks(archive: zipfile.ZipFile, name: str, album: Album) -> _Pictures:
    """The marks for the pictures inside an element of a part of the document."""
    links = _links(archive, name)

    def marks(element: ElementTree.Element) -> list[str]:
        places = [links.get(blip.get(_EMBEDDED, ""), ("", ""))[1] for blip in element.iter(f"{_DRAWING}blip")]
        found = [album.add(partial(part, archive, place)) for place in places if place]
        return [mark for mark in found if mark]

    return marks


def _blocks(parent: ElementTree.Element, marks: _Pictures) -> list[str]:
    found: list[str] = []
    for child in parent:
        if child.tag == f"{_WORD}p":
            style = child.find(f"{_WORD}pPr/{_WORD}pStyle")
            name = style.get(f"{_WORD}val", "") if style is not None else ""
            level = re.fullmatch(r"(?i)heading([1-6])", name)
            listed = child.find(f"{_WORD}pPr/{_WORD}numPr") is not None
            text = _runs(child)
            mark = "#" * int(level[1]) + " " if level else "- " if listed else ""
            found.append(mark + text.strip() if mark and text.strip() else text.rstrip())
            found += marks(child)
        elif child.tag == f"{_WORD}tbl":
            for row in child.iter(f"{_WORD}tr"):
                cells = [" ".join(" ".join(_blocks(cell, _no_marks)).split()) for cell in row.findall(f"{_WORD}tc")]
                found.append("| " + " | ".join(cells) + " |")
            found += ["", *marks(child)]
        elif child.tag == f"{_WORD}sdt":
            content = child.find(f"{_WORD}sdtContent")
            found += _blocks(content, marks) if content is not None else []
    return found


def _runs(paragraph: ElementTree.Element) -> str:
    parts: list[str] = []
    for node in paragraph.iter():
        if node.tag == f"{_WORD}t":
            parts.append(node.text or "")
        elif node.tag == f"{_WORD}tab":
            parts.append("\t")
        elif node.tag in (f"{_WORD}br", f"{_WORD}cr"):
            parts.append("\n")
    return "".join(parts)


# PowerPoint


def read_slides(archive: zipfile.ZipFile, *, pictures: bool = False) -> Text:
    """Each slide is a page, with the notes of the speaker below it."""
    names = _slides_in_order(archive)
    album = Album()
    parts: list[str] = []
    empty: list[int] = []
    for number, name in enumerate(names, 1):
        slide = parse_xml(part(archive, name))
        lines = _shapes(slide)
        lines += _marks(archive, name, album)(slide) if pictures else []
        notes = _notes_of(archive, name)
        text = "\n".join([*lines, *(["", *notes] if notes else [])]).strip()
        if text:
            parts.append(f"[Page {number}]\n{text}")
        else:
            empty.append(number)
    if not parts:
        raise Unreadable(ErrorCode.FILE_NO_TEXT)
    found = Text(SLIDES_TYPE, "\n\n".join(parts), pages=len(names), empty=empty)
    found.pictures, found.unseen = album.pictures, album.left_out
    return _about(archive, found)


def _links(archive: zipfile.ZipFile, name: str) -> dict[str, tuple[str, str]]:
    """What another part refers to: the kind and the name, by the id of the reference."""
    folder, _, file = name.rpartition("/")
    try:
        found = parse_xml(part(archive, f"{folder}/_rels/{file}.rels"))
    except KeyError:
        return {}
    links = {}
    for link in found:
        steps = folder.split("/")
        for step in link.get("Target", "").split("/"):
            steps = steps[:-1] if step == ".." else [step] if step == "" else [*steps, step]
        links[link.get("Id", "")] = (link.get("Type", "").rpartition("/")[2], "/".join(filter(None, steps)))
    return links


def _slides_in_order(archive: zipfile.ZipFile) -> list[str]:
    links = _links(archive, SLIDES_PART)
    order = parse_xml(part(archive, SLIDES_PART)).findall(f"{_SLIDE}sldIdLst/{_SLIDE}sldId")
    names = [links[slide.get(_LINK, "")][1] for slide in order if slide.get(_LINK, "") in links]
    known = set(archive.namelist())
    return [name for name in names if name in known]


def _shapes(slide: ElementTree.Element) -> list[str]:
    found: list[str] = []
    for shape in slide.iter(f"{_SLIDE}sp"):
        kind = shape.find(f"{_SLIDE}nvSpPr/{_SLIDE}nvPr/{_SLIDE}ph")
        role = kind.get("type", "") if kind is not None else ""
        if role in ("sldNum", "dt", "ftr"):
            continue
        lines = _paragraphs(shape)
        if role in ("title", "ctrTitle") and lines:
            found.insert(0, "# " + " ".join(lines))
        else:
            found += lines
    for row in slide.iter(f"{_DRAWING}tr"):
        cells = [" ".join(_paragraphs(cell)) for cell in row.findall(f"{_DRAWING}tc")]
        found.append("| " + " | ".join(cells) + " |")
    return found


def _paragraphs(parent: ElementTree.Element) -> list[str]:
    lines = ["".join(t.text or "" for t in p.iter(f"{_DRAWING}t")) for p in parent.iter(f"{_DRAWING}p")]
    return [text.strip() for text in lines if text.strip()]


def _notes_of(archive: zipfile.ZipFile, slide: str) -> list[str]:
    for kind, name in _links(archive, slide).values():
        if kind == "notesSlide":
            try:
                return _shapes(parse_xml(part(archive, name)))
            except KeyError:
                return []
    return []
