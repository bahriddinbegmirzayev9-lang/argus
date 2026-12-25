"""DeepSeek's chat API.

Written against the official documentation as of 22 December 2026:
https://api-docs.deepseek.com/api/create-chat-completion and the guides next to it.
"""

import base64
import json
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any

import httpx

from ..errors import ErrorCode, ProviderError
from .base import (
    Balance,
    Calling,
    Event,
    Finished,
    FinishReason,
    Image,
    Message,
    Model,
    ReasoningDelta,
    Request,
    TextDelta,
    Thinking,
    ToolCall,
    Usage,
)
from .transport import (
    error_text,
    is_loopback,
    lines,
    parse_json,
    retry_after,
    translated_errors,
    with_retries,
)

DEFAULT_URL = "https://api.deepseek.com"
#: Offered first when the user has not chosen a model.
PREFERRED = "deepseek-flash"

_LEVELS: tuple[Thinking, ...] = ("low", "high", "max")
# Used only where the model list leaves a field out, which the documentation allows.
_USUAL_CONTEXT = 1_048_576
_USUAL_OUTPUT = 393_216

_FINISH: dict[str, FinishReason] = {
    "stop": "stop",
    "length": "length",
    "content_filter": "filtered",
    "tool_calls": "tool_calls",
}

_STATUS: dict[int, tuple[ErrorCode, bool]] = {
    400: (ErrorCode.REFUSED_REQUEST, False),
    401: (ErrorCode.BAD_KEY, False),
    402: (ErrorCode.NO_BALANCE, False),
    404: (ErrorCode.MODEL_MISSING, False),
    408: (ErrorCode.TIMEOUT, True),
    413: (ErrorCode.TOO_LONG, False),
    422: (ErrorCode.REFUSED_REQUEST, False),
    429: (ErrorCode.RATE_LIMITED, True),
    500: (ErrorCode.PROVIDER_FAILED, True),
    502: (ErrorCode.PROVIDER_FAILED, True),
    503: (ErrorCode.OVERLOADED, True),
    504: (ErrorCode.TIMEOUT, True),
}


@dataclass(frozen=True, slots=True)
class Access:
    key: str | None = field(repr=False)
    url: str = DEFAULT_URL


class DeepSeek:
    id = "deepseek"
    label = "DeepSeek"

    def __init__(self, access: Callable[[], Access], transport: httpx.AsyncBaseTransport | None = None) -> None:
        #: Called for every request, so a key added to `.env` works at once.
        self._access = access
        # DeepSeek sends keep-alive comments while a request waits, so two silent minutes mean trouble.
        timeout = httpx.Timeout(connect=10, read=120, write=60, pool=10)
        self._http = httpx.AsyncClient(timeout=timeout, transport=transport)

    async def close(self) -> None:
        await self._http.aclose()

    def setup(self) -> Access:
        return self._access()

    async def models(self) -> list[Model]:
        answer = await self._get("/models")
        found = [_model(entry) for entry in answer.get("data", []) if isinstance(entry, dict) and entry.get("id")]
        return sorted(found, key=lambda model: model.name != PREFERRED)

    async def balance(self) -> list[Balance]:
        answer = await self._get("/user/balance")
        return [
            Balance(currency=str(entry.get("currency", "")), total=str(entry.get("total_balance", "")))
            for entry in answer.get("balance_infos", [])
        ]

    def stream(self, request: Request) -> AsyncGenerator[Event]:
        return with_retries(lambda: self._attempt(request))

    def _open(self, path: str) -> tuple[str, dict[str, str]]:
        access = self._access()
        if not access.key:
            raise ProviderError(ErrorCode.NO_KEY)
        if not access.url.startswith("https://") and not is_loopback(access.url):
            raise ProviderError(ErrorCode.REFUSED_REQUEST, "DEEPSEEK_BASE_URL must start with https://")
        if not access.key.isascii() or not access.key.isprintable():
            raise ProviderError(ErrorCode.BAD_KEY, "the key contains characters that no key has")
        return access.url.rstrip("/") + path, {"authorization": f"Bearer {access.key}"}

    async def _get(self, path: str) -> dict[str, Any]:
        url, headers = self._open(path)
        with translated_errors():
            async with self._http.stream("GET", url, headers=headers, timeout=15) as response:
                await _raise_for_status(response)
                return parse_json((await response.aread()).decode("utf-8", "replace"))

    async def _attempt(self, request: Request) -> AsyncGenerator[Event]:
        url, headers = self._open("/chat/completions")
        calls: dict[int, dict[str, str]] = {}
        reason: str | None = None
        usage = Usage()
        words = _Words()
        with translated_errors():
            async with self._http.stream("POST", url, headers=headers, json=_body(request)) as response:
                await _raise_for_status(response)
                async with aclosing(lines(response)) as received:
                    async for line in received:
                        if not line.startswith("data:"):
                            continue  # Blank lines and ": keep-alive" comments.
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        chunk = parse_json(data)
                        if chunk.get("error"):
                            raise ProviderError(ErrorCode.PROVIDER_FAILED, str(chunk["error"])[:300], retryable=True)
                        if counted := chunk.get("usage"):
                            usage = _usage(counted)
                        for choice in chunk.get("choices") or ():
                            delta = choice.get("delta") or {}
                            if text := delta.get("reasoning_content"):
                                yield ReasoningDelta(text)
                            if (text := delta.get("content")) and (text := words.pass_on(text)):
                                yield TextDelta(text)
                            for part in delta.get("tool_calls") or ():
                                _collect(calls, part)
                                yield Calling()
                            reason = choice.get("finish_reason") or reason
        if reason in (None, "aborted"):
            raise ProviderError(ErrorCode.CUT_OFF, "the answer ended early", retryable=True)
        if reason == "insufficient_system_resource":
            raise ProviderError(ErrorCode.OVERLOADED, reason, retryable=True)
        if words.held:
            yield TextDelta(words.held)
        yield Finished(_FINISH.get(reason, "stop"), usage, _finished_calls(calls))


