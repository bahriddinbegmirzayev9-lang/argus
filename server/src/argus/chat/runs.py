"""Writes answers in the background.

A run belongs to the server, not to the page that asked for it: reloading the page or moving to another
section does not interrupt it, and any number of pages can follow it. Only `stop` or a limit ends it early.
"""

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial

from .. import choices
from ..agent import rows, steps
from ..agent.acting import Acting, Equipment, proper
from ..agent.places import Folder
from ..agent.tools import cost, whole
from ..common import Connection, new_id, now_ms
from ..creator import character as creator
from ..db import Database
from ..desktop.hand import Hand
from ..errors import AppError, ErrorCode, ProviderError
from ..files.store import FileStore
from ..knowledge.service import Learning
from ..memory.service import Memories
from ..memory.store import USUAL_POLICY
from ..providers import base
from ..providers.base import (
    Calling,
    Finished,
    FinishReason,
    Loading,
    Model,
    Provider,
    ReasoningDelta,
    Request,
    Retrying,
    TextDelta,
    Thinking,
)
from ..schemas import (
    ActiveRun,
    ConversationLink,
    Halt,
    Message,
    MessageStatus,
    Recalled,
    RetryEvent,
    Step,
    StepDecision,
    Waiting,
)
from . import material, store
from .circle import Circle
from .context import Context, build, estimate_tokens, fit, latest_pictures, tokens_of
from .language import note
from .prompt import SPOKEN, Hands, system_prompt
from .run import LONGEST_RUN, Asking, Run, Said
from .titles import make_title

log = logging.getLogger(__name__)

MOST_RUNS = 4
#: With less time left than this, the assistant is to write its answer with what it has.
_LAST_WORDS = 5 * 60.0
#: How much of the context is filled at first, and then if it was too much.
_SHARES = (0.75, 0.5, 0.3)
#: How often it may ask for what it has been told already.
_MOST_REPEATED = 2
_SAVE_EVERY = 2.0
_KEEP_FINISHED = 16
_ENOUGH = (
    "\n\n[No more steps are possible. Write your answer now with what you have. Say what was done and what was not.]"
)
_NO_ANSWER = (
    "[Now write your answer for the user, in their language: what came of it, what was done, and what was not.]"
)
_NOT_THERE = (
    "[The program has checked your answer: {names} does not exist. Nothing has been written, because you have not "
    "called write_file. If the user has asked for this file, call write_file now, with its whole text. If not, tell "
    "them in one short sentence that there is no such file.]"
)


@dataclass(slots=True)
class _Talk:
    """What goes back and forth with the model while it works on one answer."""

    equipment: Equipment
    tools: Sequence[base.Tool]
    #: What the user has asked, and the language that they want every answer in.
    question: str = ""
    language: str | None = None
    context: Context | None = None
    #: The answer so far: what the model wrote and asked for, and what it was told.
    work: list[base.Message] = field(default_factory=list)
    #: The names of calls. Each has one of its own.
    names: set[str] = field(default_factory=set)
    #: How much of the model's context may be filled.
    share: float = 0.75
    may_call: bool = True
    #: It was asked for an answer, because it had only done something.
    reminded: bool = False
    #: It was told that something it wrote about is not there.
    corrected: bool = False


@dataclass(frozen=True, slots=True)
class _Read:
    """What a request is made of, as it stands in the database."""

    system: str
    path: list[Message]
    documents: dict[str, str]
    material: dict[str, str]
    language: str | None
    told: dict[str, list[steps.Told]]


def _only_words(told: dict[str, list[steps.Told]]) -> dict[str, list[steps.Told]]:
    """For a model that knows no tools: only what the user has said in between."""
    words = {answer: [one for one in steps_ if one.tool == "said"] for answer, steps_ in told.items()}
    return {answer: said for answer, said in words.items() if said}


_MAY = {"read": "only to read", "add": "to read, and to add new files", "change": "to read and to change"}


_HOME = "all that the user has in their home folder, which commands call ~; "


def _described(folders: Sequence[Folder], model: Model) -> list[str]:
    """The folders for the prompt. Of a private one, a model elsewhere learns only that there is one."""
    allowed = [folder for folder in folders if model.local or not folder.local_only]
    found = [
        f"{folder.label}/ ({'your own' if folder.own else (_HOME if folder.home else '') + _MAY[folder.access]})"
        for folder in allowed
    ]
    withheld = len(folders) - len(allowed)
    return [*found, f"and {withheld} more that only models on this computer may use"] if withheld else found


