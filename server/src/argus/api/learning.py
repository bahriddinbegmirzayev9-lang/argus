"""The Learning Center: sources, what is being done with them, and what was learned."""

from collections.abc import AsyncIterator
from pathlib import PurePath
from typing import Annotated
from urllib.parse import unquote

from fastapi import APIRouter, Header, Path, Query, Request
from fastapi.responses import FileResponse, Response

from ..common import Connection
from ..knowledge import abilities, finding, notes, quizzes, sources, works
from ..knowledge.folder import LARGEST
from ..schemas import (
    Abilities,
    ActiveWork,
    Id,
    Judged,
    LearnedOverview,
    LibrarySearch,
    NewAnswer,
    NewExplanation,
    NewLink,
    NewNote,
    NewQuiz,
    NewSubject,
    NewTopic,
    Note,
    NoteChange,
    NoteChoice,
    NoteDecision,
    Quiz,
    QuizSummary,
    QuizTaker,
    ReadingWishes,
    Source,
    SourceChange,
    SourceText,
    SpeechPolicy,
    StudyWishes,
    TopicChange,
)
from ..security import Uploads
from ..services import InServices
from .conversations import InPath
from .files import UPLOAD

router = APIRouter()

#: Addresses that take files of any size. They are written to the disk while they arrive.
UPLOADS = Uploads(r"/api/sources/(?:file|[0-9a-f]{16}/file)", LARGEST)

type InQuery = Annotated[Id | None, Query()]
type FileName = Annotated[str, Header(alias="x-file-name", max_length=2000)]

_PRIVATE = {"cache-control": "private, no-store"}
_LASTING = {"cache-control": "private, max-age=31536000, immutable"}


# Sources


@router.get("/sources")
async def list_sources(services: InServices) -> list[Source]:
    """All of them, the newest first."""
    return await services.database.run(sources.sources)


@router.post("/sources/file", status_code=201, openapi_extra=UPLOAD)
async def add_file(
    request: Request, name: FileName, wishes: Annotated[ReadingWishes, Query()], services: InServices
) -> Source:
    """The body is the file itself. Its name is percent-encoded in a header. It is read in the background."""
    return await services.learning.add_file(unquote(name), _body(request), wishes)


@router.post("/sources/link", status_code=201)
async def add_link(new: NewLink, services: InServices) -> Source:
    """A page, a site, a video on YouTube, a public repository on GitHub, or a file on the web."""
    return await services.learning.add_link(new)


@router.post("/sources/text", status_code=201)
async def add_explanation(new: NewExplanation, services: InServices) -> Source:
    """Something the user explains in their own words."""
    return await services.learning.add_explanation(new)


@router.get("/sources/search")
async def search_library(q: Annotated[str, Query(max_length=200)], services: InServices) -> LibrarySearch:
    near = await services.learning.near(q)

    def work(db: Connection) -> LibrarySearch:
        return LibrarySearch(sources=finding.search(db, q, near), notes=notes.search(db, q), by_meaning=bool(near))

    return await services.database.run(work)


@router.get("/sources/{source_id}")
async def read_source(source_id: InPath, services: InServices) -> SourceText:
    """With its whole text."""
    return await services.database.run(lambda db: sources.read(db, source_id))


@router.patch("/sources/{source_id}")
async def change_source(source_id: InPath, wanted: SourceChange, services: InServices) -> Source:
    return await services.learning.change(source_id, wanted)


@router.delete("/sources/{source_id}", status_code=204)
async def delete_source(source_id: InPath, services: InServices) -> None:
    """With everything that was learned from it."""
    await services.learning.delete(source_id)


@router.put("/sources/{source_id}/file", openapi_extra=UPLOAD)
async def replace_file(source_id: InPath, request: Request, name: FileName, services: InServices) -> Source:
    """A new version. What was read before stays until the new one has been read."""
    return await services.learning.replace_file(source_id, unquote(name), _body(request))


@router.post("/sources/{source_id}/read")
async def read_again(source_id: InPath, services: InServices, wishes: ReadingWishes | None = None) -> Source:
    """Reads it once more, and fetches it again if it comes from the web. Without wishes as the last time."""
    return await services.learning.read_again(source_id, wishes)


@router.post("/sources/{source_id}/study")
async def study_source(source_id: InPath, wishes: StudyWishes, services: InServices) -> Source:
    """Has a model pick out what is worth learning. It becomes a draft, until the user approves it."""
    return await services.learning.study(source_id, wishes)


@router.post("/sources/{source_id}/stop")
async def stop_work(source_id: InPath, services: InServices) -> Source:
    await services.learning.stop(source_id)
    return await services.database.run(lambda db: sources.source(db, source_id))


