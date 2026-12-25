"""Everything that learning takes time for. It goes on in the background and never holds up an answer.

What there is to do is written in the database (`works`), so nothing is lost when the server ends. Recordings are
read one at a time, because writing down speech keeps the whole computer busy. Everything else has its own lanes, so
that a page does not have to wait for a lecture.
"""

import asyncio
import errno
import logging
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from .. import choices
from ..common import Connection, new_id
from ..db import Database
from ..errors import AppError, ErrorCode, ProviderError
from ..files.extract import extract
from ..files.kinds import is_film, recognise
from ..files.media import draw_page
from ..files.store import clean_name
from ..journal import write
from ..links.addresses import understand
from ..providers.registry import Registry
from ..schemas import (
    Actor,
    NewExplanation,
    NewLink,
    NewNote,
    Note,
    NoteChange,
    ReadingWishes,
    Source,
    SourceChange,
    SourceKind,
    SpeechPolicy,
    Stage,
    StudyWishes,
    Task,
    WorkState,
)
from ..speech.listen import NOTES, Listener
from ..speech.models import USUAL
from . import notes, quizzes, sources, works
from .asking import Asking
from .compare import any_hidden, compare, not_compared
from .examining import Examiner
from .folder import Folder, digest_of
from .looking import Looking
from .order import Order
from .reading import IsRecording, Reader
from .recordings import Recordings
from .sight import MEMO
from .study import study
from .vectors import Meaning

log = logging.getLogger(__name__)

_RECORDINGS: tuple[SourceKind, ...] = ("audio", "video")
_OTHERS: tuple[SourceKind, ...] = ("document", "picture", "page", "repository", "explanation")
#: Seconds to wait for more before something is compared.
_PAUSE = 3.0
_NO_ROOM = (errno.ENOSPC, errno.EDQUOT)


class _NoLongerWanted(Exception):
    """The work was stopped, or its source deleted, while the result was on its way."""


@dataclass(slots=True)
class _Lane:
    """Does one piece of work after the other."""

    task: Task
    kinds: Sequence[SourceKind]
    due: asyncio.Event = field(default_factory=asyncio.Event)


@dataclass(frozen=True, slots=True)
class _Current:
    source_id: str
    task: asyncio.Task[None]


def kind_of(head: bytes) -> SourceKind:
    """What a file is, as far as its first bytes tell. Reading it can show that it is something else."""
    match recognise(head):
        case "unknown":
            raise AppError(415, ErrorCode.FILE_UNSUPPORTED)
        case "picture":
            return "picture"
        case "media":
            return "video" if is_film(head) else "audio"
        case _:
            return "document"


