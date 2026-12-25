"""Models that run on this computer through Ollama. See https://docs.ollama.com/api."""

import base64
import json
import os
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any

import httpx

from ..errors import ErrorCode, ProviderError
from .base import (
    Balance,
    EmbeddingModel,
    Event,
    Finished,
    FinishReason,
    Loading,
    Message,
    Model,
    ReasoningDelta,
    Request,
    TextDelta,
    ToolCall,
    Usage,
)
from .transport import error_text, is_loopback, lines, parse_json, translated_errors, with_retries

DEFAULT_URL = "http://127.0.0.1:11434"
#: Ollama reserves memory for the whole context, so this is a trade between length and speed.
DEFAULT_CONTEXT = 8192


@dataclass(frozen=True, slots=True)
class Options:
    url: str = DEFAULT_URL
    context: int = DEFAULT_CONTEXT


def _memory_bytes() -> int:
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


class Ollama:
    id = "ollama"
    label = "Ollama"

    def __init__(self, options: Callable[[], Options], transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._options = options
        # Ollama is silent while it loads a model and reads a long prompt, which can take minutes.
        timeout = httpx.Timeout(connect=3, read=600, write=60, pool=10)
        # No proxy: the default address is this computer.
        self._http = httpx.AsyncClient(timeout=timeout, transport=transport, trust_env=False)

    async def close(self) -> None:
        await self._http.aclose()

    async def balance(self) -> list[Balance] | None:
        return None

    def setup(self) -> Options:
        return self._options()

    async def models(self) -> list[Model]:
        options = self._options()
        with translated_errors():
            async with self._http.stream("GET", options.url.rstrip("/") + "/api/tags", timeout=5) as response:
                await _raise_for_status(response)
                answer = parse_json((await response.aread()).decode("utf-8", "replace"))
        memory = _memory_bytes()
        found = [
            _model(entry, options, memory)
            for entry in answer.get("models") or ()
            # Embedding models cannot hold a conversation.
            if "completion" in entry.get("capabilities", ("completion",))
        ]
        # Ollama lists the newest first. Models that fit in memory go before those that do not.
        return sorted(found, key=lambda model: model.exceeds_memory)

    def stream(self, request: Request) -> AsyncGenerator[Event]:
        return with_retries(lambda: self._attempt(request))

    # Vectors

    async def embedding_models(self) -> list[EmbeddingModel]:
        url = self._options().url
        if not is_loopback(url):
            return []  # They read everything, also what must not leave this computer.
        with translated_errors():
            response = await self._http.get(url.rstrip("/") + "/api/tags", timeout=5)
            await _raise_for_status(response)
        return [
            EmbeddingModel(str(entry["model"]), int(entry.get("size") or 0), str(entry.get("digest") or "")[:12])
            for entry in parse_json(response.text).get("models") or ()
            if "embedding" in (entry.get("capabilities") or ()) and not entry.get("remote_host")
        ]

    async def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        body = {
            "model": model,
            "input": list(texts),
            "keep_alive": "30m",
            # These models are small. On the graphics card they would push the one out that answers.
            "options": {"num_gpu": 0},
        }
        with translated_errors():
            response = await self._http.post(self._options().url.rstrip("/") + "/api/embed", json=body)
            await _raise_for_status(response)
        found = parse_json(response.text).get("embeddings") or []
        if len(found) != len(texts):
            raise ProviderError(ErrorCode.BAD_OUTPUT, f"{len(found)} vectors for {len(texts)} texts")
        return found

    async def fetch(self, model: str) -> AsyncGenerator[int]:
        arrived: dict[str, int] = {}
        with translated_errors():
            url = self._options().url.rstrip("/") + "/api/pull"
            async with self._http.stream("POST", url, json={"model": model}) as response:
                await _raise_for_status(response)
                async with aclosing(lines(response)) as received:
                    async for line in received:
                        if not line.strip():
                            continue
                        step = parse_json(line)
                        if step.get("error"):
                            raise _failed_fetch(str(step["error"])[:300])
                        if step.get("status") == "success":
                            return
                        if step.get("digest"):
                            arrived[str(step["digest"])] = int(step.get("completed") or 0)
                            yield sum(arrived.values())
        raise ProviderError(ErrorCode.CUT_OFF, "the download ended early", retryable=True)

    async def _is_loaded(self, options: Options, model: Model) -> bool:
        """Whether the model is in memory. Only used to explain a wait, so a failure does not matter."""
        try:
            response = await self._http.get(options.url.rstrip("/") + "/api/ps", timeout=2)
            loaded = parse_json(response.text).get("models") or ()
        except (httpx.HTTPError, ProviderError):
            return True
        return any(m.get("model") == model.name and m.get("context_length") == model.context for m in loaded)

    async def _attempt(self, request: Request) -> AsyncGenerator[Event]:
        options = self._options()
        calls: list[ToolCall] = []
        last: dict[str, Any] | None = None
        if not await self._is_loaded(options, request.model):
            yield Loading()
        with translated_errors():
            url = options.url.rstrip("/") + "/api/chat"
            async with self._http.stream("POST", url, json=_body(request)) as response:
                await _raise_for_status(response)
                async with aclosing(lines(response)) as received:
                    async for line in received:
                        if not line.strip():
                            continue
                        chunk = parse_json(line)
                        if chunk.get("error"):
                            raise _failure(500, str(chunk["error"])[:300])
                        message = chunk.get("message") or {}
                        if text := message.get("thinking"):
                            yield ReasoningDelta(text)
                        if text := message.get("content"):
                            yield TextDelta(text)
                        for call in message.get("tool_calls") or ():
                            function = call.get("function") or {}
                            arguments = json.dumps(function.get("arguments") or {}, ensure_ascii=False)
                            number = call.get("id") or f"call_{len(calls)}"
                            calls.append(ToolCall(number, str(function.get("name", "")), arguments))
                        if chunk.get("done"):
                            last = chunk
                            break
        if last is None:
            raise ProviderError(ErrorCode.CUT_OFF, "the answer ended early", retryable=True)
        usage = Usage(
            input=last.get("prompt_eval_count"),
            output=last.get("eval_count"),
            cached=last.get("prompt_eval_cached_count"),
        )
        reason: FinishReason = "tool_calls" if calls else "stop"
        if last.get("done_reason") == "length":
            reason = "length"
        yield Finished(reason, usage, tuple(calls))


def _failure(status: int, text: str) -> ProviderError:
    lowered = text.lower()
    if "context size" in lowered or "context length" in lowered:
        code, retryable = ErrorCode.TOO_LONG, False
    elif "memory" in lowered:
        code, retryable = ErrorCode.MODEL_TOO_LARGE, False
    elif status == 404:
        code, retryable = ErrorCode.MODEL_MISSING, False
    elif status == 503:
        code, retryable = ErrorCode.OVERLOADED, True
    elif status < 500:
        code, retryable = ErrorCode.REFUSED_REQUEST, False
    else:
        code, retryable = ErrorCode.PROVIDER_FAILED, True
    return ProviderError(code, f"HTTP {status}" + (f": {text}" if text else ""), retryable=retryable)


def _failed_fetch(text: str) -> ProviderError:
    lowered = text.lower()
    if "no space" in lowered:
        return ProviderError(ErrorCode.DISK_FULL, text)
    if any(sign in lowered for sign in ("dial tcp", "no such host", "timeout", "connection", "unreachable")):
        return ProviderError(ErrorCode.UNREACHABLE, text, retryable=True)
    return _failure(500, text)


async def _raise_for_status(response: httpx.Response) -> None:
    if not response.is_success:
        raise _failure(response.status_code, await error_text(response))


def _model(entry: dict[str, Any], options: Options, memory: int) -> Model:
    name = str(entry["model"])
    able = entry.get("capabilities") or ()
    details = entry.get("details") or {}
    # Ollama can also pass requests on to its own cloud. Those models are not on this computer.
    local = is_loopback(options.url) and not entry.get("remote_host") and not entry.get("remote_model")
    size = int(entry.get("size") or 0) if local else None
    context = min(int(details.get("context_length") or options.context), options.context)
    return Model(
        provider="ollama",
        name=name,
        label=name.removesuffix(":latest"),
        context=context,
        max_output=context // 2,
        thinking=("off", "on") if "thinking" in able else ("off",),
        default_thinking="off",
        vision="vision" in able,
        tools="tools" in able,
        local=local,
        size=size,
        exceeds_memory=size is not None and size > memory,
    )


def _body(request: Request) -> dict[str, Any]:
    options: dict[str, Any] = {"num_ctx": request.model.context}
    if request.max_output is not None:
        options["num_predict"] = request.max_output
    body: dict[str, Any] = {
        "model": request.model.name,
        "messages": [_message(message) for message in request.messages],
        "stream": True,
        "keep_alive": "10m",
        "options": options,
        # Without these, Ollama silently drops the start of a conversation that is too long.
        "truncate": False,
        "shift": False,
    }
    if request.model.thinking != ("off",):
        body["think"] = request.thinking != "off"
    if request.tools and request.may_call:
        body["tools"] = [
            {
                "type": "function",
                "function": {"name": t.name, "description": t.description, "parameters": t.parameters},
            }
            for t in request.tools
        ]
    if request.json_schema is not None:
        body["format"] = request.json_schema
    return body


def _message(message: Message) -> dict[str, Any]:
    found: dict[str, Any] = {"role": message.role, "content": message.text}
    if message.images:
        found["images"] = [base64.b64encode(image.data).decode("ascii") for image in message.images]
    if message.tool_calls:
        found["tool_calls"] = [
            {"id": call.id, "function": {"name": call.name, "arguments": parse_json(call.arguments)}}
            for call in message.tool_calls
        ]
        if message.reasoning:
            found["thinking"] = message.reasoning
    if message.role == "tool":
        found |= {"tool_name": message.tool_name, "tool_call_id": message.tool_call_id}
    return found