@router.get("/work")
async def active_work(services: InServices) -> list[ActiveWork]:
    """What is being done now, and what waits."""

    def work(db: Connection) -> list[ActiveWork]:
        return [ActiveWork(source_id=source_id, work=one) for source_id, one in works.active(db)]

    return await services.database.run(work)


# What this computer can read


@router.get("/abilities")
async def list_abilities(services: InServices) -> Abilities:
    """Which kinds of sources can be read here, and with which models."""
    return await abilities.look(services.database, services.registry, services.learning)


@router.put("/abilities/speech")
async def choose_speech_models(wanted: SpeechPolicy, services: InServices) -> Abilities:
    """Which model writes down what is said, for each language. null means the usual one."""
    await abilities.choose_speech(services.database, services.learning, wanted)
    return await list_abilities(services)


@router.post("/abilities/meaning", status_code=202)
async def install_meaning(services: InServices) -> Abilities:
    """Fetches the model for searching by meaning from the internet. It is several hundred megabytes."""
    services.learning.meaning.install()
    return await list_abilities(services)


@router.delete("/abilities/meaning")
async def stop_installing(services: InServices) -> Abilities:
    """Ends the download. What has arrived is not fetched again the next time."""
    await services.learning.meaning.stop_installing()
    return await list_abilities(services)


# Files of a source


@router.get("/sources/{source_id}/original", response_class=Response)
async def get_original(source_id: InPath, services: InServices) -> Response:
    """The file as it was added. It is only ever saved, never shown: it could be a page with programs in it."""

    def work(db: Connection) -> tuple[str, str | None]:
        return sources.source(db, source_id).name, sources.original(db, source_id)

    name, kept = await services.database.run(work)
    path = services.learning.folder.file(source_id, kept or "-")
    suffix = PurePath(kept or "").suffix
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=name if name.lower().endswith(suffix) else name + suffix,
        headers=_PRIVATE,
    )


@router.get("/sources/{source_id}/sound", response_class=Response)
async def get_sound(source_id: InPath, services: InServices) -> Response:
    """The sound of a recording, to listen to."""
    path = services.learning.folder.file(source_id, sources.SOUND)
    return FileResponse(path, media_type="audio/ogg", headers=_PRIVATE)


@router.get("/sources/{source_id}/pictures/{picture_id}", response_class=Response)
async def get_picture(source_id: InPath, picture_id: InPath, services: InServices) -> Response:
    name, media_type = await services.database.run(lambda db: sources.picture_name(db, source_id, picture_id))
    return FileResponse(services.learning.folder.file(source_id, name), media_type=media_type, headers=_LASTING)


@router.get("/sources/{source_id}/pages/{number}", response_class=Response)
async def get_page(
    source_id: InPath, number: Annotated[int, Path(ge=1, le=100_000)], services: InServices
) -> Response:
    """A page of a PDF file as it looks."""
    media_type, data = await services.learning.page(source_id, number)
    return Response(data, media_type=media_type, headers=_PRIVATE)


# What was learned


@router.get("/learned")
async def learned(services: InServices) -> LearnedOverview:
    """Subjects with their topics, and what the sources contradict each other in."""
    return await services.database.run(notes.overview)


@router.get("/notes")
async def list_notes(
    services: InServices, source_id: InQuery = None, topic_id: InQuery = None, waiting: bool = False
) -> list[Note]:
    """Those of a source, of a topic, or all of them. What waits for a decision comes first, or is all there is."""
    return await services.database.run(
        lambda db: notes.notes(db, source_id=source_id, topic_id=topic_id, waiting=waiting)
    )


@router.get("/notes/{note_id}")
async def read_note(note_id: InPath, services: InServices) -> Note:
    return await services.database.run(lambda db: notes.note(db, note_id))


@router.post("/notes", status_code=201)
async def add_note(new: NewNote, services: InServices) -> Note:
    """What the user knows better. It counts at once, and what it corrects is no longer used."""
    return await services.learning.add_note(new)


@router.post("/notes/approve")
async def approve_notes(chosen: NoteChoice, services: InServices) -> int:
    return await services.database.run(lambda db: notes.approve(db, chosen.ids))


@router.post("/notes/delete")
async def delete_notes(chosen: NoteChoice, services: InServices) -> int:
    count = await services.database.run(lambda db: notes.delete(db, chosen.ids))
    await services.database.scrub()
    return count


@router.post("/notes/settle")
async def settle_conflict(decision: NoteDecision, services: InServices) -> LearnedOverview:
    """The user decides which of two sources is right."""

    def work(db: Connection) -> LearnedOverview:
        notes.settle(db, decision)
        return notes.overview(db)

    return await services.database.run(work)


