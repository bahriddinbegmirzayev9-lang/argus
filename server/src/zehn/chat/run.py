"""An answer while it is being written: what there is of it so far, and everyone who follows it."""

import asyncio
import time
from collections.abc import AsyncGenerator, Iterator, Sequence
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field

from ..common import now_ms
from ..errors import ErrorCode
from ..providers.base import Finished, Model, Provider, Thinking, Usage
from ..schemas import (
    AnyRunEvent,
    DoneEvent,
    Halt,
    LearnedEvent,
    Memory,
    Message,
    Phase,
    PhaseEvent,
    PlanEvent,
    PlanItem,
    ReasoningEvent,
    Recalled,
    RecalledEvent,
    RetryEvent,
    SnapshotEvent,
    Step,
    StepDecision,
    StepEvent,
    TextEvent,
    TitleEvent,
)
from . import store

LONGEST_RUN = 30 * 60.0
# Pages take a connection that says nothing for twelve seconds as broken (`SILENCE_MS` in the web client).
_QUIET = 5.0


class Limit:
    """How long the work on an answer may take. While it waits for the user, the clock stands still."""

    def __init__(self, seconds: float) -> None:
        self._left = seconds
        self._timeout: asyncio.Timeout | None = None

    @asynccontextmanager
    async def running(self) -> AsyncGenerator[None]:
        async with asyncio.timeout(self._left) as self._timeout:
            yield

    @property
    def left(self) -> float:
        when = self._timeout.when() if self._timeout else None
        return self._left if when is None else max(0.0, when - asyncio.get_running_loop().time())

    @contextmanager
    def held(self) -> Iterator[None]:
        self._left = self.left
        if self._timeout is not None:
            self._timeout.reschedule(None)
        try:
            yield
        finally:
            if self._timeout is not None:
                self._timeout.reschedule(asyncio.get_running_loop().time() + self._left)


@dataclass(slots=True)
class Asking:
    """One request to the model. An answer with steps takes several."""

    began: float
    first_token: float | None = None
    ended: float | None = None
    usage: Usage = field(default_factory=Usage)


@dataclass(slots=True)
class Said:
    """Words that the user added while the work went on. The model reads them after its next step."""

    step: Step
    text: str
    #: Set once they are saved.
    written: asyncio.Event = field(default_factory=asyncio.Event)


class Question:
    """A step that only the user can allow."""

    def __init__(self, step: Step) -> None:
        self.step = step
        self.answer: asyncio.Future[StepDecision] = asyncio.get_running_loop().create_future()


