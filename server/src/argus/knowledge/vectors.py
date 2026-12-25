"""Finds passages and statements by what they mean: with other words, and in another language.

A small model on this computer turns each text into a vector, a list of numbers that says what it is about. That
happens in the background, once for each text. Without such a model everything still works, only by words.
"""

import asyncio
import logging
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from functools import partial

import numpy as np
from numpy.typing import NDArray

from .. import choices
from ..common import Connection
from ..db import Database
from ..errors import AppError, ErrorCode, ProviderError
from ..journal import write
from ..providers.base import Embedder
from ..providers.registry import Registry
from ..schemas import Installation, MeaningModel
from .asking import Asking
from .likeness import PASSAGES, QUESTIONS, Range, Scale, Vectors, measure, normal

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Kind:
    """A model that knows Uzbek, Russian and English, and how it wants to be asked."""

    name: str
    #: What has to be fetched, in bytes.
    size: int
    question: str = "{text}"
    passage: str = "{title}\n{text}"

    @property
    def family(self) -> str:
        return self.name.partition(":")[0]


#: In order of preference. The first one is offered, if none of them is there.
KINDS = (
    Kind(
        "embeddinggemma:300m",
        621_875_501,
        question="task: search result | query: {text}",
        passage="title: {title} | text: {text}",
    ),
    Kind("bge-m3:567m", 1_157_672_268),
    Kind(
        "qwen3-embedding:0.6b",
        639_150_592,
        question="Instruct: Given a question, retrieve passages that answer it\nQuery: {text}",
    ),
)

#: Where these models come from.
ORIGIN = "ollama.com"
_NO_TITLE = "none"
_AT_ONCE = 16
#: Seconds. An answer does not wait longer than this: then only words count this time.
_PATIENCE = 2.5
#: After this time it is looked again which models there are.
_KEEP = 60.0
_AGAIN = 600.0
#: How many are considered, and how weak they may be. What is found by words too becomes stronger.
_MOST = 60
_WEAKEST = 0.2
_MOST_LIKE_ONE = 8
#: So many rows are multiplied at once.
_BLOCK = 8192
#: Failures that can be the fault of one text.
_ONLY_THIS_TEXT = frozenset(
    {ErrorCode.REFUSED_REQUEST, ErrorCode.PROVIDER_FAILED, ErrorCode.TOO_LONG, ErrorCode.BAD_OUTPUT}
)


@dataclass(frozen=True, slots=True)
class _Used:
    """The model that is used now."""

    by: Embedder
    kind: Kind
    name: str
    version: str
    size: int
    scale: Scale

    @property
    def id(self) -> str:
        """The number at the end is another one whenever vectors are made in another way."""
        return f"{self.name}@{self.version}/2"

    def ask(self, question: str) -> str:
        return self.kind.question.format(text=question)

    def tell(self, title: str, text: str) -> str:
        return self.kind.passage.format(title=title or _NO_TITLE, text=text).removeprefix(f"{_NO_TITLE}\n")


class _Index[Key]:
    """All vectors of one kind in memory, one byte for each number."""

    def __init__(self, rows: Sequence[tuple[Key, bytes]]) -> None:
        self.keys = [key for key, _ in rows]
        self.places = {key: place for place, key in enumerate(self.keys)}
        self._matrix = np.frombuffer(b"".join(vector for _, vector in rows), np.int8).reshape(len(rows), -1)
        self._lengths = np.maximum(np.linalg.norm(self._matrix.astype(np.float32), axis=1), 1)

    def of(self, key: Key) -> NDArray[np.float32]:
        place = self.places[key]
        return np.asarray(self._matrix[place] / self._lengths[place], np.float32)

    def near(self, vector: NDArray[np.float32]) -> NDArray[np.float32]:
        if self._matrix.shape[1] != len(vector):
            return np.zeros(len(self.keys), np.float32)
        parts = [
            self._matrix[start : start + _BLOCK].astype(np.float32) @ vector
            for start in range(0, len(self.keys), _BLOCK)
        ]
        return np.asarray(np.concatenate(parts) / self._lengths, np.float32)


def pack(vectors: Vectors) -> list[bytes]:
    """In one byte for each number. Only directions are compared, so hardly anything is lost."""
    top = np.maximum(np.abs(vectors).max(axis=1, keepdims=True), 1e-9)
    return [row.tobytes() for row in np.round(vectors / top * 127).astype(np.int8)]