@router.post("/notes/compare")
async def compare_notes(services: InServices) -> LearnedOverview:
    """Looks for contradictions among what has not been compared yet. Answers when it is done."""
    await services.learning.compare()
    return await services.database.run(notes.overview)


@router.patch("/notes/{note_id}")
async def change_note(note_id: InPath, wanted: NoteChange, services: InServices) -> Note:
    return await services.learning.change_note(note_id, wanted)


@router.post("/subjects", status_code=201)
async def add_subject(new: NewSubject, services: InServices) -> LearnedOverview:
    def work(db: Connection) -> LearnedOverview:
        notes.add_subject(db, new.name)
        return notes.overview(db)

    return await services.database.run(work)


@router.patch("/subjects/{subject_id}")
async def rename_subject(subject_id: InPath, wanted: NewSubject, services: InServices) -> LearnedOverview:
    def work(db: Connection) -> LearnedOverview:
        notes.rename_subject(db, subject_id, wanted.name)
        return notes.overview(db)

    return await services.database.run(work)


@router.delete("/subjects/{subject_id}")
async def delete_subject(subject_id: InPath, services: InServices) -> LearnedOverview:
    """With its topics and what was learned about them. The sources stay."""

    def work(db: Connection) -> LearnedOverview:
        notes.delete_subject(db, subject_id)
        return notes.overview(db)

    found = await services.database.run(work)
    await services.database.scrub()
    return found


@router.post("/topics", status_code=201)
async def add_topic(new: NewTopic, services: InServices) -> LearnedOverview:
    def work(db: Connection) -> LearnedOverview:
        notes.add_topic(db, new.subject_id, new.name)
        return notes.overview(db)

    return await services.database.run(work)


@router.patch("/topics/{topic_id}")
async def change_topic(topic_id: InPath, wanted: TopicChange, services: InServices) -> LearnedOverview:
    """Another name, another subject, or everything in it moved into another topic."""

    def work(db: Connection) -> LearnedOverview:
        notes.change_topic(db, topic_id, wanted)
        return notes.overview(db)

    return await services.database.run(work)


@router.delete("/topics/{topic_id}")
async def delete_topic(topic_id: InPath, services: InServices) -> LearnedOverview:
    def work(db: Connection) -> LearnedOverview:
        notes.delete_topic(db, topic_id)
        return notes.overview(db)

    found = await services.database.run(work)
    await services.database.scrub()
    return found


# Tests


@router.get("/quizzes")
async def list_quizzes(
    services: InServices, source_id: InQuery = None, topic_id: InQuery = None
) -> list[QuizSummary]:
    return await services.database.run(lambda db: quizzes.quizzes(db, source_id=source_id, topic_id=topic_id))


@router.post("/quizzes", status_code=201)
async def compose_quiz(wanted: NewQuiz, services: InServices) -> Quiz:
    """Has a model write questions about a source or a topic. This can take minutes on this computer."""
    return await services.learning.examiner.compose(wanted)


@router.get("/quizzes/{quiz_id}")
async def read_quiz(quiz_id: InPath, services: InServices) -> Quiz:
    """The answers of a question are shown once the user has answered it."""
    return await services.database.run(lambda db: quizzes.quiz(db, quiz_id))


@router.delete("/quizzes/{quiz_id}", status_code=204)
async def delete_quiz(quiz_id: InPath, services: InServices) -> None:
    await services.database.run(lambda db: quizzes.delete(db, quiz_id))
    await services.database.scrub()


@router.post("/quizzes/{quiz_id}/answers")
async def answer_question(quiz_id: InPath, given: NewAnswer, services: InServices) -> Judged:
    """Choices are compared here. Whether other answers are right, a model decides."""
    return await services.learning.examiner.answer(quiz_id, given)


@router.post("/quizzes/{quiz_id}/again")
async def begin_again(quiz_id: InPath, services: InServices) -> Quiz:
    def work(db: Connection) -> Quiz:
        quizzes.begin(db, quiz_id, "user", None)
        return quizzes.quiz(db, quiz_id)

    return await services.database.run(work)


@router.post("/quizzes/{quiz_id}/take")
async def take_quiz(quiz_id: InPath, taker: QuizTaker, services: InServices) -> Quiz:
    """Argus answers the questions with what it finds in the library. Every answer is saved as soon as it is there."""
    return await services.learning.examiner.take(quiz_id, taker.model)


async def _body(request: Request) -> AsyncIterator[bytes]:
    async for piece in request.stream():
        if piece:
            yield piece
