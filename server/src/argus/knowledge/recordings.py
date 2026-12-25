"""Recordings: what is said in them is written down, and what they show is looked at.

A small copy of the sound is kept, and a picture of each thing that a video shows. The recording itself is not: it
can be as large as a film, and the user has it anyway.
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import replace
from functools import partial
from itertools import pairwise
from pathlib import Path

from ..common import new_id
from ..errors import AppError, ErrorCode
from ..files import media
from ..files.extract import extract
from ..files.moments import Moment
from ..links import youtube
from ..providers.base import Image
from ..speech.listen import NOTES, Heard, Listener
from .folder import Folder
from .looking import Looked, Looking
from .order import Order, gap, gap_of_times, own_language
from .passages import Piece, Said, cut, cut_speech
from .sources import SOUND, Film, Reading, Shown

log = logging.getLogger(__name__)

_SAMPLES = "samples.raw"
_AT_ONCE = 3


class Recordings:
    def __init__(self, folder: Folder, looking: Looking, listener: Listener) -> None:
        self._folder = folder
        self._looking = looking
        self._listener = listener

    async def file(self, order: Order, path: Path) -> Reading:
        about = await media.probe(path)
        if not (about.has_sound or about.has_picture):
            raise AppError(415, ErrorCode.FILE_UNSUPPORTED)
        order.report("reading", None)
        heard, film = Heard(), order.film
        again = path.name == SOUND
        with self._folder.workplace() as place:
            if about.has_sound and not again:
                self._folder.need_room(about.duration_ms * 5)
                await media.keep_sound(path, place, SOUND, about.duration_ms)
            if about.has_sound:
                heard = await self._listen(order, path, place, about.duration_ms)
            if about.has_picture:
                film = await self._take_pictures(order, path, about.duration_ms)
            reading = await self._put_together(order, heard, film, about.duration_ms)
            if about.has_sound and not again:
                await asyncio.to_thread(self._folder.move, place / SOUND, order.source_id)
        reading.kind = "video" if about.has_picture or (again and order.kind == "video") else "audio"
        reading.author = about.author
        # From here on the copy of the sound stands for the recording. A silent film stays as it is.
        reading.original = SOUND if about.has_sound else None
        return reading

    async def online(self, order: Order, address: str) -> Reading:
        """A video on YouTube. Nothing of it is kept but words, and pictures of what it shows."""
        order.report("fetching", None)
        with self._folder.workplace() as place:
            video = await youtube.look_up(address, place)
            captions = await youtube.captions(video, place, order.wishes.spoken)
            if captions is not None:
                heard = Heard(captions.said, captions.language)
            else:
                sound = await youtube.fetch(video, "sound", place, partial(order.report, "fetching"))
                heard = await self._listen(order, sound, place, video.duration_ms)
            film, unseen = Film(), True
            if order.wishes.look and await self._looking.seer(order) is not None:
                order.report("fetching", None)
                try:
                    path = await youtube.fetch(video, "picture", place, partial(order.report, "fetching"))
                    film, unseen = await self._take_pictures(order, path, video.duration_ms), False
                except AppError as error:
                    log.info("The pictures of a video could not be fetched: %s", error)
            reading = await self._put_together(order, heard, film, video.duration_ms, video.chapters)
        if unseen:
            reading.gaps += gap_of_times("not_seen", [(0, video.duration_ms)])
        reading.kind = "video"
        reading.name, reading.author, reading.version = video.title, video.author, video.published
        return reading

    # Listening

    async def _listen(self, order: Order, path: Path, place: Path, duration_ms: int) -> Heard:
        self._folder.need_room(duration_ms * media.RATE * 2 // 1000)
        await media.write_samples(path, place, _SAMPLES, duration_ms)
        order.report("listening", 0)
        try:
            return await self._listener.listen(
                place / _SAMPLES,
                self._folder.of(order.source_id) / NOTES,
                # What was heard before counts as long as it is the same recording.
                about=path.name if order.address is None else order.address,
                spoken=order.wishes.spoken,
                policy=order.speech,
                report=partial(order.report, "listening"),
            )
        finally:
            (place / _SAMPLES).unlink(missing_ok=True)

    # Looking

    async def _take_pictures(self, order: Order, path: Path, duration_ms: int) -> Film:
        order.report("looking", None)
        moments, more = await media.moments(path, duration_ms)
        slots = asyncio.Semaphore(_AT_ONCE)

        async def take(moment: Moment) -> Shown | None:
            async with slots:
                try:
                    found, data = await extract(await media.take_picture(path, moment.look_ms))
                except AppError as error:
                    log.info("A picture of a video could not be taken: %s", error)
                    return None
                if found["blank"]:
                    return None
                size = found["width"], found["height"]
                shown = Shown(new_id(), found["media_type"], *size, at_ms=moment.at_ms)
                await self._looking.keep(order, shown, data)
                return shown

        taken = await asyncio.gather(*(take(moment) for moment in moments))
        return Film([shown for shown in taken if shown is not None], more)

    async def _look_at(self, order: Order, film: Film) -> Looked:
        by = await self._looking.seer(order) if order.wishes.look and film.pictures else None
        if by is None:
            return Looked(missed=list(range(len(film.pictures))))

        async def picture_of(number: int) -> Image:
            return await self._looking.kept(order, film.pictures[number])

        return await self._looking.look(order, by, [(n, "moment") for n in range(len(film.pictures))], picture_of)

    # Together

    async def _put_together(
        self,
        order: Order,
        heard: Heard,
        film: Film,
        duration_ms: int,
        chapters: Sequence[tuple[str, int]] = (),
    ) -> Reading:
        """Passages in the order of time: what is said, and between them what is shown."""
        looked = await self._look_at(order, film)
        pieces = _in_chapters(heard.said, chapters)
        pictures: list[Shown] = []
        ends = [*(picture.at_ms or 0 for picture in film.pictures[1:]), duration_ms]
        for number, picture in enumerate(film.pictures):
            seen = looked.seen.get(number)
            if seen is not None and seen.readable and not seen.text:
                continue  # Somebody who speaks, or a logo.
            start = picture.at_ms or 0
            says = [
                replace(
                    piece,
                    heading=piece.heading or _heading_at(chapters, start),
                    start_ms=start,
                    end_ms=max(start, ends[number]),
                    origin="seen",
                )
                for piece in (cut(seen.text, paged=False) if seen else [])
            ]
            pieces += says
            pictures.append(replace(picture, says=says[0] if says else None))
        if not pieces:
            raise AppError(422, looked.trouble or ErrorCode.NO_SPEECH)
        pieces.sort(key=lambda piece: piece.start_ms or 0)
        gaps = gap_of_times("unclear", heard.unclear)
        gaps += gap("picture", "unclear", len(looked.unclear)) + gap("picture", "not_seen", len(looked.missed))
        gaps += gap("picture", "too_many", film.more + len(looked.left))
        return Reading(
            pieces,
            pictures=pictures,
            gaps=gaps,
            language=heard.language or own_language("".join(piece.text for piece in pieces[:60])),
            duration_ms=duration_ms,
            trouble=looked.trouble,
        )


def _heading_at(chapters: Sequence[tuple[str, int]], at_ms: int) -> str | None:
    return next((title for title, start in reversed(chapters) if start <= at_ms), None)


def _in_chapters(said: Sequence[Said], chapters: Sequence[tuple[str, int]]) -> list[Piece]:
    """No passage goes over the border between two chapters."""
    if not chapters:
        return cut_speech(said)
    edges = [0, *(start for _, start in chapters[1:]), 1 << 62]
    return [
        replace(piece, heading=_heading_at(chapters, piece.start_ms or 0))
        for start, end in pairwise(edges)
        for piece in cut_speech([one for one in said if start <= one.start_ms < end])
    ]
