"""Reads one source, whatever it is: from the original to the passages that are kept.

What cannot be read is written down as a gap. A source of which nothing could be read is a failure, never an empty
success.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urlsplit

from ..common import new_id
from ..errors import AppError, ErrorCode
from ..files.album import MARK
from ..files.extract import extract, extract_file
from ..files.kinds import HEAD, recognise
from ..files.media import PDFTOPPM, draw_page
from ..files.store import clean_name
from ..links.addresses import Link, archives, understand
from ..links.fetch import LARGEST_PAGE, Fetched, fetch
from ..links.site import Site, SitePage, walk
from ..providers.base import Image
from .folder import LARGEST, Folder
from .looking import Looked, Looking
from .order import Order, gap, gap_of_pages, own_language
from .passages import Piece, cut, cut_code, heading_in, is_code
from .recordings import Recordings
from .sight import Look
from .sources import Reading, Shown

_LARGEST_REPOSITORY = 1024**3
#: Formats in which the title is always filled in properly. In others it is often "Microsoft Word - document1".
_TRUE_TITLES = frozenset({"application/epub+zip", "application/x-fictionbook+xml", "text/html"})


class IsRecording(Exception):
    """An address led to a sound or a video. It was fetched, and still has to be listened to."""

    def __init__(self, original: str, size: int, name: str) -> None:
        super().__init__(name)
        self.original = original
        self.size = size
        self.name = name


class Reader:
    def __init__(self, folder: Folder, looking: Looking, recordings: Recordings) -> None:
        self._folder = folder
        self._looking = looking
        self._recordings = recordings

    async def read(self, order: Order) -> Reading:
        """Raises `AppError` or `ProviderError` if nothing of the source can be read, or `IsRecording`."""
        link = understand(order.address) if order.address is not None else None
        if link is not None and link.kind == "video":
            return await self._recordings.online(order, link.address)
        if order.original is not None and recognise(await asyncio.to_thread(_head_of, order.original)) == "media":
            # One from the web is not fetched again as long as its sound is there.
            return await self._recordings.file(order, order.original)
        if link is not None:
            return await (
                self._repository_at(order, link) if link.kind == "repository" else self._page_at(order, link)
            )
        if order.original is None:
            raise AppError(422, ErrorCode.INVALID, "there is nothing to read")
        return await self._file(order, order.original)

    # Places on the web

    async def _fetch(self, address: str, most: int = LARGEST) -> Fetched:
        return await fetch(address, partial(self._folder.receive, most=most))

    async def _repository_at(self, order: Order, link: Link) -> Reading:
        """All text files of a public repository, as they are now."""
        order.report("fetching", None)
        fetched, within = await self._archive_of(link)
        order.report("reading", None)
        try:
            found, _ = await extract_file(fetched.file.path, within=within)
        finally:
            fetched.file.discard()
        reading = await asyncio.to_thread(_repository, found)
        reading.name = link.name
        return reading

    async def _archive_of(self, link: Link) -> tuple[Fetched, str]:
        """The archive, and the folder in it that was asked for."""
        for address, within in archives(link):
            try:
                return await self._fetch(address, _LARGEST_REPOSITORY), within
            except AppError as error:
                if error.code is not ErrorCode.PAGE_MISSING:
                    raise
        raise AppError(404, ErrorCode.PAGE_MISSING)

    async def _page_at(self, order: Order, link: Link) -> Reading:
        """A page, or whatever file an address leads to."""
        order.report("fetching", None)
        fetched = await self._fetch(link.source or link.address)
        try:
            if fetched.is_page:
                return await self._web_page(order, fetched)
            name = clean_name(PurePosixPath(unquote(urlsplit(fetched.address).path)).name)
            kept = await asyncio.to_thread(self._folder.keep, fetched.file, order.source_id, name)
        finally:
            fetched.file.discard()
        if recognise(fetched.file.head) == "media":
            raise IsRecording(kept, fetched.file.size, name)
        reading = await self._file(
            replace(order, kind="document", name=name), self._folder.file(order.source_id, kept)
        )
        reading.original, reading.size = kept, fetched.file.size
        reading.name = reading.name or name
        reading.version = reading.version or fetched.modified
        reading.address = None if link.source else fetched.address
        return reading

    async def _web_page(self, order: Order, first: Fetched) -> Reading:
        async def read_page(fetched: Fetched) -> dict[str, Any]:
            found, _ = await extract_file(fetched.file.path, "page", charset=fetched.charset)
            return found

        async def visit(address: str) -> tuple[Fetched, dict[str, Any]]:
            fetched = await self._fetch(address, LARGEST_PAGE)
            try:
                if not fetched.is_page:
                    raise AppError(415, ErrorCode.FILE_UNSUPPORTED)
                return fetched, await read_page(fetched)
            finally:
                fetched.file.discard()

        found = await read_page(first)
        site = Site([SitePage("", first.address, found)])
        if order.wishes.follow:
            site = await walk(first, found, visit, self._fetch, partial(order.report, "fetching"))
        order.report("reading", None)
        pieces: list[Piece] = []
        for page in site.pages:
            for piece in await asyncio.to_thread(cut, page.found["text"], paged=False):
                pieces.append(replace(piece, path=page.path or None))
        unseen = sum(page.found["unseen"] for page in site.pages)
        gaps = gap("file", "unreachable", len(site.failed), site.failed)
        gaps += gap("file", "too_many", len(site.left), site.left)
        gaps += gap("picture", "not_seen", unseen)
        return Reading(
            pieces,
            gaps=gaps,
            kind="page",
            name=found["title"],
            author=found["author"],
            address=first.address,
            version=found["version"] or first.modified,
            media_type=found["media_type"],
            size=first.file.size,
            language=own_language("\n".join(page.found["text"][:8000] for page in site.pages[:5]), found["language"]),
            files=len(site.pages) if len(site.pages) > 1 else None,
            text_chars=sum(page.found["text_chars"] for page in site.pages),
        )

    # Files

    async def _file(self, order: Order, path: Path) -> Reading:
        order.report("reading", None)
        found, payload = await extract_file(
            path, on_progress=lambda done, total: order.report("reading", done / total if total else None)
        )
        if found["kind"] == "image":
            return await self._picture(order, found, payload)
        if found["kind"] == "repository":
            return await asyncio.to_thread(_repository, found)
        return await self._document(order, path, found, _unpack(payload, found.get("pictures") or []))

    async def _document(self, order: Order, path: Path, found: dict[str, Any], insets: list[bytes]) -> Reading:
        text, pages = str(found["text"]), found["pages"]
        chapters = [(str(chapter["title"]), int(chapter["page"])) for chapter in found["chapters"]]
        if found["media_type"] == "text/plain" and is_code(order.name):
            pieces = await asyncio.to_thread(cut_code, text)
        else:
            pieces = await asyncio.to_thread(cut, text, paged=pages is not None, chapters=chapters)
        gaps = gap_of_pages("damaged", found["damaged"], "page" if pages else "text")
        reading = Reading(
            pieces,
            gaps=gaps,
            kind="document" if order.kind != "explanation" else None,
            name=found["title"] if found["media_type"] in _TRUE_TITLES and order.kind == "document" else None,
            author=found["author"],
            version=found["version"],
            media_type=found["media_type"],
            pages=pages,
            text_chars=found["text_chars"],
        )
        if insets:
            await self._look_at_insets(order, reading, insets, chapters)
        if found["empty"] or found["pictured"]:
            await self._look_at_pages(order, path, reading, found["empty"], found["pictured"], chapters)
        reading.gaps += gap("picture", "not_seen", found["unseen"])
        if not reading.pieces:
            raise AppError(422, reading.trouble or ErrorCode.FILE_NO_TEXT)
        reading.language = own_language("".join(piece.text for piece in reading.pieces[:60]), found["language"])
        return reading

    # Looking at pages and pictures

    async def _look_at_pages(
        self,
        order: Order,
        path: Path,
        reading: Reading,
        empty: Sequence[int],
        pictured: Sequence[int],
        chapters: Sequence[tuple[str, int]],
    ) -> None:
        """Pages without text, and those with pictures beside it. What they say is put in at their places."""
        by = await self._looking.seer(order) if order.wishes.look and PDFTOPPM is not None else None
        # Only PDF files can be drawn. A slide without words has at most its pictures, which are looked at anyway.
        if by is None or reading.media_type != "application/pdf":
            reading.gaps += gap_of_pages("no_text", empty) + gap_of_pages("not_seen", pictured, "picture")
            if order.wishes.look and empty and by is None:
                reading.trouble = ErrorCode.NO_SIGHT
            return

        async def draw(number: int) -> Image | None:
            found, data = await extract(await draw_page(path, number))
            return None if found["blank"] else Image(found["media_type"], data)

        looks: dict[int, Look] = {number: "page" for number in empty}
        looks |= {number: "figures" for number in pictured}
        looked = await self._looking.look(order, by, sorted(looks.items()), draw)
        reading.trouble = reading.trouble or looked.trouble
        for number, seen in sorted(looked.seen.items()):
            heading = next((title for title, page in reversed(chapters) if page <= number), None)
            reading.pieces += [
                replace(piece, page=number, heading=heading or piece.heading, origin="seen")
                for piece in (cut(seen.text, paged=False) if seen.text else [])
            ]
        # The text of a page comes before what its pictures show.
        reading.pieces.sort(key=lambda piece: piece.page or 0)
        for why, numbers in (("unclear", looked.unclear), ("not_seen", looked.missed), ("too_many", looked.left)):
            reading.gaps += gap_of_pages(why, [number for number in numbers if looks[number] == "page"])
            reading.gaps += gap_of_pages(why, [number for number in numbers if looks[number] == "figures"], "picture")

    async def _look_at_insets(
        self, order: Order, reading: Reading, insets: Sequence[bytes], chapters: Sequence[tuple[str, int]]
    ) -> None:
        """The pictures inside of a document. Each has a mark in the text, where its description belongs."""
        ready: dict[int, tuple[Image, dict[str, Any]]] = {}

        async def prepare(number: int) -> Image | None:
            try:
                found, data = await extract(insets[number - 1])
            except AppError:
                return None  # A damaged picture says nothing.
            if found["blank"]:
                return None
            ready[number] = Image(found["media_type"], data), found
            return ready[number][0]

        by = await self._looking.seer(order) if order.wishes.look else None
        numbers = range(1, len(insets) + 1)
        looked = Looked(missed=list(numbers))
        if by is not None:
            wanted: list[tuple[int, Look]] = [(number, "inset") for number in numbers]
            looked = await self._looking.look(order, by, wanted, prepare)
        reading.trouble = reading.trouble or looked.trouble
        pieces: list[Piece] = []
        for piece in reading.pieces:
            marks = [mark for mark in MARK.finditer(piece.text) if int(mark[1]) <= len(insets)]
            text = piece.text
            for mark in reversed(marks):
                text = text[: mark.start()] + text[mark.end() :]
            if text.strip():
                pieces.append(replace(piece, text=text))
            for mark in marks:
                number = int(mark[1])
                seen = looked.seen.get(number)
                if seen is None or not seen.text or number not in ready:
                    continue
                heading = None if chapters else heading_in(piece.text[: mark.start()])
                image, about = ready[number]
                said = [
                    replace(part, page=piece.page, heading=heading or piece.heading, origin="seen")
                    for part in cut(seen.text, paged=False)
                ]
                pieces += said
                size = about["width"], about["height"]
                shown = Shown(new_id(), image.media_type, *size, page=piece.page, says=said[0])
                await self._looking.keep(order, shown, image.data)
                reading.pictures.append(shown)
        reading.pieces = pieces
        reading.gaps += gap("picture", "unclear", len(looked.unclear))
        reading.gaps += gap("picture", "not_seen", len(looked.missed)) + gap("picture", "too_many", len(looked.left))

    async def _picture(self, order: Order, found: dict[str, Any], data: bytes) -> Reading:
        """A picture on its own: a diagram, a photo of a page, a drawing."""
        by = await self._looking.seer(order)
        if by is None:
            raise AppError(422, ErrorCode.NO_SIGHT)
        seen = await self._looking.look_once(order, by, Image(found["media_type"], data))
        if not seen.text:
            raise AppError(422, ErrorCode.FILE_NO_TEXT, "nothing can be made out")
        pieces = [replace(piece, origin="seen") for piece in cut(seen.text, paged=False)]
        shown = Shown(new_id(), found["media_type"], found["width"], found["height"], says=pieces[0])
        await self._looking.keep(order, shown, data)
        return Reading(
            pieces,
            pictures=[shown],
            gaps=gap("picture", "unclear", int(seen.unclear)),
            kind="picture",
            media_type=found["media_type"],
            language=own_language(seen.text),
        )


def _head_of(path: Path) -> bytes:
    with path.open("rb") as file:
        return file.read(HEAD)


def _unpack(payload: bytes, sizes: Sequence[int]) -> list[bytes]:
    parts = []
    at = 0
    for size in sizes:
        parts.append(payload[at : at + size])
        at += size
    return parts


def _repository(found: dict[str, Any]) -> Reading:
    """Source code, or any other archive of text files."""
    pieces: list[Piece] = []
    for file in found["files"]:
        path, text = file["path"], file["text"]
        pieces += cut_code(text, path) if is_code(path) else cut(text, paged=False, path=path)
    counts = found["skipped_count"]
    gaps = [one for why, names in found["skipped"].items() for one in gap("file", why, counts[why], names)]
    prose = "\n".join(file["text"][:4000] for file in found["files"] if not is_code(file["path"]))
    return Reading(
        pieces,
        gaps=gaps,
        kind="repository",
        media_type=found["media_type"],
        version=found["version"],
        files=len(found["files"]),
        language=own_language(prose),
    )