class Meaning:
    def __init__(self, database: Database, registry: Registry, asking: Asking) -> None:
        self._database = database
        self._registry = registry
        self._asking = asking
        self._used: _Used | None = None
        self._looked = 0.0
        self._due = asyncio.Event()
        self._passages: _Index[int] | None = None
        self._notes: _Index[str] | None = None
        self._late: set[asyncio.Task[Vectors]] = set()
        self._fetching: asyncio.Task[None] | None = None
        self.installation: Installation | None = None

    # The model

    async def _find(self) -> _Used | None:
        """The model to use, as far as it is known what its numbers mean."""
        by = self._registry.embedder()
        if by is None:
            return None
        there = await by.embedding_models()
        self._looked = time.monotonic()
        for kind in KINDS:
            for one in there:
                if one.name.partition(":")[0] != kind.family:
                    continue
                used = _Used(by, kind, one.name, one.version, one.size, Scale())
                if self._used is not None and self._used.id == used.id:
                    return self._used
                scale = await self._database.run(partial(choices.read, usual=Scale()))
                if scale.model != used.id:
                    scale = await self._measure(used)
                    await self._database.run(partial(choices.write, chosen=scale))
                if scale.asked is not None:
                    return replace(used, scale=scale)
                log.warning("%s cannot tell texts with another meaning apart", one.name)
        return None

    async def _measure(self, used: _Used) -> Scale:
        texts = [*map(used.ask, QUESTIONS), *(used.tell("", passage) for passage in PASSAGES)]
        found = normal([vector for some in _by(texts, _AT_ONCE) for vector in await self._embed(used, some)])
        scale = measure(used.id, found[: len(QUESTIONS)], found[len(QUESTIONS) :])
        log.info("%s: what belongs together is as near as %s", used.name, scale)
        return scale

    async def _embed(self, used: _Used, texts: Sequence[str]) -> list[list[float]]:
        """For the library, so an answer goes first."""
        return await self._asking.in_turn(used.name, lambda: used.by.embed(used.name, texts), local=True)

    async def offered(self) -> MeaningModel | None:
        """The model that is used, or the one that could be. None if nothing here can run one."""
        by = self._registry.embedder()
        if by is None:
            return None
        if self._used is None or time.monotonic() - self._looked > _KEEP:
            try:
                there = {one.name.partition(":")[0]: one for one in await by.embedding_models()}
            except ProviderError:
                return None
            for kind in KINDS:
                if one := there.get(kind.family):
                    return MeaningModel(id=one.name, origin=ORIGIN, size=one.size, installed=True)
            return MeaningModel(id=KINDS[0].name, origin=ORIGIN, size=KINDS[0].size, installed=False)
        return MeaningModel(id=self._used.name, origin=ORIGIN, size=self._used.size, installed=True)

    @property
    def model(self) -> str | None:
        """The model and its version, as vectors name it."""
        return self._used.id if self._used else None

    # Fetching it

    def install(self) -> Installation:
        """Fetches the offered model from the internet. Only the user may ask for this."""
        if self.installation is None or self._fetching is None or self._fetching.done():
            by = self._registry.embedder()
            if by is None:
                raise AppError(503, ErrorCode.UNREACHABLE)
            self.installation = Installation(model=KINDS[0].name, progress=None, error=None)
            self._fetching = asyncio.create_task(self._fetch(by, KINDS[0]), name="learning-fetch")
        return self.installation

    async def _fetch(self, by: Embedder, kind: Kind) -> None:
        def at(progress: float | None, error: ErrorCode | None = None) -> None:
            self.installation = Installation(model=kind.name, progress=progress, error=error)

        try:
            async for arrived in by.fetch(kind.name):
                at(min(1.0, arrived / kind.size))
        except ProviderError as error:
            log.warning("%s could not be fetched: %s", kind.name, error)
            at(None, error.code)
        except Exception:
            log.exception("%s could not be fetched", kind.name)
            at(None, ErrorCode.INTERNAL)
        else:
            details = [("size", None, str(kind.size)), ("origin", None, ORIGIN)]
            await self._database.run(
                partial(write, actor="user", action="model_installed", subject=kind.name, details=details)
            )
            self.installation = None
            self.wake()

    async def stop_installing(self) -> None:
        """What has arrived already is kept by Ollama, and is not fetched again the next time."""
        if self._fetching is not None and not self._fetching.done():
            self._fetching.cancel()
            await asyncio.wait({self._fetching})
        self.installation = None

    # In the background

    def wake(self) -> None:
        """There are new texts, or a new model."""
        self._due.set()

    def forget(self) -> None:
        """Texts were deleted or replaced, so what is in memory is no longer right."""
        self._passages = self._notes = None

    async def look_after(self) -> None:
        """Gives every text its vector, as soon as it is there."""
        while True:
            self._due.clear()
            try:
                self._used = await self._find()
                if self._used is not None:
                    while await self._some_passages(self._used) or await self._some_notes(self._used):
                        pass
            except ProviderError as error:
                self._used = None
                log.info("Texts have no vectors yet: %s", error)
            except Exception:
                log.exception("Texts could not be turned into vectors")
            try:
                async with asyncio.timeout(_AGAIN):
                    await self._due.wait()
            except TimeoutError:
                pass

    async def _some_passages(self, used: _Used) -> bool:
        some = await self._database.run(partial(_new_passages, model=used.id))
        if some:
            vectors = await self._turn(used, [(title, text) for _, title, text in some])
            rows = [(used.id, vector, key, text) for (key, _, text), vector in zip(some, vectors, strict=True)]
            await self._database.run(partial(_keep_passages, rows=rows))
            self._passages = None
        return bool(some)

    async def _some_notes(self, used: _Used) -> bool:
        some = await self._database.run(partial(_new_notes, model=used.id))
        if some:
            vectors = await self._turn(used, [("", text) for _, text in some])
            rows = [(used.id, vector, key, text) for (key, text), vector in zip(some, vectors, strict=True)]
            await self._database.run(partial(_keep_notes, rows=rows))
            self._notes = None
        return bool(some)

    async def _turn(self, used: _Used, texts: Sequence[tuple[str, str]]) -> list[bytes]:
        """The vector of each text, ready to be kept. One that the model cannot read has an empty one, so that it
        does not stand in the way of the others.
        """
        try:
            found = normal(await self._embed(used, [used.tell(title, text) for title, text in texts]))
            return pack(used.scale.statement(found, [text for _, text in texts]))
        except ProviderError as error:
            if error.code not in _ONLY_THIS_TEXT:
                raise
        if len(texts) > 1:
            return [vector for text in texts for vector in await self._turn(used, [text])]
        await self._embed(used, [PASSAGES[0]])  # If this fails as well, it was not the text.
        log.warning("%s cannot read one of the texts", used.name)
        return [b""]

    async def close(self) -> None:
        for task in [*self._late, *([self._fetching] if self._fetching else [])]:
            task.cancel()
        if waiting := {task for task in [*self._late, self._fetching] if task is not None}:
            await asyncio.wait(waiting)
        self.installation = None
        self.forget()

    # Looking something up

    async def near(self, question: str) -> dict[int, float]:
        """Passages that mean something similar to a question, each with how strong this is, from 0 to 1."""
        used = self._used
        if used is None or used.scale.asked is None or not question.strip():
            if used is None and time.monotonic() - self._looked > _KEEP:
                self._looked = time.monotonic()
                self.wake()  # Perhaps there is a model by now.
            return {}
        index = await self._loaded(used)
        if index is None:
            return {}
        asked = asyncio.ensure_future(self._ask(used, question))
        self._late.add(asked)
        asked.add_done_callback(self._late.discard)
        try:
            # If it takes too long, it goes on, so that the model is in memory for the next question.
            vector = (await asyncio.wait_for(asyncio.shield(asked), _PATIENCE))[0]
        except TimeoutError:
            log.info("Searching by meaning took too long")
            return {}
        except ProviderError as error:
            log.info("Searching by meaning failed: %s", error)
            self._used = None
            return {}
        return _best(index, await asyncio.to_thread(index.near, vector), used.scale.asked, _MOST)

    async def _ask(self, used: _Used, question: str) -> Vectors:
        return used.scale.question(normal(await used.by.embed(used.name, [used.ask(question)])), question)

    async def _loaded(self, used: _Used) -> _Index[int] | None:
        if self._passages is None:
            rows = await self._database.run(partial(_known_passages, model=used.id))
            self._passages = _Index(rows) if rows else None
        return self._passages

    async def like(self, wanted: Callable[[Connection], Iterable[str]]) -> dict[str, dict[str, float]]:
        """For these statements the others that mean something similar."""
        used = self._used
        if used is None or used.scale.said is None:
            return {}
        try:
            while await self._some_notes(used):
                pass
        except ProviderError as error:
            log.info("Statements were compared by their words only: %s", error)
            return {}
        ids = list(await self._database.run(wanted))
        if self._notes is None:
            rows = await self._database.run(partial(_known_notes, model=used.id))
            self._notes = _Index(rows) if rows else None
        index, said = self._notes, used.scale.said
        if index is None:
            return {}

        def compare() -> dict[str, dict[str, float]]:
            found = {}
            for note_id in ids:
                if note_id in index.places:
                    others = _best(index, index.near(index.of(note_id)), said, _MOST_LIKE_ONE + 1)
                    others.pop(note_id, None)
                    found[note_id] = others
            return found

        return await asyncio.to_thread(compare)