class Run:
    def __init__(
        self, begun: store.Begun, provider: Provider, model: Model, thinking: Thinking, *, spoken: bool = False
    ) -> None:
        self.id = begun.answer_id
        self.conversation_id = begun.conversation_id
        self.provider = provider
        self.model = model
        self.thinking = thinking
        #: Whether the user talks and listens, instead of writing and reading.
        self.spoken = spoken
        self.started_at = now_ms()
        self.phase: Phase = "waiting"
        self.since = self.started_at
        self.retry: RetryEvent | None = None
        self.content: list[str] = []
        self.reasoning: list[str] = []
        self.omitted = 0
        self.trimmed = False
        self.recalled: Recalled | None = None
        self.halted: Halt | None = None
        #: Files that the answer names and that are not there.
        self.absent: list[str] = []
        self.saved: Message | None = None
        self.title: str | None = None
        self.learned: dict[str, list[Memory]] | None = None
        self.closed = False
        self.stopped_by: ErrorCode | None = None
        self.work: asyncio.Task[Finished] | None = None
        self.task: asyncio.Task[None] | None = None
        self.limit = Limit(LONGEST_RUN)

        #: How many requests there were, the one that goes on, and what they took together.
        self.turn = 0
        self.asking: Asking | None = None
        self.spent = Usage()
        #: How much of the context the last request and its answer took up, in tokens.
        self.filled: int | None = None
        self._text_from = 0
        self._reasoning_from = 0
        self._reasoned = 0.0
        self._reasoning_since: float | None = None

        #: What it does besides writing, by id and in order.
        self.steps: dict[str, Step] = {}
        self.step_log: list[Step] = []
        self.plan: list[PlanItem] = []
        self.question: Question | None = None
        self.words: list[Said] = []
        #: The answer is about to end. Whatever is said now comes too late for it.
        self.deaf = False
        self.pausing = False
        self._going = asyncio.Event()

        self._changed = asyncio.Event()

    # Following

    def changed(self) -> None:
        """Wakes everyone who follows this run."""
        event, self._changed = self._changed, asyncio.Event()
        event.set()

    async def next_change(self) -> None:
        await self._changed.wait()

    def enter(self, phase: Phase) -> None:
        if phase != self.phase:
            self.phase, self.since = phase, now_ms()
            self.changed()

    # Writing

    def begin_turn(self) -> None:
        """Another request to the model. What it writes is set apart from what is there already."""
        self.turn += 1
        self.asking = Asking(time.monotonic())
        self._text_from, self._reasoning_from = len(self.content), len(self.reasoning)

    def _first_token(self) -> float:
        now = time.monotonic()
        if self.asking is not None and self.asking.first_token is None:
            self.asking.first_token = now
        return now

    def add_reasoning(self, text: str) -> None:
        now = self._first_token()
        if self._reasoning_since is None:
            self._reasoning_since = now
        if self.reasoning and len(self.reasoning) == self._reasoning_from:
            text = f"\n\n{text.lstrip()}"
        self.reasoning.append(text)

    def add_text(self, text: str) -> None:
        self._first_token()
        self.end_reasoning()
        if self.content and len(self.content) == self._text_from:
            if not text.strip():
                return  # Nothing but an empty line before a step.
            text = f"\n\n{text.lstrip()}"
        self.content.append(text)

    def end_reasoning(self) -> None:
        if self._reasoning_since is not None:
            self._reasoned += time.monotonic() - self._reasoning_since
            self._reasoning_since = None

    def end_turn(self, finished: Finished) -> None:
        self.end_reasoning()
        self.spent = _sum(self.spent, finished.usage)
        self.filled = _filled(finished.usage)
        if self.asking is not None:
            self.asking.ended = time.monotonic()
            self.asking.usage = finished.usage

    @property
    def text(self) -> str:
        return "".join(self.content)

    @property
    def turn_text(self) -> str:
        """What the model has written in answer to the last request."""
        return "".join(self.content[self._text_from :]).strip()

    @property
    def turn_reasoning(self) -> str:
        return "".join(self.reasoning[self._reasoning_from :]).strip()

    @property
    def has_begun(self) -> bool:
        """Whether anything has come in answer to the last request."""
        return self.asking is not None and self.asking.first_token is not None

    @property
    def reasoning_ms(self) -> int | None:
        """How long the model has been reasoning, or did."""
        if not self.reasoning:
            return None
        going_on = time.monotonic() - self._reasoning_since if self._reasoning_since is not None else 0.0
        return round((self._reasoned + going_on) * 1000)

    # Steps

    def show(self, step: Step) -> None:
        """A step is new, or something about it is different."""
        self.steps[step.id] = step
        self.step_log.append(step)
        self.changed()

    def show_plan(self, plan: list[PlanItem]) -> None:
        self.plan = plan
        self.changed()

    @property
    def current(self) -> Step | None:
        """The step that goes on, or waits for the user."""
        if self.question is not None:
            return self.question.step
        return next((step for step in reversed(self.steps.values()) if step.status in ("asking", "running")), None)

    async def ask(self, step: Step) -> StepDecision:
        """Waits for the user, however long that takes."""
        self.question = Question(step)
        self.show(step)
        self.enter("asking")
        try:
            with self.limit.held():
                return await self.question.answer
        finally:
            self.question = None

    def pause(self) -> None:
        self.pausing = True
        self._going.clear()

    def resume(self) -> None:
        self.pausing = False
        self._going.set()

    async def may_go_on(self) -> None:
        """Returns at once, unless the user wants a pause."""
        if self.pausing:
            before = self.phase
            self.enter("paused")
            with self.limit.held():
                await self._going.wait()
            self.enter(before)

    @property
    def waits(self) -> bool:
        """Whether it needs the user, and no model."""
        return self.phase in ("asking", "paused")

    async def follow(self, start: Message) -> AsyncGenerator[AnyRunEvent | None]:
        """First everything so far, then what is added. `start` is the message as saved at any time.

        None comes now and then while nothing happens, so that a lost connection is noticed.
        """
        text, reasoning, phase = len(self.content), len(self.reasoning), self.phase
        # A provider may have refused before anyone was following. While its pause lasts, that is news.
        retry = None if phase == "retrying" else self.retry
        recalled, plan, steps = self.recalled, self.plan, len(self.step_log)
        so_far = {
            "content": self.text,
            "reasoning": "".join(self.reasoning),
            "reasoning_ms": self.reasoning_ms,
            "recalled": recalled,
            "plan": plan,
            "steps": list(self.steps.values()),
        }
        message = self.saved or start.model_copy(update=so_far)
        yield SnapshotEvent(type="snapshot", message=message, phase=phase, since=self.since)
        done = titled = taught = False
        while True:
            # Taken before looking, so a change in the meantime is not missed.
            changed = self._changed
            if self.retry is not retry and self.retry is not None:
                yield self.retry
            retry = self.retry
            if self.phase != phase:
                phase = self.phase
                # What follows the answer is only of interest once the answer is there.
                if phase != "learning" or self.saved is None or done:
                    yield PhaseEvent(type="phase", phase=phase, since=self.since)
            if self.recalled is not recalled and self.recalled is not None:
                recalled = self.recalled
                yield RecalledEvent(type="recalled", recalled=recalled)
            # Several pieces travel together if the reader is slower than the model.
            if len(self.reasoning) > reasoning:
                piece, reasoning = "".join(self.reasoning[reasoning:]), len(self.reasoning)
                yield ReasoningEvent(type="reasoning", text=piece)
            if len(self.content) > text:
                piece, text = "".join(self.content[text:]), len(self.content)
                yield TextEvent(type="text", text=piece)
            if self.plan is not plan:
                plan = self.plan
                yield PlanEvent(type="plan", plan=plan)
            if len(self.step_log) > steps:
                news, steps = self.step_log[steps:], len(self.step_log)
                for step in _latest(news):
                    yield StepEvent(type="step", step=step)
            if self.saved is not None and not done:
                done = True
                yield DoneEvent(type="done", message=self.saved)
                if phase == "learning":
                    yield PhaseEvent(type="phase", phase=phase, since=self.since)
            if self.title is not None and not titled:
                titled = True
                yield TitleEvent(type="title", title=self.title)
            if self.learned is not None and not taught:
                taught = True
                yield LearnedEvent(type="learned", learned=self.learned)
            if self.closed:
                return
            try:
                async with asyncio.timeout(_QUIET):
                    await changed.wait()
            except TimeoutError:
                yield None


def _latest(steps: Sequence[Step]) -> list[Step]:
    """Of each step only how it is now."""
    return list({step.id: step for step in steps}.values())


def _filled(usage: Usage) -> int | None:
    """How much of the context a request and its answer take up. Thoughts are not sent again."""
    if usage.input is None:
        return None
    return usage.input + (usage.output or 0) - (usage.reasoning or 0)


def _sum(one: Usage, other: Usage) -> Usage:
    """What two requests took. What a provider did not say counts as nothing, unless it never said it."""

    def both(a: int | None, b: int | None) -> int | None:
        return None if a is None and b is None else (a or 0) + (b or 0)

    return Usage(
        input=both(one.input, other.input),
        output=both(one.output, other.output),
        reasoning=both(one.reasoning, other.reasoning),
        cached=both(one.cached, other.cached),
    )
