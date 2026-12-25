import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel, Field

from argus.chat.prompt import system_prompt
from argus.config import read_environment
from argus.errors import ErrorCode, ProviderError
from argus.providers import transport
from argus.providers.base import (
    Calling,
    EmbeddingModel,
    Event,
    Finished,
    Image,
    Loading,
    Message,
    Model,
    Provider,
    ReasoningDelta,
    Request,
    Retrying,
    TextDelta,
    Tool,
    ToolCall,
    Usage,
)
from argus.providers.deepseek import Access, DeepSeek
from argus.providers.names import renamed
from argus.providers.ollama import Ollama, Options
from argus.providers.registry import Registry, usual_model
from argus.providers.structured import ask

from .support import FakeProvider, answer, ndjson, replying, sse

KEY = "sk-test-0123456789"
FLASH = Model("deepseek", "deepseek-flash", "Flash", 1_000_000, 100_000, ("off", "low", "high", "max"), "high")
LOCAL = Model("ollama", "small:1b", "small:1b", 8192, 4096, ("off", "on"), local=True)
WEATHER = Tool("get_weather", "Weather", {"type": "object", "properties": {"city": {"type": "string"}}})


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transport, "FIRST_DELAY", 0.001)


def deepseek(
    *replies: object, key: str | None = KEY, url: str = "https://api.example"
) -> tuple[DeepSeek, list[httpx.Request]]:
    mock, seen = replying(*replies)  # type: ignore[arg-type]
    return DeepSeek(lambda: Access(key, url), mock), seen


async def collect(provider: Provider, request: Request) -> list[Event]:
    return [event async for event in provider.stream(request)]


def request(model: Model = FLASH, **options: object) -> Request:
    return Request(model=model, messages=[Message("user", "Salom")], **options)  # type: ignore[arg-type]


def delta(finish: str | None = None, **fields: object) -> dict[str, object]:
    return {"choices": [{"index": 0, "delta": fields, "finish_reason": finish}], "usage": None}


async def test_deepseek_streams_reasoning_text_and_usage() -> None:
    usage = {
        "prompt_tokens": 20,
        "completion_tokens": 9,
        "prompt_cache_hit_tokens": 12,
        "completion_tokens_details": {"reasoning_tokens": 4},
    }
    provider, seen = deepseek(
        sse(
            ": keep-alive",
            delta(role="assistant", content=""),
            delta(reasoning_content="Oʻylayapman…"),
            delta(content="Sa\u2028lom"),  # A line separator inside JSON must not break the line.
            {**delta("stop", content="!"), "usage": usage},
        )
    )
    events = await collect(provider, request(thinking="high"))
    assert events == [
        ReasoningDelta("Oʻylayapman…"),
        TextDelta("Sa\u2028lom"),
        TextDelta("!"),
        Finished("stop", Usage(20, 9, 4, 12)),
    ]
    body = json.loads(seen[0].content)
    assert seen[0].url == "https://api.example/chat/completions"
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert body["thinking"] == {"type": "enabled"} and body["reasoning_effort"] == "high"
    assert body["stream"] is True and body["stream_options"] == {"include_usage": True}


async def test_deepseek_without_thinking_sends_no_effort() -> None:
    provider, seen = deepseek(sse(delta("stop", content="ok")))
    await collect(provider, request())
    body = json.loads(seen[0].content)
    assert body["thinking"] == {"type": "disabled"} and "reasoning_effort" not in body


async def test_deepseek_puts_tool_calls_together() -> None:
    def part(index: int, arguments: str, **first: object) -> dict[str, object]:
        function = {"arguments": arguments, **({"name": first.pop("name")} if "name" in first else {})}
        return delta(tool_calls=[{"index": index, "function": function, **first}])

    provider, seen = deepseek(
        sse(
            part(0, "", id="a", type="function", name="get_weather"),
            part(0, '{"city": '),
            part(1, "", id="b", type="function", name="now"),
            part(0, '"Toshkent"}'),
            delta("tool_calls"),
        )
    )
    events = await collect(provider, request(tools=[WEATHER]))
    calls = (ToolCall("a", "get_weather", '{"city": "Toshkent"}'), ToolCall("b", "now", "{}"))
    assert events[-1] == Finished("tool_calls", Usage(), calls)
    # While the arguments arrive, it is known that something does.
    assert events[:-1] and set(events[:-1]) == {Calling()}
    assert json.loads(seen[0].content)["tools"][0]["function"]["name"] == "get_weather"