def _by[T](items: Sequence[T], count: int) -> Iterable[Sequence[T]]:
    return (items[start : start + count] for start in range(0, len(items), count))


def _best[Key](
    index: _Index[Key], near: NDArray[np.float32], scale: tuple[float, float], most: int
) -> dict[Key, float]:
    strength = Range(*scale).strength(near)
    order = np.argsort(-strength)[:most]
    return {index.keys[place]: round(float(strength[place]), 4) for place in order if strength[place] >= _WEAKEST}


# In the database


def _new_passages(db: Connection, model: str) -> list[tuple[int, str, str]]:
    """Some that have no vector yet, each with a title that says where it stands."""
    return [
        (row["id"], " · ".join(filter(None, (row["name"], row["heading"], row["path"]))), row["text"])
        for row in db.execute(
            "SELECT p.id, p.heading, p.path, p.text, s.name FROM passages p "
            "JOIN sources s ON s.id = p.source_id "
            "LEFT JOIN passage_vectors v ON v.passage_id = p.id AND v.model = ? "
            "WHERE v.passage_id IS NULL ORDER BY p.id LIMIT ?",
            (model, _AT_ONCE),
        )
    ]


def _new_notes(db: Connection, model: str) -> list[tuple[str, str]]:
    return [
        (row["id"], row["text"])
        for row in db.execute(
            "SELECT n.id, n.text FROM notes n LEFT JOIN note_vectors v ON v.note_id = n.id AND v.model = ? "
            "WHERE v.note_id IS NULL ORDER BY n.seq LIMIT ?",
            (model, _AT_ONCE),
        )
    ]