def _note_usage(db: Connection, run: Run, asking: Asking, error: str | None = None) -> None:
    """What one request to the model has taken."""
    ended = asking.ended or time.monotonic()
    store.add_usage(
        db,
        conversation_id=run.conversation_id,
        provider=run.provider.id,
        model=run.model.name,
        purpose="chat",
        usage=asking.usage,
        duration_ms=round((ended - asking.began) * 1000),
        first_token_ms=round((asking.first_token - asking.began) * 1000) if asking.first_token else None,
        error=error,
    )


class Runs:
    def __init__(
        self,
        database: Database,
        files: FileStore,
        memories: Memories,
        learning: Learning,
        acting: Acting,
        failed: Callable[[str, ErrorCode], None],
        hand: Hand,
    ) -> None:
        self._database = database
        self._files = files
        self._memories = memories
        self._learning = learning
        self._acting = acting
        #: Told the provider and the reason when an answer fails because of the provider.
        self._failed = failed
        self._hand = hand
        self._active: dict[str, Run] = {}
        self._stopping: set[asyncio.Task[bool]] = set()
        self._finished: OrderedDict[str, Run] = OrderedDict()

    def get(self, run_id: str) -> Run | None:
        return self._active.get(run_id) or self._finished.get(run_id)

    def refuse_if_full(self) -> None:
        if sum(run.saved is None and not run.waits for run in self._active.values()) >= MOST_RUNS:
            raise AppError(429, ErrorCode.BUSY, "too many answers are being written")

    def refuse_if_running(self) -> None:
        """Before the server is started again: no answer may be lost through that."""
        if self._running():
            raise AppError(409, ErrorCode.BUSY, "an answer is being written")

    def start(
        self, begun: store.Begun, provider: Provider, model: Model, thinking: Thinking, *, spoken: bool = False
    ) -> Run:
        for other in self._active.values():
            # A local model does one thing at a time, and an answer is more urgent than what follows another one.
            if other.saved is not None and other.task is not None and other.provider is provider and model.local:
                other.task.cancel()
        if model.local:
            self._memories.step_aside()
            self._learning.step_aside()
        run = Run(begun, provider, model, thinking, spoken=spoken)
        self._active[run.id] = run
        run.work = asyncio.create_task(self._write(run), name=f"answer-{run.id}")
        run.task = asyncio.create_task(self._carry_out(run), name=f"run-{run.id}")
        return run

    def is_working(self, conversation_id: str) -> bool:
        return any(run.conversation_id == conversation_id for run in self._running())

    def _running(self) -> list[Run]:
        return [run for run in self._active.values() if run.saved is None]

    async def _title(self, run: Run) -> str:
        return await self._database.run(partial(store.title_of, conversation_id=run.conversation_id))

    async def active(self) -> list[ActiveRun]:
        return [
            ActiveRun(
                id=run.id,
                conversation_id=run.conversation_id,
                title=await self._title(run),
                model=run.model.id,
                phase=run.phase,
                started_at=run.started_at,
                plan=run.plan,
                step=run.current,
            )
            for run in self._running()
        ]

    # What the user can do while an answer is being written

    def is_asking(self) -> bool:
        """Whether something waits for the user's word."""
        return any(run.question is not None for run in self._running())

    async def waiting(self) -> list[Waiting]:
        """Steps that nobody but the user can allow."""
        return [
            Waiting(
                run_id=run.id,
                conversation=ConversationLink(id=run.conversation_id, title=await self._title(run)),
                model=run.model.id,
                step=run.question.step,
            )
            for run in self._running()
            if run.question is not None
        ]

    def decide(self, step_id: str, decision: StepDecision) -> None:
        for run in self._running():
            question = run.question
            if question is None or question.step.id != step_id or question.answer.done():
                continue
            if decision.decision == "task" and not (question.step.preview and question.step.preview.for_task):
                raise AppError(422, ErrorCode.INVALID, "this can only be allowed once")
            if decision.decision != "no":
                self._hand.require()
            question.answer.set_result(decision)
            return
        raise AppError(409, ErrorCode.CHANGED, "nothing waits for this decision any more")

    def pause(self, run_id: str) -> bool:
        """After the step that goes on. False if the answer is finished."""
        run = self._active.get(run_id)
        if run is None or run.deaf or run.saved is not None:
            return False
        run.pause()
        return True

    def resume(self, run_id: str) -> bool:
        run = self._active.get(run_id)
        if run is None or run.saved is not None:
            return False
        run.resume()
        return True

    async def tell(self, run_id: str, text: str) -> Step:
        """Something that the assistant is to know while it works. It reads it before its next step."""
        run = self._active.get(run_id)
        if run is None or run.deaf or run.saved is not None:
            raise AppError(409, ErrorCode.CHANGED, "the answer is finished")
        content, reasoning = run.text, "".join(run.reasoning)
        step = Step(
            id=new_id(),
            tool="said",
            status="waiting",
            effect="none",
            about=text,
            at=steps.interface_length(content),
            reasons=[],
            decision=None,
            touched=[],
            checked=None,
            error=None,
            undo=None,
            preview=None,
            began_at=now_ms(),
            ended_at=None,
        )
        said = Said(step, text)
        run.words.append(said)
        run.show(step)
        try:
            await self._database.run(
                lambda db: steps.add_said(db, run.id, step, run.turn, len(content), len(reasoning))
            )
        finally:
            said.written.set()
        return step

    def show_again(self, step: Step) -> None:
        """A step was changed from outside, for example because its effect was taken back."""
        for run in self._running():
            if step.id in run.steps:
                run.show(step)

    async def stop(self, run_id: str) -> bool:
        """Ends a run and waits until its text so far is saved. False if it was already over."""
        run = self._active.get(run_id)
        if run is None or run.saved is not None:
            return False
        self._cancel(run)
        await self._settled(run)
        return True

    def stop_soon(self, run_id: str) -> None:
        """The same for whoever cannot wait for it."""
        task = asyncio.create_task(self.stop(run_id))
        self._stopping.add(task)
        task.add_done_callback(self._stopping.discard)

    async def stop_all(self) -> int:
        running = self._running()
        for run in running:
            self._cancel(run)
        for run in running:
            await self._settled(run)
        for run in self._active.values():  # Those that are only learning, or looking for a title.
            if run.saved is not None and run.task is not None:
                run.task.cancel()
        return len(running)

    async def stop_conversation(self, conversation_id: str) -> None:
        """Before a conversation is deleted: ends its run, including the search for a title."""
        for run in [run for run in self._active.values() if run.conversation_id == conversation_id]:
            await self.stop(run.id)
            if run.task is not None and not run.task.done():
                run.task.cancel()
                await asyncio.wait({run.task})

    async def close(self) -> None:
        """When the server stops. Unfinished answers are marked as interrupted, not as stopped by the user."""
        runs = list(self._active.values())
        for run in runs:
            run.stopped_by = ErrorCode.INTERRUPTED
            self._cancel(run)
            if run.saved is not None and run.task is not None:
                run.task.cancel()
        tasks = {run.task for run in runs if run.task is not None}
        if tasks:
            await asyncio.wait(tasks, timeout=5)

    @staticmethod
    def _cancel(run: Run) -> None:
        if run.work is not None:
            run.work.cancel()

    @staticmethod
    async def _settled(run: Run) -> None:
        while run.saved is None and not run.closed:
            await run.next_change()

    async def _carry_out(self, run: Run) -> None:
        """Everything from the request to the saved answer and its title."""
        began = time.monotonic()
        try:
            assert run.work is not None  # noqa: S101
            saved_pieces = 0
            while not (await asyncio.wait({run.work}, timeout=_SAVE_EVERY))[0]:
                pieces = len(run.content) + len(run.reasoning)
                if pieces != saved_pieces:
                    saved_pieces = pieces
                    content, reasoning = "".join(run.content), "".join(run.reasoning)
                    save_progress = partial(
                        store.save_progress, answer_id=run.id, content=content, reasoning=reasoning
                    )
                    await self._database.run(save_progress)
            outcome = self._outcome(run)
            asking = run.asking or (Asking(began) if run.turn == 0 else None)

            def save(db: Connection) -> Message:
                if asking is not None:  # Otherwise the last request was counted when it was over.
                    error = outcome.error or ("stopped" if outcome.status == "stopped" else None)
                    _note_usage(db, run, asking, error)
                return store.finish_answer(db, run.id, outcome)

            self._acting.leave(run.id)
            run.saved = await self._database.run(save)
            run.changed()
            if outcome.status == "complete":
                await self._follow_up(run)
        except asyncio.CancelledError:
            pass  # Only the title was still missing, or something to learn. The next answer catches up on that.
        except Exception:
            log.exception("Run %s failed while saving", run.id)
        finally:
            self._acting.leave(run.id)
            run.closed = True
            run.changed()
            self._active.pop(run.id, None)
            self._finished[run.id] = run
            while len(self._finished) > _KEEP_FINISHED:
                self._finished.popitem(last=False)
            if not any(other.model.local for other in self._active.values()):
                self._learning.resume()
            self._memories.tend()

    async def _follow_up(self, run: Run) -> None:
        """What is done with a finished answer: a title for a new conversation, and learning from the question."""
        if run.model.local:
            await self._name_conversation(run)
            await self._learn(run)
            return
        async with asyncio.TaskGroup() as both:
            both.create_task(self._name_conversation(run))
            both.create_task(self._learn(run))

    async def _learn(self, run: Run) -> None:
        told = await self._memories.told(run.id, run.model)
        if not told:
            return
        run.enter("learning")
        try:
            run.learned = await self._memories.learn(told, run.provider, run.model)
        except (ProviderError, TimeoutError) as error:
            log.info("Nothing was learned from conversation %s: %s", run.conversation_id, error)
        run.changed()

    async def _write(self, run: Run) -> Finished:
        """The answer, and everything that has to be done for it: ask the model, do what it wants, tell it, again."""
        await self._recall(run)
        async with run.limit.running():
            equipment = await self._acting.equip(run)
            talk = _Talk(equipment, [*(tool.offer() for tool in equipment.tools), *rows.offer(equipment.tools)])
            await self._see(run, talk)
            while True:
                finished = await self._turn(run, talk)
                calls = proper(rows.taken_apart(finished.tool_calls), talk.names) if talk.may_call else ()
                lack = None if calls or run.words else await self._lacking(run, talk)
                if not calls and not run.words and lack is None:
                    run.deaf = True
                    return finished
                await self._count(run)
                if calls or run.turn_text:
                    talk.work.append(
                        base.Message("assistant", run.turn_text, reasoning=run.turn_reasoning, tool_calls=calls)
                    )
                if lack is not None:
                    talk.work.append(base.Message("user", lack))
                if calls:
                    talk.work = latest_pictures(talk.work + await self._acting.carry_out(run, equipment, calls))
                await run.may_go_on()
                await self._hand_over(run, talk)
                self._see_limits(run, talk)

    async def _see(self, run: Run, talk: _Talk) -> None:
        """If the user lets it watch, the model begins with what they have in front of them."""
        if calls := self._acting.glimpse(talk.equipment):
            talk.work.append(base.Message("assistant", "", tool_calls=calls))
            talk.work = latest_pictures(talk.work + await self._acting.carry_out(run, talk.equipment, calls))

    async def _lacking(self, run: Run, talk: _Talk) -> str | None:
        """What the model still has to be told about an answer that it takes for finished."""
        if not run.turn_text and talk.work and not talk.reminded:
            # It has done something, and says nothing about it.
            talk.reminded, talk.may_call = True, False
            return _NO_ANSWER
        run.absent = await self._acting.not_there(run, talk.equipment.work)
        if not run.absent or talk.corrected or not talk.may_call or talk.equipment.tool("write_file") is None:
            return None
        talk.corrected = True
        return _NOT_THERE.format(names=", ".join(run.absent))

    async def _turn(self, run: Run, talk: _Talk) -> Finished:
        """One request to the model. A wrong estimate of the length costs a refused one, then less is sent."""
        run.begin_turn()
        run.enter("waiting")
        for share in _SHARES[_SHARES.index(talk.share) :]:
            talk.share = share
            request = await self._request(run, talk)
            try:
                finished = await self._receive(run, request)
            except ProviderError as error:
                if error.code is not ErrorCode.TOO_LONG or run.has_begun:
                    raise
                log.info("The context did not fit: %s", error)
                refused = error
            else:
                run.end_turn(finished)
                return finished
        raise refused

    async def _request(self, run: Run, talk: _Talk) -> Request:
        """What the model gets to read now. What it has just found out matters more than what was said long ago."""
        context_size, tools = run.model.context, estimate_tokens(cost(talk.tools))
        room = int(context_size * talk.share) - tools
        taken = sum(map(tokens_of, talk.work))
        if talk.context is None or sum(map(tokens_of, talk.context.messages)) + taken > room:
            share = max(talk.share - taken / context_size, min(_SHARES[-1], talk.share))
            try:
                talk.context = await self._context(run, talk, share, tools)
            except ProviderError:
                if talk.context is None:
                    raise
                # The question alone is that long. Then only what tools said can be shortened.
            run.omitted, run.trimmed = talk.context.omitted, talk.context.trimmed
            talk.work = fit(talk.work, room - sum(map(tokens_of, talk.context.messages)))
        work = list(talk.work)
        if work and (work[-1].role == "tool" or work[-1].images):
            # Tools speak English. Without a reminder some models go on in it.
            work[-1] = replace(work[-1], text=work[-1].text + note(talk.question, talk.language))
        return Request(
            model=run.model,
            messages=[*talk.context.messages, *work],
            thinking=run.thinking,
            tools=talk.tools,
            may_call=talk.may_call,
        )

    async def _count(self, run: Run) -> None:
        """A request is over, and there will be another one."""
        asking, run.asking = run.asking, None
        if asking is not None:
            await whole(self._database.run(partial(_note_usage, run=run, asking=asking)))

    async def _hand_over(self, run: Run, talk: _Talk) -> None:
        """Gives the model what the user has added in the meantime."""
        content, reasoning = len(run.text), len("".join(run.reasoning))
        has_said = bool(run.words)
        while run.words:
            said = run.words[0]
            await said.written.wait()
            step = await self._database.run(
                partial(steps.hand_over, step_id=said.step.id, turn=run.turn, text_at=content, reasoning_at=reasoning)
            )
            run.words.pop(0)
            run.show(step)
            talk.work.append(base.Message("user", said.text + note(said.text, talk.language)))
        if has_said:
            await self._see(run, talk)

    def _see_limits(self, run: Run, talk: _Talk) -> None:
        """No answer may go on for ever. At a limit the assistant writes down what it has."""
        work = talk.equipment.work
        halted: Halt | None = None
        if run.turn >= talk.equipment.most_turns or work.count >= talk.equipment.most_steps:
            halted = "steps"
        elif run.limit.left < _LAST_WORDS:
            halted = "time"
        elif work.repeated >= _MOST_REPEATED:
            halted = "repeated"
        if halted and talk.may_call:
            run.halted, talk.may_call = halted, False
            last = talk.work[-1]
            talk.work[-1] = replace(last, text=last.text + _ENOUGH)

    async def _recall(self, run: Run) -> None:
        def question(db: Connection) -> str:
            path = store.path_to(db, run.id)
            return path[-2].content if len(path) > 1 else ""

        def choose(db: Connection) -> Recalled | None:
            path = store.path_to(db, run.id)
            use_memory = material.may_use_memory(db, run.conversation_id)
            return material.choose(db, path, run.model, use_memory=use_memory, near=near)

        if await self._acting.is_about_code(run):
            return
        try:
            near = await self._learning.near(await self._database.run(question))
            run.recalled = await self._database.run(choose)
        except Exception:
            # An answer without them is better than none.
            log.exception("Memories and the library could not be searched")
        if run.recalled is not None:
            run.changed()

    async def _context(self, run: Run, talk: _Talk, share: float, tools: int) -> Context:
        def read(db: Connection) -> _Read:
            path = store.path_to(db, run.id)
            use_memory = material.may_use_memory(db, run.conversation_id)
            chosen = creator.character(db)
            system = system_prompt(
                datetime.now().astimezone(),
                memory="on" if use_memory else "off",
                learning=choices.read(db, USUAL_POLICY).learn,
                character=creator.describe(chosen, creator.rules(db)),
                always=material.always(db, run.model) if use_memory else (),
                origin=run.model.origin,
                hands=Hands(
                    [tool.name for tool in talk.tools],
                    _described(talk.equipment.work.folders, run.model),
                    "off" if run.model.tools else "model",
                    full=talk.equipment.work.permissions.autonomy == "full",
                    always=talk.equipment.work.permissions.always,
                    watching=self._acting.is_watching(talk.equipment),
                    library=self._acting.has_library,
                ),
            )
            if talk.equipment.guide:
                system = f"{system}\n\n{talk.equipment.guide}"
            if run.spoken:
                system = f"{system}\n\n{SPOKEN}"
            ids = [file.id for message in path for file in message.attachments if file.kind == "document"]
            return _Read(
                system,
                path[:-1],
                self._files.texts(db, ids),
                material.blocks(db, path, run.model, use_memory=use_memory),
                creator.LANGUAGES.get(chosen.language),
                steps.for_models(
                    db, [message.id for message in path[:-1] if message.steps or message.plan], local=run.model.local
                ),
            )

        found = await self._database.run(read)
        talk.question, talk.language = found.path[-1].content, found.language
        return await asyncio.to_thread(
            build,
            found.system,
            found.path,
            run.model,
            found.documents,
            self._files.image,
            share=share,
            material=found.material,
            language=found.language,
            told=found.told if run.model.tools else _only_words(found.told),
            besides=tools,
        )

    async def _receive(self, run: Run, request: Request) -> Finished:
        finished: Finished | None = None
        circle = Circle()
        async with aclosing(run.provider.stream(request)) as events:
            async for event in events:
                match event:
                    case ReasoningDelta(text):
                        run.add_reasoning(text)
                        run.enter("thinking")
                    case TextDelta(text):
                        run.add_text(text)
                        run.enter("writing")
                    case Calling():
                        run.end_reasoning()
                        run.enter("preparing")
                    case Loading():
                        run.enter("loading")
                    case Retrying(attempt, attempts, delay, code):
                        run.retry = RetryEvent(
                            type="retry",
                            attempt=attempt,
                            attempts=attempts,
                            delay_ms=round(delay * 1000),
                            code=code,
                        )
                        run.enter("retrying")
                    case Finished():
                        finished = event
                run.changed()
                if isinstance(event, ReasoningDelta | TextDelta) and circle.closes(event.text):
                    run.halted, finished = "circling", Finished("stop")
                    break
        if finished is None:
            raise ProviderError(ErrorCode.CUT_OFF, "the answer ended early")
        return finished

    def _outcome(self, run: Run) -> store.Outcome:
        """What to save, whichever way the work ended."""
        assert run.work is not None  # noqa: S101
        run.end_reasoning()
        content, reasoning = run.text, "".join(run.reasoning)
        finish: FinishReason | None = None
        status: MessageStatus = "complete"
        error: ErrorCode | None = None
        if run.work.cancelled():
            error = run.stopped_by
            status = "failed" if error else "stopped"
        elif (failure := run.work.exception()) is None:
            finish = run.work.result().reason
            if not content.strip():
                status = "failed"
                error = ErrorCode.FILTERED if finish == "filtered" else ErrorCode.EMPTY_ANSWER
        else:
            status = "failed"
            if isinstance(failure, ProviderError):
                error = failure.code
                self._failed(run.provider.id, error)
                log.warning("%s: %s", run.model.id, failure)
            elif isinstance(failure, TimeoutError):
                error = ErrorCode.TIMEOUT
                log.warning("%s: the answer took longer than %d minutes", run.model.id, LONGEST_RUN // 60)
            else:
                error = ErrorCode.INTERNAL
                log.error("Run %s failed", run.id, exc_info=failure)
        return store.Outcome(
            status=status,
            content=content,
            reasoning=reasoning,
            usage=run.spent,
            finish=finish,
            error=error,
            reasoning_ms=run.reasoning_ms,
            omitted=run.omitted,
            trimmed=run.trimmed,
            halted=run.halted,
            filled=run.filled,
            absent=run.absent,
        )

    async def _name_conversation(self, run: Run) -> None:
        conversation = await self._database.run(lambda db: store.conversation(db, run.conversation_id))
        if conversation.title_by != "auto" or len(conversation.messages) != 2:
            return
        question, answer = conversation.messages
        began = time.monotonic()
        try:
            async with asyncio.timeout(60):
                title, used = await make_title(run.provider, run.model, question.content, answer.content)
        except (ProviderError, TimeoutError) as error:
            # The start of the first message stays as the title.
            log.info("No title for conversation %s: %s", run.conversation_id, error)
            return
        duration = round((time.monotonic() - began) * 1000)

        def save(db: Connection) -> bool:
            for usage in used:
                store.add_usage(
                    db,
                    conversation_id=run.conversation_id,
                    provider=run.provider.id,
                    model=run.model.name,
                    purpose="title",
                    usage=usage,
                    duration_ms=duration,
                )
            return store.set_model_title(db, run.conversation_id, title)

        if await self._database.run(save):
            run.title = title
            run.changed()