class Learning:
    def __init__(self, database: Database, registry: Registry, root: Path, listener: Listener) -> None:
        self.folder = Folder(root)
        self.asking = Asking(database, registry)
        self.listener = listener
        self._database = database
        looking = Looking(self.folder, self.asking)
        self._reader = Reader(self.folder, looking, Recordings(self.folder, looking, listener))
        self.meaning = Meaning(database, registry, self.asking)
        self.examiner = Examiner(self.asking, self.near)
        self._lanes = [
            _Lane("read", _RECORDINGS),
            _Lane("read", _OTHERS),
            _Lane("read", _OTHERS),
            _Lane("study", (*_RECORDINGS, *_OTHERS)),
        ]
        #: Set when the user has written something that nobody has compared with the sources yet.
        self._own_words = asyncio.Event()
        self._comparing = asyncio.Lock()
        self._workers: list[asyncio.Task[None]] = []
        self._current: dict[str, _Current] = {}

    # From the start of the server to its end

    async def open(self) -> None:
        def start(db: Connection) -> set[str]:
            works.recover(db)
            return {row["id"] for row in db.execute("SELECT id FROM sources")}

        await asyncio.to_thread(self.folder.open)
        known = await self._database.run(start)
        await asyncio.to_thread(self.folder.drop_unknown, known)
        self._workers = [
            asyncio.create_task(self._look_after(lane), name=f"learning-{lane.task}") for lane in self._lanes
        ]
        self.meaning.forget()
        self._workers += [
            asyncio.create_task(self._compare_own_words(), name="learning-compare"),
            asyncio.create_task(self.meaning.look_after(), name="learning-meaning"),
        ]

    async def close(self) -> None:
        """What goes on now begins again after the next start."""
        workers, self._workers = self._workers, []
        for worker in workers:
            worker.cancel()
        if workers:
            await asyncio.wait(workers)
        await self.meaning.close()

    def _wake(self) -> None:
        for lane in self._lanes:
            lane.due.set()

    # Working

    async def _look_after(self, lane: _Lane) -> None:
        while True:
            lane.due.clear()
            try:
                job = await self._database.run(partial(works.next_one, task=lane.task, kinds=lane.kinds))
            except Exception:
                log.exception("The list of work could not be read")
                await asyncio.sleep(10)
                continue
            if job is None:
                await lane.due.wait()
                continue
            task = asyncio.create_task(self._carry_out(job), name=f"{job.task}-{job.source_id}")
            self._current[job.id] = _Current(job.source_id, task)
            try:
                await asyncio.wait({task})
            except asyncio.CancelledError:
                task.cancel()
                await asyncio.wait({task})
                raise
            finally:
                self._current.pop(job.id, None)
                works.running.pop(job.id, None)

    async def _carry_out(self, job: works.Job) -> None:
        """One piece of work, whatever becomes of it. Whoever cancels it decides what happens to it then."""
        state: WorkState = "failed"
        error: ErrorCode | None = None
        detail = ""
        try:
            await (self._read(job) if job.task == "read" else self._study(job))
            return
        except _NoLongerWanted:
            return
        except (AppError, ProviderError) as failure:
            error, detail = failure.code, failure.detail
            log.info("Work on source %s failed: %s", job.source_id, failure)
        except OSError as failure:
            error = ErrorCode.DISK_FULL if failure.errno in _NO_ROOM else ErrorCode.INTERNAL
            log.exception("Work on source %s failed", job.source_id)
        except Exception:
            error = ErrorCode.INTERNAL
            log.exception("Work on source %s failed", job.source_id)
        await self._database.run(partial(works.finish, work_id=job.id, state=state, error=error, detail=detail))
        if job.task == "read":
            await self._tidy(job.source_id, unfinished=True)

    async def _read(self, job: works.Job) -> None:
        wishes = works.known_wishes(job.wishes, ReadingWishes)

        def look_up(db: Connection) -> tuple[Source, str | None, SpeechPolicy, sources.Film]:
            return (
                sources.source(db, job.source_id),
                sources.original(db, job.source_id),
                choices.read(db, USUAL),
                sources.film(db, job.source_id),
            )

        source, original, speech, film = await self._database.run(look_up)

        def report(stage: Stage, share: float | None) -> None:
            works.running[job.id] = works.Progress(stage, share)

        report("reading", None)
        order = Order(
            source_id=source.id,
            kind=source.kind,
            name=source.name,
            address=source.address,
            original=self.folder.file(source.id, original) if original else None,
            wishes=wishes,
            private=source.local_only,
            report=report,
            speech=speech,
            film=film,
        )
        try:
            found = await self._reader.read(order)
        except IsRecording as link:
            await self._hand_over(job, link)
            return
        report("storing", None)

        def save(db: Connection) -> None:
            sources.fill(db, job.source_id, found)
            notes.reattach(db, job.source_id)
            quizzes.reattach(db, job.source_id)
            if not works.finish(db, job.id, "done", found.trouble):
                raise _NoLongerWanted
            if wishes.study:
                sources.ask_to_study(
                    db, job.source_id, StudyWishes(model=wishes.model, language=wishes.language, all=False)
                )

        await self._database.run(save)
        self.meaning.forget()
        self.meaning.wake()
        self._wake()
        await self._tidy(job.source_id, unfinished=found.trouble is not None or _more_to_see(found))

    async def _hand_over(self, job: works.Job, link: IsRecording) -> None:
        """A recording that was found behind an address waits its turn among the others."""

        def work(db: Connection) -> None:
            sources.note_recording(db, job.source_id, link.original, link.size, link.name)
            works.put_back(db, job.source_id)

        await self._database.run(work)
        self._wake()

    async def _study(self, job: works.Job) -> None:
        wished = works.known_wishes(job.wishes, StudyWishes)
        source = await self._database.run(partial(sources.source, source_id=job.source_id))

        def report(stage: Stage, share: float | None) -> None:
            works.running[job.id] = works.Progress(stage, share)

        report("studying", None)
        by = await self.asking.find(wished.model, private=source.local_only)
        await self._database.run(partial(works.note_model, work_id=job.id, model=by.model.id))
        learned, trouble = await study(
            self.asking, by, job, source.name, wished.language, partial(report, "studying")
        )
        if learned:
            details = [("count", None, str(learned)), ("model", None, by.model.label)]
            await self._database.run(
                partial(write, actor="zehn", action="notes_suggested", subject=source.name, details=details)
            )
        report("comparing", None)
        async with self._comparing:
            near = await self.meaning.like(partial(not_compared, private=by.local))
            await compare(self.asking, by, wished.language, near=near, report=partial(report, "comparing"))
        await self._database.run(partial(works.finish, work_id=job.id, state="done", error=trouble))

    async def _compare_own_words(self) -> None:
        """What the user writes or corrects can contradict a source, or agree with it."""
        while True:
            await self._own_words.wait()
            await asyncio.sleep(_PAUSE)  # Often there is more to come.
            self._own_words.clear()
            try:
                await self.compare()
            except ProviderError as error:
                log.info("Statements could not be compared: %s", error)
            except Exception:
                log.exception("Statements could not be compared")

    async def compare(self) -> None:
        """Compares what has not been compared yet: as far as the usual model may see it, and the rest on this
        computer, if there is a model.
        """
        language = await self._database.run(works.last_language)
        async with self._comparing:
            by = await self.asking.find(None, private=False)
            near = await self.meaning.like(partial(not_compared, private=by.local))
            await compare(self.asking, by, language, near=near)
            if not by.local and await self._database.run(any_hidden):
                try:
                    by = await self.asking.find(None, private=True)
                except ProviderError:
                    return
                near = await self.meaning.like(partial(not_compared, private=True))
                await compare(self.asking, by, language, near=near)

    async def _tidy(self, source_id: str, *, unfinished: bool) -> None:
        """Deletes files that a source no longer needs. What models saw and heard is kept until all of it is read."""
        try:
            wanted = await self._database.run(partial(sources.files_of, source_id=source_id))
        except AppError:
            return  # It was deleted in the meantime.
        await asyncio.to_thread(self.folder.tidy, source_id, wanted | ({MEMO, NOTES} if unfinished else set()))

    # What the user asks for

    async def add_file(self, name: str, pieces: AsyncIterator[bytes], wishes: ReadingWishes) -> Source:
        arrived = await self.folder.receive(pieces)
        source_id = new_id()
        try:
            kind = kind_of(arrived.head)
            kept = await asyncio.to_thread(self.folder.keep, arrived, source_id, name)
            source = await self._database.run(
                partial(
                    sources.begin,
                    kind=kind,
                    name=clean_name(name),
                    digest=arrived.digest,
                    wishes=wishes,
                    source_id=source_id,
                    size=arrived.size,
                    original=kept,
                )
            )
        except BaseException:
            arrived.discard()
            self.folder.drop(source_id)
            raise
        self._wake()
        return source

    async def add_explanation(self, new: NewExplanation) -> Source:
        """What the user says in their own words is kept as a file like everything else."""
        data = new.text.encode()
        source_id, kept = new_id(), "original.md"
        await asyncio.to_thread(self.folder.write, source_id, kept, data)
        try:
            source = await self._database.run(
                partial(
                    sources.begin,
                    kind="explanation",
                    name=new.name,
                    digest=digest_of(data),
                    wishes=new,
                    source_id=source_id,
                    size=len(data),
                    media_type="text/markdown",
                    original=kept,
                )
            )
        except BaseException:
            self.folder.drop(source_id)
            raise
        self._wake()
        return source

    async def add_link(self, new: NewLink, actor: Actor = "user") -> Source:
        """Something on the web. It is fetched in the background."""
        link = understand(new.address)
        source = await self._database.run(
            partial(
                sources.begin,
                kind=link.kind,
                name=link.name,
                digest=digest_of(link.address.encode()),
                wishes=new,
                address=link.address,
                actor=actor,
            )
        )
        self._wake()
        return source

    async def replace_file(self, source_id: str, name: str, pieces: AsyncIterator[bytes]) -> Source:
        """A new version of a source. What was read before stays until the new one has been read."""
        before = await self._database.run(partial(sources.source, source_id=source_id))
        arrived = await self.folder.receive(pieces)
        try:
            kind = kind_of(arrived.head)
            if before.kind == "explanation" and kind == "document":
                kind = "explanation"
            await self.stop(source_id)
            kept = await asyncio.to_thread(self.folder.keep, arrived, source_id, name)

            def work(db: Connection) -> Source:
                sources.set_original(db, source_id, arrived.digest, kept, size=arrived.size, kind=kind)
                return sources.ask_to_read(db, source_id)

            source = await self._database.run(work)
        except BaseException:
            arrived.discard()
            raise
        self._wake()
        return source

    async def read_again(self, source_id: str, wishes: ReadingWishes | None) -> Source:
        source = await self._database.run(partial(sources.ask_to_read, source_id=source_id, wishes=wishes))
        self._wake()
        return source

    async def stop(self, source_id: str | None = None) -> None:
        """Ends the work for one source, or for all of them."""
        await self._database.run(partial(works.stop, source_id=source_id))
        await self._end(source_id)

    async def _end(self, source_id: str | None) -> None:
        tasks = {one.task for one in self._current.values() if source_id in (None, one.source_id)}
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks)

    async def change(self, source_id: str, wanted: SourceChange) -> Source:
        source = await self._database.run(partial(sources.change, source_id=source_id, wanted=wanted))
        if wanted.local_only:
            # A model elsewhere may be working on it right now. It begins again with one that may see it.
            await self._end(source_id)
            await self._database.run(partial(works.put_back, source_id=source_id))
            self._wake()
        return source

    async def delete(self, source_id: str) -> None:
        def work(db: Connection) -> None:
            topics = notes.topics_of(db, source_id)
            sources.delete(db, source_id)
            notes.drop_empty(db, topics)

        await self.stop(source_id)
        await self._database.run(work)
        self.meaning.forget()
        await asyncio.to_thread(self.folder.drop, source_id)
        await self._database.scrub()

    async def page(self, source_id: str, number: int) -> tuple[str, bytes]:
        """A page of a PDF file as it looks, drawn anew each time."""
        name = await self._database.run(partial(sources.original, source_id=source_id))
        if name is None or not name.endswith(".pdf"):
            raise AppError(404, ErrorCode.NOT_FOUND, "page")
        found, data = await extract(await draw_page(self.folder.file(source_id, name), number))
        return str(found["media_type"]), data

    # What was learned

    async def study(self, source_id: str, wishes: StudyWishes) -> Source:
        source = await self._database.run(partial(sources.ask_to_study, source_id=source_id, wishes=wishes))
        self._wake()
        return source

    async def add_note(self, new: NewNote) -> Note:
        note = await self._database.run(partial(notes.add_own, new=new))
        self._own_words.set()
        return note

    async def change_note(self, note_id: str, wanted: NoteChange) -> Note:
        note = await self._database.run(partial(notes.change, note_id=note_id, wanted=wanted))
        if wanted.text is not None:
            self._own_words.set()
        return note

    # For answers

    async def near(self, question: str) -> dict[int, float]:
        """Passages that mean something similar, each with how strong this is."""
        return await self.meaning.near(question)

    def step_aside(self) -> None:
        self.asking.step_aside()

    def resume(self) -> None:
        self.asking.resume()


def _more_to_see(found: sources.Reading) -> bool:
    return any(gap.why == "too_many" and gap.what in ("page", "picture") for gap in found.gaps)