# A text may have been changed or deleted while the model was reading it.


def _keep_passages(db: Connection, rows: Sequence[tuple[str, bytes, int, str]]) -> None:
    db.executemany(
        "INSERT OR REPLACE INTO passage_vectors (passage_id, model, vector) "
        "SELECT id, ?, ? FROM passages WHERE id = ? AND text = ?",
        rows,
    )


def _keep_notes(db: Connection, rows: Sequence[tuple[str, bytes, str, str]]) -> None:
    db.executemany(
        "INSERT OR REPLACE INTO note_vectors (note_id, model, vector) "
        "SELECT id, ?, ? FROM notes WHERE id = ? AND text = ?",
        rows,
    )


def _known_passages(db: Connection, model: str) -> list[tuple[int, bytes]]:
    query = "SELECT passage_id, vector FROM passage_vectors WHERE model = ? AND length(vector) > 0"
    return [(row["passage_id"], row["vector"]) for row in db.execute(query, (model,))]


def _known_notes(db: Connection, model: str) -> list[tuple[str, bytes]]:
    query = "SELECT note_id, vector FROM note_vectors WHERE model = ? AND length(vector) > 0"
    return [(row["note_id"], row["vector"]) for row in db.execute(query, (model,))]


def count(db: Connection, model: str | None) -> tuple[int, int]:
    """How many passages can be found by their meaning, and how many there are."""
    query = "SELECT count(*) FROM passage_vectors WHERE model = ? AND length(vector) > 0"
    there = db.execute(query, (model,)).fetchone()[0] if model else 0
    return there, db.execute("SELECT count(*) FROM passages").fetchone()[0]
