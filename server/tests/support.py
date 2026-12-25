"""Test doubles. They exist only here and are never part of the product."""

import asyncio
import itertools
import json
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Sequence
from typing import Any

import httpx

from argus.errors import ProviderError
from argus.providers.base import (
    Balance,
    Calling,
    Event,
    Finished,
    Message,
    Model,
    ReasoningDelta,
    Request,
    TextDelta,
    ToolCall,
    Usage,
)

MODEL = Model("fake", "small", "Small", context=8000, max_output=4000, thinking=("off", "on"), tools=True)
SEEING = Model("fake", "seeing", "Seeing", context=8000, max_output=4000, vision=True)
#: One with room for all tools.
LARGE = Model("fake", "large", "Large", context=200_000, max_output=8000, thinking=("off", "on"), tools=True)
_numbers = itertools.count(1)

type Step = Event | ProviderError | asyncio.Event | float


#: What is answered to each kind of request for JSON, unless a test prepared something else.
_USUAL = {
    "_Title": '{"title": "A short title"}',
    "_Notes": '{"notes": []}',
    "_WordLists": '{"notes": []}',
    "_Pairs": '{"pairs": []}',
    "_Summary": '{"text": "We talked.", "words": {"uzbek": [], "russian": [], "english": []}}',
    "_Answer": '{"changes": [], "cannot": "unclear"}',
    "_Outline": '{"subject": "A subject", "topics": ["A topic"]}',
    "_Lessons": '{"notes": []}',
    "_Picks": '{"notes": []}',
    "_Relations": '{"pairs": []}',
    "_Questions": '{"questions": []}',
    "_Judgement": '{"verdict": "wrong"}',
    "_Check": '{"met": []}',
    "_Solution": '{"known": false, "answer": ""}',
    "_Idea": '{"kind": "nothing", "text": "", "reason": "It was bad luck."}',
    "_Verdict": '{"reason": "It is as it should be.", "fulfilled": true}',
}


class FakeProvider:
    """Plays prepared scripts, one per request, and remembers what it was asked."""

    id = "fake"
    label = "Fake"

    def __init__(self, *scripts: Sequence[Step]) -> None:
        self.scripts = list(scripts)
        #: Answers to requests for JSON, by the name of the shape. A function gets the request.
        #: After an event nothing comes: the request waits.
        self.json: dict[str, list[object]] = {}
        #: What is seen in the pictures of the library, one text or failure after the other.
        self.looks: list[object] = []
        self.requests: list[Request] = []
        #: The events at which scripts have arrived.
        self.held: list[asyncio.Event] = []
        self.closed_early = 0
        self.known = [MODEL, SEEING, LARGE]

    def setup(self) -> None:
        return None

    async def models(self) -> list[Model]:
        return self.known

    async def balance(self) -> list[Balance] | None:
        return None

    async def close(self) -> None:
        return None

    async def stream(self, request: Request) -> AsyncGenerator[Event]:
        self.requests.append(request)
        shape = request.json_schema["title"] if request.json_schema else ""
        if is_look(request):
            reply = self.looks.pop(0) if self.looks else "NOTHING"
            reply = reply(request) if callable(reply) else reply
            script: Sequence[Step] = answer(reply) if isinstance(reply, str) else [reply]  # type: ignore[list-item]
        elif shape in _USUAL and not (shape == "_Title" and self.scripts and self.scripts[0][0] == TITLE):
            prepared = self.json.get(shape)
            reply = prepared.pop(0) if prepared else _USUAL[shape]
            reply = reply(request) if callable(reply) else reply
            script = (
                [reply]
                if isinstance(reply, ProviderError | asyncio.Event)
                else answer(reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False))
            )
        else:
            script = self.scripts.pop(0) if self.scripts else answer("Hello!")
            script = script[1:] if script[0] == TITLE else script
        complete = False
        try:
            for step in script:
                match step:
                    case ProviderError():
                        raise step
                    case asyncio.Event():
                        self.held.append(step)
                        await step.wait()
                    case float():
                        await asyncio.sleep(step)
                    case _:
                        yield step
            complete = True
        finally:
            self.closed_early += not complete

    def asked(self, shape: str = "") -> list[Request]:
        """The requests for one kind of JSON, or those for answers."""
        found = [r for r in self.requests if (r.json_schema["title"] if r.json_schema else "") == shape]
        return [r for r in found if not is_look(r)]

    def looked(self) -> list[Request]:
        """The requests to look at a picture for the library."""
        return [r for r in self.requests if is_look(r)]


async def until(condition: Callable[[], object]) -> None:
    """Waits for what is about to happen, however busy this computer is."""
    async with asyncio.timeout(10):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.002)


def is_look(request: Request) -> bool:
    """Whether the library wants to know what a picture shows."""
    start = request.messages[0].text[:20]
    return bool(request.messages[-1].images) and start.startswith(("You see", "Somebody wants"))


#: As the first step of a script: it is meant for the request for a title.
TITLE = -1.0


def answer(text: str, usage: Usage | None = None) -> list[Step]:
    return [
        *(TextDelta(word) for word in text.split(" ")[:1]),
        *(TextDelta(" " + w) for w in text.split(" ")[1:]),
        Finished("stop", usage or Usage(input=10, output=5)),
    ]


def wants(*calls: tuple[str, dict[str, Any]], text: str = "", thoughts: str = "") -> list[Step]:
    """The model asks for tools: their names and arguments."""
    made = tuple(
        ToolCall(f"call-{next(_numbers)}", name, json.dumps(arguments, ensure_ascii=False))
        for name, arguments in calls
    )
    return [
        *([ReasoningDelta(thoughts)] if thoughts else []),
        *([TextDelta(text)] if text else []),
        Calling(),
        Finished("tool_calls", Usage(input=100, output=20), made),
    ]


def texts(messages: Sequence[Message]) -> list[tuple[str, str]]:
    """What a model was sent, without the notes about the language of its answer."""
    return [
        (message.role, message.text.split("\n\n[Answer in ")[0]) for message in messages if message.role != "system"
    ]


def replying(
    *replies: httpx.Response | Exception | Callable[[httpx.Request], httpx.Response],
) -> tuple[httpx.MockTransport, list[httpx.Request]]:
    """A transport that gives these replies in order."""
    seen: list[httpx.Request] = []
    left = list(replies)

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        reply = left.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, httpx.Response) else reply(request)

    return httpx.MockTransport(handle), seen


async def _pieces(data: bytes, size: int) -> AsyncIterator[bytes]:
    for start in range(0, len(data), size):
        yield data[start : start + size]


def sse(*chunks: dict[str, Any] | str, size: int = 7, done: bool = True) -> httpx.Response:
    """Server-sent events, cut into small pieces at awkward places."""
    lines = [c if isinstance(c, str) else f"data: {json.dumps(c, ensure_ascii=False)}" for c in chunks]
    data = ("\n\n".join([*lines, *(["data: [DONE]"] if done else [])]) + "\n\n").encode()
    return httpx.Response(200, content=_pieces(data, size))


def ndjson(*chunks: dict[str, Any]) -> httpx.Response:
    data = "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in chunks).encode()
    return httpx.Response(200, content=_pieces(data, 11))