async def test_deepseek_sends_images_and_earlier_tool_turns() -> None:
    provider, seen = deepseek(sse(delta("stop", content="ok")))
    messages = [
        Message("user", "What is this?", images=(Image("image/png", b"abc"),)),
        Message("assistant", "", reasoning="why", tool_calls=(ToolCall("a", "now", "{}"),)),
        Message("tool", "12:00", tool_call_id="a", tool_name="now"),
    ]
    await collect(provider, Request(FLASH, messages))
    first, second, third = json.loads(seen[0].content)["messages"]
    assert first["content"][0]["image_url"]["url"] == "data:image/png;base64,YWJj"
    assert first["content"][1] == {"type": "text", "text": "What is this?"}
    assert second["reasoning_content"] == "why" and second["tool_calls"][0]["function"]["name"] == "now"
    assert third == {"role": "tool", "tool_call_id": "a", "content": "12:00"}


async def test_deepseek_always_sends_thoughts_with_a_call_even_if_there_were_none() -> None:
    # Tried with the real API on 2026-12-24: without the field it answers 400, an empty one is accepted.
    provider, seen = deepseek(sse(delta("stop", content="ok")))
    call = ToolCall("a", "now", "{}")
    messages = [Message("assistant", "", tool_calls=(call,)), Message("assistant", "Soat 12.")]
    await collect(provider, Request(FLASH, messages))
    first, second = json.loads(seen[0].content)["messages"]
    assert first["reasoning_content"] == "" and "reasoning_content" not in second


@pytest.mark.parametrize(
    ("pieces", "shown"),
    [
        (["Natija: 2.\n", "<", "｜｜DS", 'ML｜｜ calls>\n<｜｜DSML｜｜ invoke name="add">', "1"], "Natija: 2.\n"),
        (["<｜tool▁calls▁begin｜>x"], ""),
        (["a < b va ", "a <", "｜ b"], "a < b va a <｜ b"),
        (["oxiri <"], "oxiri <"),
    ],
)
async def test_deepseek_does_not_show_its_own_marks(pieces: list[str], shown: str) -> None:
    provider, _ = deepseek(sse(*(delta(content=piece) for piece in pieces), delta("stop")))
    events = await collect(provider, request())
    assert "".join(event.text for event in events if isinstance(event, TextDelta)) == shown
    assert isinstance(events[-1], Finished)


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (400, ErrorCode.REFUSED_REQUEST),
        (401, ErrorCode.BAD_KEY),
        (402, ErrorCode.NO_BALANCE),
        (418, ErrorCode.PROVIDER_FAILED),
    ],
)
async def test_deepseek_failures_that_a_retry_cannot_fix(status: int, code: ErrorCode) -> None:
    provider, seen = deepseek(httpx.Response(status, json={"error": {"message": f"bad {KEY}"}}))
    with pytest.raises(ProviderError) as caught:
        await collect(provider, request())
    assert caught.value.code is code and len(seen) == 1
    assert KEY not in str(caught.value)


@pytest.mark.parametrize("failure", [429, 500, 503, httpx.ConnectError("no"), httpx.ReadTimeout("slow")])
async def test_deepseek_tries_again_before_the_first_word(failure: int | Exception) -> None:
    reply = httpx.Response(failure) if isinstance(failure, int) else failure
    provider, seen = deepseek(reply, sse(delta("stop", content="ok")))
    events = await collect(provider, request())
    assert isinstance(events[0], Retrying) and events[0].attempt == 2
    assert events[1] == TextDelta("ok") and len(seen) == 2


async def test_deepseek_gives_up_after_three_attempts() -> None:
    provider, seen = deepseek(*(httpx.Response(503) for _ in range(3)))
    with pytest.raises(ProviderError) as caught:
        await collect(provider, request())
    assert caught.value.code is ErrorCode.OVERLOADED and len(seen) == 3


async def test_a_long_pause_is_not_waited_for() -> None:
    provider, seen = deepseek(httpx.Response(429, headers={"retry-after": "600"}))
    with pytest.raises(ProviderError) as caught:
        await collect(provider, request())
    assert caught.value.code is ErrorCode.RATE_LIMITED and len(seen) == 1


async def test_an_answer_that_has_begun_is_never_started_again() -> None:
    provider, seen = deepseek(sse(delta(content="Half"), done=False))
    received = []
    with pytest.raises(ProviderError) as caught:
        async for event in provider.stream(request()):
            received.append(event)
    assert received == [TextDelta("Half")]
    assert caught.value.code is ErrorCode.CUT_OFF and len(seen) == 1