class _Words:
    """What the model writes for the user.

    If it wants to use a tool where it may not, DeepSeek writes the call into its text, in marks of its own. These
    are for nobody to read, and nothing of use comes after them.
    """

    _MARKS = ("<｜｜DSML", "<｜tool")

    def __init__(self) -> None:
        #: The end of the text so far, if such a mark may begin there.
        self.held = ""
        self._over = False

    def pass_on(self, piece: str) -> str:
        """The part of it that can be shown now."""
        if self._over:
            return ""
        text = self.held + piece
        self.held = ""
        at = min((at for mark in self._MARKS if (at := text.find(mark)) >= 0), default=-1)
        if at >= 0:
            self._over = True
            return text[:at]
        for length in range(min(len(text), max(map(len, self._MARKS)) - 1), 0, -1):
            if any(mark.startswith(text[-length:]) for mark in self._MARKS):
                self.held = text[-length:]
                return text[:-length]
        return text


async def _raise_for_status(response: httpx.Response) -> None:
    if response.is_success:
        return
    code, retryable = _STATUS.get(response.status_code, (ErrorCode.PROVIDER_FAILED, response.status_code >= 500))
    text = await error_text(response)
    if code is ErrorCode.REFUSED_REQUEST and "context length" in text.lower():
        code = ErrorCode.TOO_LONG
    detail = f"HTTP {response.status_code}" + (f": {text}" if text else "")
    raise ProviderError(code, detail, retryable=retryable, retry_after=retry_after(response))


def _model(entry: dict[str, Any]) -> Model:
    name = str(entry["id"])
    levels = (entry.get("effort") or {}).get("supported_levels") or _LEVELS
    thinking: tuple[Thinking, ...] = ("off", *(level for level in _LEVELS if level in levels))
    usual = (entry.get("effort") or {}).get("default_level", "high")
    return Model(
        provider="deepseek",
        name=name,
        label=str(entry.get("name") or name),
        context=int(entry.get("context_window") or _USUAL_CONTEXT),
        max_output=int(entry.get("max_output_tokens") or _USUAL_OUTPUT),
        thinking=thinking,
        default_thinking=usual if usual in thinking else thinking[-1],
        vision="image" in (entry.get("input_modalities") or ()),
        tools=True,
    )


def _body(request: Request) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": request.model.name,
        "messages": [_message(message) for message in request.messages],
        "stream": True,
        "stream_options": {"include_usage": True},
        "thinking": {"type": "disabled" if request.thinking == "off" else "enabled"},
    }
    if request.thinking in _LEVELS:
        body["reasoning_effort"] = request.thinking
    if request.max_output is not None:
        body["max_tokens"] = request.max_output
    if request.tools:
        body["tools"] = [
            {
                "type": "function",
                "function": {"name": t.name, "description": t.description, "parameters": t.parameters},
            }
            for t in request.tools
        ]
        if not request.may_call:
            # They are still sent, so that DeepSeek can reuse its work on the beginning.
            body["tool_choice"] = "none"
    if request.json_schema is not None:
        # The API promises valid JSON but knows no schemas, so `structured.ask` checks the shape.
        body["response_format"] = {"type": "json_object"}
    return body


def _message(message: Message) -> dict[str, Any]:
    if message.role == "tool":
        return {"role": "tool", "tool_call_id": message.tool_call_id, "content": message.text}
    found: dict[str, Any] = {"role": message.role, "content": message.text}
    if message.images:
        found["content"] = [
            *({"type": "image_url", "image_url": {"url": _data_url(image)}} for image in message.images),
            {"type": "text", "text": message.text},
        ]
    if message.role == "assistant" and (message.reasoning or message.tool_calls):
        # With thinking on, a call without it is refused, although the model often has not thought before a call.
        found["reasoning_content"] = message.reasoning
    if message.tool_calls:
        found["tool_calls"] = [
            {"id": call.id, "type": "function", "function": {"name": call.name, "arguments": call.arguments}}
            for call in message.tool_calls
        ]
    return found


def _data_url(image: Image) -> str:
    return f"data:{image.media_type};base64,{base64.b64encode(image.data).decode('ascii')}"


def _collect(calls: dict[int, dict[str, str]], part: dict[str, Any]) -> None:
    """The first piece of a call has its id and name. Later pieces only add to the arguments."""
    call = calls.setdefault(int(part.get("index", 0)), {"id": "", "name": "", "arguments": ""})
    function = part.get("function") or {}
    call["id"] = part.get("id") or call["id"]
    call["name"] = function.get("name") or call["name"]
    call["arguments"] += function.get("arguments") or ""


def _finished_calls(calls: dict[int, dict[str, str]]) -> tuple[ToolCall, ...]:
    return tuple(ToolCall(c["id"], c["name"], c["arguments"] or json.dumps({})) for _, c in sorted(calls.items()))


def _usage(counted: dict[str, Any]) -> Usage:
    return Usage(
        input=counted.get("prompt_tokens"),
        output=counted.get("completion_tokens"),
        reasoning=(counted.get("completion_tokens_details") or {}).get("reasoning_tokens"),
        cached=counted.get("prompt_cache_hit_tokens"),
    )
