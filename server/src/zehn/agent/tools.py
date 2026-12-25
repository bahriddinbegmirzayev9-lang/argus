"""What a tool is: something that a model can ask for, and that this program carries out.

A tool never acts on its own. First it says exactly what it would do (`prepare`). Then `permissions` decides whether
that is allowed, refused, or up to the user. Only then it is done.
"""

import asyncio
import json
from collections import Counter
from collections.abc import Awaitable, Callable, Coroutine, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from ..chat.material import Numbers
from ..desktop.bridge import Sight
from ..errors import AppError, ErrorCode
from ..providers import base
from ..schemas import Effect, Permissions, Preview, Reason, ToolName, Touched
from .places import Folder


class Arguments(BaseModel):
    """What a model says a tool should do. Everything that was not asked for is refused."""

    model_config = ConfigDict(frozen=True, extra="forbid")


@dataclass(frozen=True, slots=True)
class Result:
    #: For the model.
    text: str
    touched: Sequence[Touched] = ()
    #: Whether the effect was found to be there afterwards.
    checked: bool | None = None
    #: Whether it holds something that others have written. Then it is marked as material.
    material: bool = False
    #: What stands before such material, and does not come from others.
    note: str = ""
    #: Whether more was given to the answer, which its page should show.
    recalled: bool = False
    #: It ended, but not as it should have.
    error: ErrorCode | None = None
    #: What the model reads now, and what is not written down anywhere, such as what is on the screen. It is material.
    passing: str = ""


@dataclass(frozen=True, slots=True)
class Prepared:
    """What a tool would do, to the letter."""

    act: Callable[[], Awaitable[Result]]
    effect: Effect
    #: What makes it more than ordinary.
    reasons: Sequence[Reason] = ()
    #: What a permission "for the rest of this task" covers, such as a folder.
    scope: str = ""
    preview: Preview | None = None
    #: Whether something of what the model knows could get to where others than this computer's models can read it.
    leaves: bool = False
    #: What it is about, if its arguments do not say that.
    about: str = ""


@dataclass(slots=True)
class Work:
    """An answer, as the tools see it."""

    conversation_id: str
    answer_id: str
    model: base.Model
    permissions: Permissions
    folders: Sequence[Folder]
    #: The language that the user writes in, such as "uz". Empty if it cannot be told.
    language: str
    #: Whether the memory and other conversations may be used.
    use_memory: bool
    numbers: Numbers
    #: The change to the program itself that the conversation is about.
    change_id: str | None = None
    #: Addresses that stand in what the user wrote or in what was found. Others were made up by the model.
    addresses: set[str] = field(default_factory=set)
    #: How many pages of each site were opened.
    visits: Counter[str] = field(default_factory=Counter)
    #: Whether it has read something from the web, which may try to tell it what to do.
    influenced: bool = False
    #: Whether it has read something that is to stay on this computer. Only models that run here can.
    private: bool = False
    #: The step that goes on now, and what it has changed so far. If it is stopped halfway, that has to be known.
    step_id: str = ""
    done: list[Touched] = field(default_factory=list)
    #: How many steps there were, and how many of them were the same again and again.
    count: int = 0
    repeated: int = 0
    #: What the user has allowed for the rest of the work: tools, and what they may be used for.
    granted: set[tuple[str, str]] = field(default_factory=set)
    #: How often each call was made.
    calls: Counter[tuple[str, str]] = field(default_factory=Counter)
    #: What was seen on the screen last.
    sight: Sight | None = None
    #: What the model had been shown when it asked for the steps that go on now. The numbers of windows and buttons,
    #: and the places in the picture, are those in it.
    known: Sight | None = None
    #: One of these steps has not worked. Those after it were asked for in the belief that it would.
    stuck: bool = False
    #: The window in which a command stands that the user has agreed to, and that only has to be sent.
    typed: int | None = None
    #: Pictures that the model is to see with what it is told next: those that it has asked for, and how the window
    #: looks after the last step.
    pictures: list[base.Image] = field(default_factory=list)
    view: base.Image | None = None
    #: Whether the user has said something in the meantime, so that nobody waits for anything else any more.
    heard: Callable[[], bool] = lambda: False
    #: While it waits for the user, the time that the work may take stands still.
    held: Callable[[], AbstractContextManager[None]] = nullcontext

    @property
    def room(self) -> int:
        """How many characters one result may have."""
        return max(2500, min(24_000, self.model.context // 5 * 3))


@dataclass(frozen=True, slots=True)
class Tool[A: Arguments]:
    name: ToolName
    #: The strongest effect that it can have.
    effect: Effect
    arguments: type[A]
    #: For the model.
    description: str
    #: The argument that says most, for a line on the screen.
    about: Callable[[A], str]
    prepare: Callable[[Work, A], Awaitable[Prepared]]
    #: How long it may take.
    seconds: float = 30.0
    #: What it can also be, weaker than that. As long as this is allowed, it is there.
    also: Effect | None = None
    #: What takes its place once the user has given full control.
    with_full_control: "Tool[Any] | None" = None

    @property
    def least(self) -> Effect:
        return self.also or self.effect

    def offer(self) -> base.Tool:
        return base.Tool(self.name, " ".join(self.description.split()), _schema(self.arguments))

    def understand(self, text: str) -> A:
        """The arguments, checked. Raises `AppError` with an explanation that a model can use."""
        try:
            return self.arguments.model_validate_json(text or "{}")
        except ValidationError as error:
            problems = [
                f"{'.'.join(map(str, problem['loc'])) or 'arguments'}: {problem['msg']}"
                for problem in error.errors(include_url=False, include_input=False)[:5]
            ]
            raise AppError(422, ErrorCode.BAD_ARGUMENTS, "; ".join(problems)) from None


async def whole[T](work: Coroutine[Any, Any, T]) -> T:
    """Carries something out to its end, even if the answer is stopped in the middle of it."""
    task = asyncio.ensure_future(work)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.wait({task})
        raise


def cut(text: str, room: int) -> str:
    return text if len(text) <= room else f"{text[:room]}\n[Cut: {len(text) - room} more characters]"


def _schema(arguments: type[BaseModel]) -> dict[str, Any]:
    """JSON Schema without what a model does not need: titles, and definitions that stand elsewhere."""
    whole = arguments.model_json_schema()
    definitions: Mapping[str, Any] = whole.pop("$defs", {})

    def plain(node: Any, *, names: bool = False) -> Any:
        if isinstance(node, list):
            return [plain(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return plain(definitions[node["$ref"].rpartition("/")[2]])
        return {
            key: plain(value, names=key == "properties")
            for key, value in node.items()
            if names or key not in ("title", "additionalProperties")
        }

    found: dict[str, Any] = plain(whole)
    found.pop("description", None)
    found.setdefault("properties", {})
    return found


def cost(tools: Sequence[base.Tool]) -> str:
    """The text that a model has to read to know its tools."""
    return json.dumps([(tool.name, tool.description, tool.parameters) for tool in tools], ensure_ascii=False)