async def test_the_key_is_not_sent_without_encryption_or_when_missing() -> None:
    provider, seen = deepseek(url="http://api.example")
    with pytest.raises(ProviderError) as caught:
        await provider.models()
    assert caught.value.code is ErrorCode.REFUSED_REQUEST
    provider, seen = deepseek(key=None)
    with pytest.raises(ProviderError) as caught:
        await provider.models()
    assert caught.value.code is ErrorCode.NO_KEY and seen == []
    assert KEY not in repr(Access(KEY))


async def test_deepseek_describes_its_models() -> None:
    listed = {
        "data": [
            {"id": "deepseek-v4-pro", "object": "model", "owned_by": "deepseek"},
            {
                "id": "deepseek-flash",
                "name": "DeepSeek-V4.1-Flash",
                "context_window": 1048576,
                "max_output_tokens": 393216,
                "input_modalities": ["text", "image"],
                "effort": {"supported_levels": ["low", "high", "max"], "default_level": "high"},
            },
        ]
    }
    provider, _ = deepseek(httpx.Response(200, json=listed))
    flash, pro = await provider.models()
    assert (flash.id, flash.vision, flash.default_thinking) == ("deepseek/deepseek-flash", True, "high")
    assert flash.thinking == ("off", "low", "high", "max")
    assert (pro.name, pro.vision, pro.context) == ("deepseek-v4-pro", False, 1048576)


async def test_deepseek_reports_the_balance() -> None:
    listed = {"is_available": True, "balance_infos": [{"currency": "USD", "total_balance": "4.20"}]}
    provider, _ = deepseek(httpx.Response(200, json=listed))
    assert [(b.currency, b.total) for b in await provider.balance()] == [("USD", "4.20")]


def ollama(*replies: object) -> tuple[Ollama, list[httpx.Request]]:
    mock, seen = replying(*replies)  # type: ignore[arg-type]
    return Ollama(lambda: Options("http://127.0.0.1:11434", 8192), mock), seen


LOADED = {"models": [{"model": "small:1b", "context_length": 8192}]}


async def test_ollama_streams_and_says_when_it_loads() -> None:
    provider, seen = ollama(
        httpx.Response(200, json={"models": []}),
        ndjson(
            {"message": {"role": "assistant", "content": "", "thinking": "hm"}, "done": False},
            {"message": {"role": "assistant", "content": "Salom"}, "done": False},
            {
                "message": {"content": ""},
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 7,
                "eval_count": 2,
            },
        ),
    )
    events = await collect(provider, request(LOCAL, thinking="on"))
    assert events == [Loading(), ReasoningDelta("hm"), TextDelta("Salom"), Finished("stop", Usage(7, 2))]
    body = json.loads(seen[1].content)
    assert body["think"] is True and body["options"]["num_ctx"] == 8192
    assert body["truncate"] is False and body["shift"] is False


async def test_ollama_failures() -> None:
    too_long = {"error": "request (12009 tokens) exceeds the available context size (8192 tokens), try increasing it"}
    cases = [
        (httpx.Response(400, json=too_long), ErrorCode.TOO_LONG),
        (httpx.Response(404, json={"error": "model 'x' not found"}), ErrorCode.MODEL_MISSING),
        (httpx.Response(500, json={"error": "model requires more system memory"}), ErrorCode.MODEL_TOO_LARGE),
        (ndjson({"message": {"content": "a"}}, {"error": "out of memory"}), ErrorCode.MODEL_TOO_LARGE),
        (ndjson({"message": {"content": "a"}, "done": False}), ErrorCode.CUT_OFF),
    ]
    for reply, code in cases:
        provider, _ = ollama(httpx.Response(200, json=LOADED), reply)
        with pytest.raises(ProviderError) as caught:
            await collect(provider, request(LOCAL))
        assert caught.value.code is code


async def test_ollama_describes_its_models() -> None:
    def entry(name: str, size: int, **more: object) -> dict[str, object]:
        details = {"context_length": 262144}
        return {"model": name, "size": size, "details": details, "capabilities": ["completion", "tools"], **more}

    listed = [
        entry("huge:1t", 10**15),
        entry("small:1b", 10**9, capabilities=["completion", "thinking", "vision"]),
        entry("cloud:1t", 100, remote_host="https://ollama.com"),
        entry("embed", 100, capabilities=["embedding"]),
    ]
    provider, _ = ollama(httpx.Response(200, json={"models": listed}))
    small, cloud, huge = await provider.models()
    assert (small.name, small.context, small.vision, small.local) == ("small:1b", 8192, True, True)
    assert cloud.local is False and cloud.size is None  # Leaves this computer, and must say so.
    assert huge.exceeds_memory


