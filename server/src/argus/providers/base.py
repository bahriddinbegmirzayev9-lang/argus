"""What every model provider offers.

A provider turns a `Request` into a stream of events. Nothing outside this folder depends on which
provider or model is in use, so adding one means adding a file here.
"""

from collections.abc import AsyncGenerator, Hashable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from ..errors import ErrorCode

type Thinking = Literal["off", "on", "low", "high", "max"]
type FinishReason = Literal["stop", "length", "filtered", "tool_calls"]


@dataclass(frozen=True, slots=True)
class Model:
    provider: str
    #: The provider's own identifier.
    name: str
    label: str
    #: Tokens the model can take in and give out together.
    context: int
    max_output: int
    thinking: tuple[Thinking, ...] = ("off",)
    default_thinking: Thinking = "off"
    vision: bool = False
    tools: bool = False
    #: What it is called where it comes from.
    origin: str = ""
    #: True only when nothing leaves this computer.
    local: bool = False
    #: Size in bytes, for models stored on this computer.
    size: int | None = None
    #: Larger than this computer's memory. It may run, but very slowly.
    exceeds_memory: bool = False

    @property
    def id(self) -> str:
        return f"{self.provider}/{self.name}"

    def pick_thinking(self, wanted: Thinking | None) -> Thinking:
        """The supported level closest to what the user asked for."""
        if wanted in self.thinking:
            return wanted
        if wanted is None or wanted == "off" or self.thinking == ("off",):
            return self.default_thinking
        # "on" and the graded levels stand for each other on models that only know one kind.
        return "on" if "on" in self.thinking else self.default_thinking


@dataclass(frozen=True, slots=True)
class Image:
    media_type: str
    data: bytes = field(repr=False)


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    #: JSON text exactly as the model wrote it. It is untrusted and must be validated before use.
    arguments: str


@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    description: str
    #: JSON Schema of the arguments.
    parameters: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Message:
    role: Literal["system", "user", "assistant", "tool"]
    text: str = ""
    images: tuple[Image, ...] = ()
    #: The model's own reasoning. Some providers need it back while tools are in use.
    reasoning: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    #: On a "tool" message: the call it answers, and the tool's name.
    tool_call_id: str = ""
    tool_name: str = ""


@dataclass(frozen=True, slots=True)
class Request:
    model: Model
    messages: Sequence[Message]
    thinking: Thinking = "off"
    max_output: int | None = None
    tools: Sequence[Tool] = ()
    #: Whether it may still call them. If not, it can only write.
    may_call: bool = True
    #: Ask for one JSON object of this shape. Use `structured.ask`, which also checks the answer.
    json_schema: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class Usage:
    """Tokens as counted by the provider. None means the provider did not say."""

    input: int | None = None
    output: int | None = None
    #: Part of `output`.
    reasoning: int | None = None
    #: Part of `input`.
    cached: int | None = None


@dataclass(frozen=True, slots=True)
class ReasoningDelta:
    text: str


@dataclass(frozen=True, slots=True)
class TextDelta:
    text: str


@dataclass(frozen=True, slots=True)
class Calling:
    """The model is writing down what a tool is to do. The whole call comes with `Finished`."""


@dataclass(frozen=True, slots=True)
class Loading:
    """A local model is being read into memory, which takes a while."""


@dataclass(frozen=True, slots=True)
class Retrying:
    """The last attempt failed before it produced anything. Another one follows after `delay` seconds."""

    attempt: int
    attempts: int
    delay: float
    code: ErrorCode


@dataclass(frozen=True, slots=True)
class Finished:
    reason: FinishReason
    usage: Usage = Usage()
    tool_calls: tuple[ToolCall, ...] = ()


type Event = ReasoningDelta | TextDelta | Calling | Loading | Retrying | Finished


@dataclass(frozen=True, slots=True)
class Balance:
    """Amounts are kept as the text the provider sent, so nothing is lost to rounding."""

    currency: str
    total: str


class Provider(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def label(self) -> str: ...

    def setup(self) -> Hashable:
        """The settings that count now. What was learned with other ones, such as another key, is outdated."""
        ...

    async def models(self) -> list[Model]:
        """The models that can be used right now. Raises `ProviderError`."""
        ...

    def stream(self, request: Request) -> AsyncGenerator[Event]:
        """Ends with exactly one `Finished`, or raises `ProviderError`."""
        ...

    async def balance(self) -> list[Balance] | None:
        """Money left on the account, or None if the provider has no such thing."""
        ...

    async def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class EmbeddingModel:
    """A model that turns texts into vectors. Texts that mean something similar have similar vectors."""

    name: str
    size: int
    #: Changes with every version, because vectors of different versions do not fit together.
    version: str


@runtime_checkable
class Embedder(Protocol):
    """A provider that can do this too. Everything stays on this computer."""

    async def embedding_models(self) -> list[EmbeddingModel]:
        """Those that are on this computer. Raises `ProviderError`."""
        ...

    async def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        """One vector for each text."""
        ...

    def fetch(self, model: str) -> AsyncGenerator[int]:
        """Brings a model from the internet, and says how many bytes of it have arrived."""
        ...
