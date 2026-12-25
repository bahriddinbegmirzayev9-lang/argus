"""The work on memories that needs a model. It goes on in the background and never holds up an answer."""

import asyncio
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from itertools import combinations

from .. import choices
from ..chat import store as chat
from ..common import Connection, now_ms
from ..db import Database
from ..errors import AppError, ErrorCode, ProviderError
from ..providers.base import Model, Provider, Usage
from ..providers.registry import Registry
from ..schemas import ConflictSearch, Memory, NewMemory
from . import learning, store
from .store import DAY, USUAL_POLICY, Kept

log = logging.getLogger(__name__)

_PATIENCE = 120.0
_BATCH = 12
#: This many are compared in one request.
_TOGETHER = 150


@dataclass(frozen=True, slots=True)
class _Told:
    """A question in which the user may have said something about themselves."""

    id: str
    text: str


class Memories:
    def __init__(self, database: Database, registry: Registry) -> None:
        self._database = database
        self._registry = registry
        self._task: asyncio.Task[None] | None = None
        self._again = False
        self._local = False

    @property
    def working(self) -> bool:
        return self._task is not None and not self._task.done()

    async def stop(self) -> None:
        """Ends what is going on. What is left is done after the next change."""
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.wait({self._task})

    # Looking after new memories

    def tend(self) -> None:
        """Looks for words that fit new memories, and compares them with the others. Returns at once."""
        self._again = True
        if not self.working:
            self._task = asyncio.create_task(self._tend(), name="memories")

    def step_aside(self) -> None:
        """A local model does one thing at a time, and an answer is more urgent."""
        if self._local and self._task is not None:
            self._task.cancel()

    async def _tend(self) -> None:
        while self._again:
            self._again = False
            try:
                await self._database.run(store.drop_expired)
                for local_only in (False, True):
                    await self._find_words(local_only)
                    await self._compare_new(local_only)
            except (ProviderError, TimeoutError) as error:
                # What is left stays marked in the database, and is tried again after the next change.
                log.info("New memories have to wait: %s", error)
            except Exception:
                log.exception("Looking after the memories failed")
            finally:
                self._local = False

    async def _model_for(self, local_only: bool) -> tuple[Provider, Model] | None:
        """What is meant for this computer only is not shown to a model anywhere else."""
        found = await self._registry.find_local() if local_only else await self._registry.find(None)
        self._local = found is not None and found[1].local
        return found

    async def _find_words(self, local_only: bool) -> None:
        def read(db: Connection) -> list[tuple[str, str]]:
            rows = db.execute(
                "SELECT id, text FROM memories WHERE cues IS NULL AND status != 'suggested' AND local_only = ? "
                "ORDER BY seq LIMIT ?",
                (local_only, _BATCH),
            )
            return [(row["id"], row["text"]) for row in rows]

        while batch := await self._database.run(read):
            found = await self._model_for(local_only)
            if found is None:
                return
            began = time.monotonic()
            async with asyncio.timeout(_PATIENCE):
                words, used = await learning.find_words(*found, [text for _, text in batch])
            await self._database.run(partial(_save_words, batch, words, _usage(found, used, began)))

    async def _compare_new(self, local_only: bool) -> None:
        everything = await self._database.run(store.active)
        new = [kept for kept in everything if not kept.compared and kept.local_only is local_only]
        if not new:
            return
        found = await self._model_for(local_only)
        if found is None:
            return
        # A model on this computer may read all of them.
        others = [k for k in everything if k not in new and (found[1].local or not k.local_only)]
        for start in range(0, len(new), _TOGETHER // 3):
            part = new[start : start + _TOGETHER // 3]
            await self._compare(found, [*part, *others[: _TOGETHER - len(part)]], frozenset(k.id for k in part))

    async def _compare(
        self, found: tuple[Provider, Model], notes: Sequence[Kept], new: frozenset[str] | None
    ) -> None:
        pairs: list[tuple[str, str, str]] = []
        used: list[Usage] = []
        began = time.monotonic()
        if len(notes) > 1:
            async with asyncio.timeout(_PATIENCE):
                pairs, used = await learning.find_conflicts(*found, notes, new)
        note = _usage(found, used, began)

        def save(db: Connection) -> None:
            store.set_conflicts(db, [k for k in notes if new is None or k.id in new], pairs)
            note(db)

        await self._database.run(save)

    async def compare_all(self, model_id: str | None) -> ConflictSearch:
        """Looks for contradictions among all memories that the model may read."""
        found = await self._registry.find(model_id)
        everything = await self._database.run(store.active)
        notes = [kept for kept in everything if found[1].local or not kept.local_only]
        if len(notes) <= _TOGETHER:
            groups = [notes]
        else:
            size = _TOGETHER // 2
            blocks = [notes[start : start + size] for start in range(0, len(notes), size)]
            groups = [[*one, *other] for one, other in combinations(blocks, 2)]
        try:
            for group in groups:
                await self._compare(found, group, None)
        except TimeoutError:
            raise ProviderError(ErrorCode.TIMEOUT) from None
        conflicts = await self._database.run(store.conflicts)
        return ConflictSearch(conflicts=conflicts, compared=len(notes), withheld=len(everything) - len(notes))

    # Learning from conversations

    async def told(self, answer_id: str, model: Model) -> list[_Told]:
        """The questions that led to this answer and still have to be looked through."""

        def work(db: Connection) -> list[_Told]:
            conversation = db.execute(
                "SELECT c.id, c.uses_memory FROM conversations c JOIN messages m ON m.conversation_id = c.id "
                "WHERE m.id = ?",
                (answer_id,),
            ).fetchone()
            if conversation is None:
                return []
            rows = db.execute(f"{chat.PATH_TO} AND m.role = 'user' AND NOT m.examined", (answer_id,)).fetchall()
            wanted = conversation["uses_memory"] and choices.read(db, USUAL_POLICY).learn != "off"
            told = [
                _Told(row["id"], row["content"])
                for row in rows
                if wanted and learning.may_tell(row["content"], thorough=not model.local)
            ]
            # What was said while learning is off is not looked through later either.
            waiting = {item.id for item in told}
            chat.set_examined(db, [row["id"] for row in rows if row["id"] not in waiting])
            return told[-8:]

        return await self._database.run(work)

    async def learn(self, told: Sequence[_Told], provider: Provider, model: Model) -> dict[str, list[Memory]]:
        """Suggests or saves what the user said about themselves, by question."""

        def read(db: Connection) -> tuple[list[Kept], list[str]]:
            # A suggestion that is still waiting is known too, or it would be made again and again.
            rows = db.execute("SELECT text FROM memories").fetchall()
            return store.active(db), [row["text"] for row in rows]

        active, texts = await self._database.run(read)
        known = [kept for kept in active if model.local or not kept.local_only]
        began = time.monotonic()
        async with asyncio.timeout(_PATIENCE):
            findings, used = await learning.learn(
                provider, model, [item.text for item in told], known, datetime.now().astimezone()
            )
        note = _usage((provider, model), used, began)
        fresh = [
            finding
            for finding in findings
            if finding.corrects or not any(learning.says_the_same(finding.text, text) for text in texts)
        ]

        def save(db: Connection) -> dict[str, list[Memory]]:
            note(db)
            policy = choices.read(db, USUAL_POLICY)
            ids = [item.id for item in told]
            chat.set_examined(db, ids)
            if policy.learn == "off":
                return {}
            for finding in fresh:
                self._keep(db, finding, ids[finding.message], model, ask=policy.learn == "ask")
            return store.learned_from(db, ids)

        return await self._database.run(save)

    @staticmethod
    def _keep(db: Connection, finding: learning.Finding, question_id: str, model: Model, *, ask: bool) -> None:
        row = db.execute("SELECT conversation_id FROM messages WHERE id = ?", (question_id,)).fetchone()
        if row is None:
            return  # The conversation was deleted in the meantime.
        conversation_id: str = row["conversation_id"]
        days = finding.days or choices.read(db, USUAL_POLICY).lifetime_days
        corrects = finding.corrects
        if corrects and not db.execute("SELECT 1 FROM memories WHERE id = ?", (corrects,)).fetchone():
            corrects = None
        if corrects and not ask:
            cues = store.tidy_cues(finding.cues)
            store.correct(
                db, corrects, finding.text, cues, question_id, conversation_id, finding.quote, actor="assistant"
            )
            return
        new = NewMemory(
            text=finding.text,
            category=finding.category,
            importance="high" if finding.always else "normal",
            # What was said to a model on this computer stays on this computer until the user decides otherwise.
            local_only=model.local,
            expires_at=now_ms() + days * DAY if days else None,
        )
        try:
            store.add(
                db,
                new,
                source="conversation",
                actor="assistant",
                status="suggested" if ask else "active",
                cues=finding.cues,
                conversation_id=conversation_id,
                message_id=question_id,
                quote=finding.quote,
                replaces=corrects,
                write_down=not ask,
            )
        except AppError as error:
            log.info("Something learned was not kept: %s", error)

    async def summarize(self, conversation_id: str, model_id: str | None) -> Memory:
        """Keeps what a conversation was about."""
        conversation = await self._database.run(lambda db: chat.conversation(db, conversation_id))
        said = [
            ("User" if message.role == "user" else "Assistant", message.content)
            for message in conversation.messages
            if message.content.strip()
        ]
        if not said:
            raise AppError(409, ErrorCode.INVALID, "the conversation is empty")
        provider, model = await self._registry.find(model_id)
        began = time.monotonic()
        try:
            async with asyncio.timeout(_PATIENCE):
                text, cues, used = await learning.summarize(provider, model, said)
        except TimeoutError:
            raise ProviderError(ErrorCode.TIMEOUT) from None
        note = _usage((provider, model), used, began, conversation_id)
        new = NewMemory(text=text, category="summary", importance="normal", local_only=model.local, expires_at=None)

        def save(db: Connection) -> Memory:
            note(db)
            return store.add(db, new, source="conversation", actor="user", cues=cues, conversation_id=conversation_id)

        memory = await self._database.run(save)
        self.tend()
        return memory


def _save_words(
    batch: Sequence[tuple[str, str]],
    words: Sequence[Sequence[str]],
    note: Callable[[Connection], None],
    db: Connection,
) -> None:
    for (memory_id, text), cues in zip(batch, words, strict=True):
        store.set_cues(db, memory_id, text, cues)
    note(db)


def _usage(
    by: tuple[Provider, Model], used: Sequence[Usage], began: float, conversation_id: str | None = None
) -> Callable[[Connection], None]:
    duration = round((time.monotonic() - began) * 1000)

    def save(db: Connection) -> None:
        for usage in used:
            chat.add_usage(
                db,
                conversation_id=conversation_id,
                provider=by[0].id,
                model=by[1].name,
                purpose="memory",
                usage=usage,
                duration_ms=duration,
            )

    return save