async def test_closing_early_hangs_up() -> None:
    """Stopping an answer must also stop the provider's work, so this checks a real connection."""
    hung_up = asyncio.Event()

    async def endless(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nconnection: close\r\n\r\n")
        writer.write(b'data: {"choices": [{"delta": {"content": "a"}}]}\n\n')
        await writer.drain()
        while await reader.read(65536):
            pass
        hung_up.set()
        writer.close()

    server = await asyncio.start_server(endless, "127.0.0.1", 0)
    async with server:
        provider = DeepSeek(lambda: Access(KEY, f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"))
        events = provider.stream(request())
        assert await anext(events) == TextDelta("a")
        assert not hung_up.is_set()
        await events.aclose()
        await asyncio.wait_for(hung_up.wait(), 2)
        await provider.close()


async def test_registry_finds_and_falls_back() -> None:
    fake = FakeProvider()
    without_key, _ = deepseek(key=None)
    registry = Registry([without_key, fake])
    _, usual = await registry.find(None)
    assert usual.id == "fake/small"
    with pytest.raises(ProviderError) as caught:
        await registry.find("deepseek/deepseek-flash")
    assert caught.value.code is ErrorCode.NO_KEY
    with pytest.raises(ProviderError) as caught:
        await registry.find("fake/unknown")
    assert caught.value.code is ErrorCode.MODEL_MISSING
    fake.known = []
    await registry.states(refresh=True)
    with pytest.raises(ProviderError) as caught:
        await registry.find(None)
    assert caught.value.code is ErrorCode.NO_KEY


async def test_what_is_known_ends_with_the_key_it_was_learned_with() -> None:
    keys: list[str | None] = [KEY]
    listed = httpx.Response(200, json={"data": [{"id": "deepseek-flash"}]})
    mock, seen = replying(listed, httpx.Response(401), listed)
    registry = Registry([DeepSeek(lambda: Access(keys[-1]), mock), FakeProvider()])

    async def usual() -> str | None:
        model = usual_model(await registry.states())
        return model.id if model else None

    assert [await usual(), await usual()] == ["deepseek/deepseek-flash"] * 2
    assert len(seen) == 1  # The same key, so nothing is asked twice.
    keys.append(None)
    assert await usual() == "fake/small"
    with pytest.raises(ProviderError) as caught:
        await registry.find("deepseek/deepseek-flash")
    assert caught.value.code is ErrorCode.NO_KEY
    keys.append("sk-revoked")
    assert await usual() == "fake/small"
    keys.append(KEY)
    assert await usual() == "deepseek/deepseek-flash"


async def test_a_provider_that_surprises_does_not_take_the_others_with_it(caplog: pytest.LogCaptureFixture) -> None:
    strange, _ = deepseek(httpx.Response(200, json={"data": [{"id": "x", "effort": "high"}]}))
    states = await Registry([strange, FakeProvider()]).states()
    assert [(state.id, state.error, len(state.models)) for state in states] == [
        ("deepseek", ErrorCode.PROVIDER_FAILED, 0),
        ("fake", None, 3),
    ]
    assert "Traceback" in caplog.text  # A surprise is a fault of ours, so the log has to show where.


def test_thinking_levels_are_matched_to_the_model() -> None:
    assert FLASH.pick_thinking("max") == "max"
    assert FLASH.pick_thinking("on") == "high"
    assert FLASH.pick_thinking(None) == "high"
    assert FLASH.pick_thinking("off") == "off"
    assert LOCAL.pick_thinking("max") == "on"
    assert LOCAL.pick_thinking(None) == "off"
    plain = Model("x", "x", "x", 1, 1)
    assert plain.pick_thinking("high") == "off"


class Shape(BaseModel):
    title: str = Field(min_length=1)


async def test_structured_answers_are_checked_and_corrected_once() -> None:
    model = Model("fake", "small", "Small", 8000, 4000)
    skip = -1.0  # Marks a script for a request that asks for JSON.
    fake = FakeProvider([skip, *answer('```json\n{"title": ""}\n```')], [skip, *answer('{"title": "Non"}')])
    found, used = await ask(fake, model, [Message("user", "x")], Shape)
    assert found.title == "Non" and len(used) == 2
    assert "title" in fake.requests[1].messages[-1].text
    fake = FakeProvider([skip, *answer("no")], [skip, *answer("still no")])
    with pytest.raises(ProviderError) as caught:
        await ask(fake, model, [Message("user", "x")], Shape)
    assert caught.value.code is ErrorCode.BAD_OUTPUT


def test_the_key_file_is_read_again_every_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    env = tmp_path / ".env"
    assert read_environment(env) == {}
    env.write_text("DEEPSEEK_API_KEY=  sk-one \nOTHER=x\nARGUS_PORT=\n")
    assert read_environment(env) == {"DEEPSEEK_API_KEY": "sk-one"}
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-two")
    assert read_environment(env)["DEEPSEEK_API_KEY"] == "sk-two"


# Vectors


async def test_ollama_knows_which_models_make_vectors() -> None:
    there = {
        "models": [
            {"model": "qwen3:4b", "capabilities": ["completion"], "size": 1},
            {"model": "bge-m3:latest", "capabilities": ["embedding"], "size": 1200, "digest": "0123456789abcdef"},
            {"model": "far:cloud", "capabilities": ["embedding"], "remote_host": "https://ollama.com"},
        ]
    }
    provider, seen = ollama(httpx.Response(200, json=there))
    assert await provider.embedding_models() == [EmbeddingModel("bge-m3:latest", 1200, "0123456789ab")]
    # Another computer is not asked: it would read what is private.
    far = Ollama(lambda: Options("http://192.168.1.5:11434"), replying()[0])
    assert (await far.embedding_models(), len(seen)) == ([], 1)


async def test_ollama_makes_vectors() -> None:
    provider, seen = ollama(
        httpx.Response(200, json={"embeddings": [[0.1, 0.2], [0.3, 0.4]]}),
        httpx.Response(200, json={"embeddings": [[0.1, 0.2]]}),
        httpx.Response(404, json={"error": "model not found"}),
    )
    assert await provider.embed("bge-m3", ["a", "b"]) == [[0.1, 0.2], [0.3, 0.4]]
    body = json.loads(seen[0].content)
    assert (seen[0].url.path, body["input"], body["options"]) == ("/api/embed", ["a", "b"], {"num_gpu": 0})
    for code in (ErrorCode.BAD_OUTPUT, ErrorCode.MODEL_MISSING):
        with pytest.raises(ProviderError) as failure:
            await provider.embed("bge-m3", ["a", "b"])
        assert failure.value.code is code


async def test_ollama_fetches_a_model() -> None:
    provider, seen = ollama(
        ndjson(
            {"status": "pulling manifest"},
            {"status": "pulling 0a", "digest": "sha256:0a", "total": 100},
            {"status": "pulling 0a", "digest": "sha256:0a", "total": 100, "completed": 60},
            {"status": "pulling 0b", "digest": "sha256:0b", "total": 5, "completed": 5},
            {"status": "pulling 0a", "digest": "sha256:0a", "total": 100, "completed": 100},
            {"status": "success"},
        ),
        ndjson({"status": "pulling manifest"}, {"error": "pull model manifest: dial tcp: lookup registry.ollama.ai"}),
        ndjson({"error": "write /models/x: no space left on device"}),
        ndjson({"status": "pulling manifest"}),
    )
    assert [step async for step in provider.fetch("bge-m3")] == [0, 60, 65, 105]
    assert (seen[0].url.path, json.loads(seen[0].content)) == ("/api/pull", {"model": "bge-m3"})
    for code in (ErrorCode.UNREACHABLE, ErrorCode.DISK_FULL, ErrorCode.CUT_OFF):
        with pytest.raises(ProviderError) as failure:
            _ = [step async for step in provider.fetch("bge-m3")]
        assert failure.value.code is code


def test_models_have_names_of_argus_and_say_what_they_are() -> None:
    def model(provider: str, name: str, label: str, local: bool = False) -> Model:
        return Model(provider, name, label, 8192, 4096, local=local)

    shown = renamed(
        [
            model("deepseek", "deepseek-flash", "DeepSeek-V4.1-Flash"),
            model("deepseek", "deepseek-v4-pro", "DeepSeek-V4-Pro"),
            model("ollama", "qwen3:4b-instruct", "qwen3:4b-instruct", True),
            model("ollama", "qwen3-coder:30b", "qwen3-coder:30b", True),
            model("ollama", "qwen3:4b", "qwen3:4b", True),
            model("ollama", "gemma3:4b", "gemma3:4b", True),
        ]
    )
    assert [one.label for one in shown] == [
        "Argus Flash",
        "Argus Pro",
        "Argus Local 4B Instruct",
        "Argus Local Coder 30B",
        "Argus Local 4B (qwen3:4b)",
        "Argus Local 4B (gemma3:4b)",
    ]
    assert shown[0].origin == "DeepSeek-V4.1-Flash"


def test_the_model_is_told_what_it_is() -> None:
    told = system_prompt(datetime(2026, 12, 25, tzinfo=UTC), origin="DeepSeek-V4.1-Flash")
    assert "The language model that writes your answers is DeepSeek-V4.1-Flash" in told
