import asyncio
import json
import sqlite3
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import aclosing, closing
from dataclasses import replace
from typing import Any

import httpx
import pytest

from argus.chat import runs
from argus.chat.circle import Circle
from argus.chat.plain import plain
from argus.chat.run import Run
from argus.config import Settings
from argus.errors import ErrorCode, ProviderError
from argus.providers.base import Finished, ReasoningDelta, Retrying, TextDelta, Usage
from argus.schemas import AnyRunEvent, Message
from argus.search import fragments

from .support import MODEL, SEEING, TITLE, FakeProvider, answer, texts, until

type Api = httpx.AsyncClient

BLANK: dict[str, Any] = {
    "conversation_id": None,
    "parent_id": None,
    "text": "",
    "attachments": [],
    "model": None,
    "thinking": None,
    "uses_memory": True,
}


async def send(api: Api, text: str = "Salom", after: dict[str, Any] | None = None, **more: Any) -> dict[str, Any]:
    """Sends a message to the end of a conversation and returns the conversation while the answer runs."""
    place = {"conversation_id": after["id"], "parent_id": after["messages"][-1]["id"]} if after else {}
    reply = await api.post("/api/messages", json={**BLANK, "text": text, **place, **more})
    assert reply.status_code == 201, reply.text
    return dict(reply.json())


async def follow(api: Api, conversation: dict[str, Any]) -> list[dict[str, Any]]:
    """All events of the running answer, until it and its title are finished."""
    reply = await api.get(f"/api/runs/{conversation['messages'][-1]['id']}/events")
    assert reply.status_code == 200, reply.text
    return [json.loads(line) for line in reply.text.splitlines() if line]


@pytest.fixture
def connected(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Grows by one whenever a page that follows an answer has been told how far it is."""
    told: list[str] = []
    follow_run = Run.follow

    async def follow(run: Run, start: Message) -> AsyncGenerator[AnyRunEvent | None]:
        async with aclosing(follow_run(run, start)) as events:
            async for event in events:
                yield event
                if event is not None and event.type == "snapshot":
                    told.append(run.id)

    monkeypatch.setattr(Run, "follow", follow)
    return told


async def finished(api: Api, conversation: dict[str, Any]) -> dict[str, Any]:
    await follow(api, conversation)
    return dict((await api.get(f"/api/conversations/{conversation['id']}")).json())


async def test_a_message_gets_an_answer_and_the_conversation_a_title(api: Api, provider: FakeProvider) -> None:
    usage = Usage(input=30, output=8, reasoning=3, cached=20)
    provider.scripts = [[ReasoningDelta("hm "), ReasoningDelta("ok"), *answer("Salom, do'stim!", usage)]]
    begun = await send(api, "  Salom, qalaysan?  ", thinking="high")
    assert [m["status"] for m in begun["messages"]] == ["complete", "running"]
    assert begun["title"] == "Salom, qalaysan?" and begun["running"]
    events = await follow(api, begun)
    assert events[0]["type"] == "snapshot"
    assert events[-2]["type"] == "done" and events[-1] == {"type": "title", "title": "A short title"}
    done = await finished(api, begun)
    question, reply = done["messages"]
    assert question["content"] == "Salom, qalaysan?"
    assert reply["content"] == "Salom, do'stim!" and reply["reasoning"] == "hm ok"
    assert (reply["status"], reply["finish"], reply["error"]) == ("complete", "stop", None)
    assert (reply["provider"], reply["model"], reply["thinking"]) == ("fake", "small", "on")
    # Thoughts are not sent again, so they take nothing of the context.
    assert reply["tokens"] == {"input": 30, "output": 8, "reasoning": 3, "cached": 20, "context": 35}
    assert reply["reasoning_ms"] is not None
    assert (done["title"], done["title_by"], done["running"]) == ("A short title", "model", False)
    used = (await api.get("/api/usage")).json()["models"]
    assert [(m["model"], m["requests"], m["input"]) for m in used] == [("small", 2, 40)]


@pytest.mark.parametrize(("model", "told"), [("fake/small", True), ("fake/seeing", False)])
async def test_only_a_small_local_model_is_told_the_language_of_the_title(
    api: Api, provider: FakeProvider, model: str, told: bool
) -> None:
    provider.known = [replace(MODEL, local=True), SEEING]
    await finished(api, await send(api, "Ertaga nima qilsam boʻladi?", model=model))
    asked = provider.requests[-1]
    assert asked.json_schema is not None
    assert asked.messages[-1].text.endswith("[Write the title in Uzbek.]") is told


async def test_the_model_sees_the_whole_conversation(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [answer("Yaxshi"), answer("Ha")]
    first = await finished(api, await send(api, "Bir"))
    await finished(api, await send(api, "Ikki", first))
    asked = provider.requests[-1].messages
    assert texts(asked) == [("user", "Bir"), ("assistant", "Yaxshi"), ("user", "Ikki")]
    assert asked[0].role == "system" and "Argus" in asked[0].text


async def test_text_arrives_piece_by_piece_and_late_followers_miss_nothing(
    api: Api, provider: FakeProvider, connected: list[str]
) -> None:
    gate = asyncio.Event()
    provider.scripts = [[TextDelta("one "), gate, TextDelta("two"), Finished("stop")]]
    begun = await send(api)
    early = asyncio.create_task(follow(api, begun))
    await until(lambda: connected and gate in provider.held)
    late = asyncio.create_task(follow(api, begun))
    await until(lambda: len(connected) == 2)
    gate.set()
    for events in (await early, await late):
        so_far = events[0]["message"]["content"]
        assert so_far + "".join(e["text"] for e in events if e["type"] == "text") == "one two"
        assert next(e for e in events if e["type"] == "done")["message"]["content"] == "one two"
    assert (await late)[0]["message"]["content"] == "one "


async def test_a_late_follower_learns_how_long_the_model_has_been_thinking(
    api: Api, provider: FakeProvider, connected: list[str]
) -> None:
    gate = asyncio.Event()
    provider.scripts = [[ReasoningDelta("hm"), gate, *answer("ok")]]
    begun = await send(api)
    await until(lambda: gate in provider.held)
    await asyncio.sleep(0.06)
    late = asyncio.create_task(follow(api, begun))
    await until(lambda: connected)
    gate.set()
    snapshot, *later = await late
    assert snapshot["phase"] == "thinking" and 50 <= snapshot["message"]["reasoning_ms"] < 5000
    writing = next(event for event in later if event["type"] == "phase")
    assert writing["phase"] == "writing"
    assert snapshot["since"] + snapshot["message"]["reasoning_ms"] <= writing["since"] + 5


async def test_stop_keeps_the_text_so_far(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [[TextDelta("Half an"), asyncio.Event()]]
    begun = await send(api)
    await until(lambda: provider.held)
    run = begun["messages"][-1]["id"]
    assert [r["id"] for r in (await api.get("/api/runs")).json()] == [run]
    assert (await api.post(f"/api/runs/{run}/stop")).json() is True
    stopped = (await api.get(f"/api/conversations/{begun['id']}")).json()
    assert (stopped["messages"][-1]["status"], stopped["messages"][-1]["content"]) == ("stopped", "Half an")
    assert provider.closed_early == 1
    assert (await api.post(f"/api/runs/{run}/stop")).json() is False
    assert (await api.get("/api/runs")).json() == []
    used = (await api.get("/api/usage")).json()["models"][0]
    assert (used["requests"], used["failed"], used["uncounted"]) == (1, 0, 1)


async def test_stop_works_before_the_first_word_and_for_all_at_once(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [[asyncio.Event()], [asyncio.Event()]]
    first, second = await send(api, "a"), await send(api, "b")
    assert (await api.post("/api/stop")).json() == 2
    for begun in (first, second):
        assert (await finished(api, begun))["messages"][-1]["status"] == "stopped"


async def test_the_models_are_looked_up_again_after_a_failure_that_puts_them_in_doubt(
    api: Api, provider: FakeProvider
) -> None:
    async def usual() -> object:
        return (await api.get("/api/models")).json()["usual"]

    assert await usual() == "fake/small"
    provider.known = []  # What the provider would say now, if it was asked.
    provider.scripts = [[ProviderError(ErrorCode.NO_BALANCE)], [ProviderError(ErrorCode.BAD_KEY)]]
    failed = await finished(api, await send(api))
    assert await usual() == "fake/small"  # An empty account says nothing about the models.
    await finished(api, await send(api, after=failed))
    assert await usual() is None


@pytest.mark.parametrize(
    ("script", "code", "kept"),
    [
        ([ProviderError(ErrorCode.NO_BALANCE)], "no_balance", ""),
        ([TextDelta("part"), ProviderError(ErrorCode.CUT_OFF)], "cut_off", "part"),
        ([ReasoningDelta("hm"), Finished("stop")], "empty_answer", ""),
        ([Finished("filtered")], "filtered", ""),
        ([TextDelta("x")], "cut_off", "x"),
    ],
)
async def test_failures_are_saved_with_a_reason(
    api: Api, provider: FakeProvider, script: list[Any], code: str, kept: str
) -> None:
    provider.scripts = [script]
    done = await finished(api, await send(api))
    reply = done["messages"][-1]
    assert (reply["status"], reply["error"], reply["content"]) == ("failed", code, kept)
    [failure] = (await api.get("/api/usage")).json()["failures"]
    assert (failure["code"], failure["model"], failure["conversation_id"]) == (code, "small", done["id"])


async def test_an_unexpected_error_is_not_shown_in_detail(
    api: Api, provider: FakeProvider, caplog: pytest.LogCaptureFixture
) -> None:
    async def broken(request: object) -> Any:
        raise KeyError("private")
        yield

    provider.stream = broken  # type: ignore[method-assign]
    done = await finished(api, await send(api))
    assert done["messages"][-1]["error"] == "internal"
    assert "private" not in json.dumps(done)
    assert "KeyError" in caplog.text


async def test_retries_are_announced(api: Api, provider: FakeProvider, connected: list[str]) -> None:
    gate = asyncio.Event()
    provider.scripts = [[gate, Retrying(2, 3, 1.5, ErrorCode.OVERLOADED), 0.05, *answer("ok")]]
    begun = await send(api)
    following = asyncio.create_task(follow(api, begun))
    await until(lambda: connected and provider.held)
    gate.set()
    events = await following
    notice = next(e for e in events if e["type"] == "retry")
    assert notice == {"type": "retry", "attempt": 2, "attempts": 3, "delay_ms": 1500, "code": "overloaded"}
    assert [e["phase"] for e in events if e["type"] == "phase"] == ["retrying", "writing"]


async def test_a_page_that_connects_later_learns_of_the_retry_too(
    api: Api, provider: FakeProvider, connected: list[str]
) -> None:
    """A provider often refuses at once, before the page has connected."""
    pause, thinking = asyncio.Event(), asyncio.Event()
    script = [Retrying(2, 3, 1.5, ErrorCode.RATE_LIMITED), pause, ReasoningDelta("hm"), thinking, *answer("ok")]
    provider.scripts = [script]
    begun = await send(api)
    await until(lambda: pause in provider.held)
    following = asyncio.create_task(follow(api, begun))
    await until(lambda: connected)
    pause.set()
    await until(lambda: thinking in provider.held)
    latecomer = asyncio.create_task(follow(api, begun))
    await until(lambda: len(connected) == 2)
    thinking.set()
    first, second, *_ = await following
    assert (first["type"], first["phase"]) == ("snapshot", "retrying")
    assert (second["type"], second["code"]) == ("retry", "rate_limited")
    # Once the next attempt has begun, the retry is history.
    assert "retry" not in [event["type"] for event in await latecomer]


async def test_a_context_that_does_not_fit_is_made_smaller(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [answer("old answer " * 640), [ProviderError(ErrorCode.TOO_LONG)], answer("ok")]
    first = await finished(api, await send(api, "old question " * 480))
    done = await finished(api, await send(api, "new", first))
    assert done["messages"][-1]["content"] == "ok" and done["messages"][-1]["omitted"] == 2
    assert texts(provider.requests[-1].messages) == [("user", "new")]


async def test_editing_and_answering_again_keep_every_version(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [answer("A1"), answer("A2"), answer("B1")]
    first = await finished(api, await send(api, "question A"))
    a1 = first["messages"][1]["id"]
    again = (await api.post(f"/api/messages/{a1}/again", json={"model": None, "thinking": None})).json()
    second = await finished(api, again)
    assert second["messages"][1]["content"] == "A2" and len(second["messages"][1]["versions"]) == 2
    edited = {**first, "messages": [{"id": None}]}  # The same place in the conversation: the start.
    third = await finished(api, await send(api, "question B", edited))
    assert [m["content"] for m in third["messages"]] == ["question B", "B1"]
    assert len(third["messages"][0]["versions"]) == 2

    async def show(message_id: str) -> list[str]:
        reply = await api.post(f"/api/conversations/{first['id']}/version", json={"message_id": message_id})
        return [m["content"] for m in reply.json()["messages"]]

    assert await show(third["messages"][0]["versions"][0]) == ["question A", "A2"]
    assert await show(a1) == ["question A", "A1"]
    assert (await api.get(f"/api/conversations/{first['id']}")).json()["messages"][1]["id"] == a1


async def test_an_answer_that_failed_at_once_is_replaced(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [[ProviderError(ErrorCode.UNREACHABLE)], answer("ok")]
    failed = (await finished(api, await send(api)))["messages"][-1]["id"]
    again = await api.post(f"/api/messages/{failed}/again", json={"model": None, "thinking": None})
    reply = (await finished(api, again.json()))["messages"][-1]
    assert reply["content"] == "ok" and len(reply["versions"]) == 1


async def test_one_answer_at_a_time_in_a_conversation(api: Api, provider: FakeProvider) -> None:
    gate = asyncio.Event()
    provider.scripts = [[gate, *answer("ok")]]
    begun = await send(api)
    refused = await api.post(
        "/api/messages",
        json={**BLANK, "conversation_id": begun["id"], "parent_id": begun["messages"][-1]["id"], "text": "more"},
    )
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "busy")
    gate.set()
    assert len((await finished(api, begun))["messages"]) == 2


async def test_bad_requests_are_refused(api: Api) -> None:
    changes: list[tuple[dict[str, Any], int, str]] = [
        ({"text": "  "}, 400, "invalid"),
        ({"text": "a" * 200_001}, 422, "invalid"),
        ({"attachments": ["0" * 16]}, 404, "not_found"),
        ({"conversation_id": "0" * 16}, 404, "not_found"),
        ({"conversation_id": "'; DROP TABLE messages"}, 422, "invalid"),
        ({"model": "nobody/nothing"}, 503, "model_missing"),
        ({"surprise": 1}, 422, "invalid"),
    ]
    for change, status, code in changes:
        reply = await api.post("/api/messages", json={**BLANK, "text": "a", **change})
        assert (reply.status_code, reply.json()["error"]["code"]) == (status, code), change
    assert (await api.get("/api/conversations")).json()["conversations"] == []


async def test_a_restart_keeps_what_was_written(
    start: Callable[[], Awaitable[Api]], provider: FakeProvider, settings: Settings
) -> None:
    api = await start()
    provider.scripts = [[TextDelta("Half"), asyncio.Event()]]
    begun = await send(api)
    await until(lambda: provider.held)
    api = await start()
    reply = (await api.get(f"/api/conversations/{begun['id']}")).json()["messages"][-1]
    assert (reply["status"], reply["error"], reply["content"]) == ("failed", "interrupted", "Half")


async def test_a_crash_keeps_what_was_saved(
    start: Callable[[], Awaitable[Api]], provider: FakeProvider, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runs, "_SAVE_EVERY", 0.01)
    api = await start()
    gate = asyncio.Event()
    provider.scripts = [[TextDelta("Saved in time"), gate, Finished("stop")]]
    begun = await send(api)

    def left_behind() -> tuple[str, str]:
        """What a crash would leave behind: the file as it is now."""
        with closing(sqlite3.connect(settings.database)) as raw:
            [row] = raw.execute("SELECT status, content FROM messages WHERE role = 'assistant'").fetchall()
            return row  # type: ignore[no-any-return]

    await until(lambda: left_behind()[1])
    assert left_behind() == ("running", "Saved in time")
    gate.set()
    await follow(api, begun)


async def test_two_servers_cannot_share_a_folder(api: Api, settings: Settings) -> None:
    from argus.services import AlreadyRunning, Services

    with pytest.raises(AlreadyRunning):
        await Services.create(settings, []).open()


async def test_organising(api: Api, provider: FakeProvider) -> None:
    made = [await finished(api, await send(api, text)) for text in ("first", "second", "third")]

    async def change(index: int, **fields: Any) -> dict[str, Any]:
        reply = await api.patch(f"/api/conversations/{made[index]['id']}", json=fields)
        assert reply.status_code == 200, reply.text
        return dict(reply.json())

    async def listed(**query: Any) -> list[str]:
        page = (await api.get("/api/conversations", params=query)).json()
        return [c["title"] for c in page["conversations"]]

    renamed = await change(0, title="  Oʻzbek tili  ")
    assert (renamed["title"], renamed["title_by"]) == ("Oʻzbek tili", "user")
    await change(1, title="two")
    await change(2, title="three")
    assert await listed() == ["three", "two", "Oʻzbek tili"]
    await change(0, pinned=True)
    assert await listed() == ["Oʻzbek tili", "three", "two"]
    await change(1, archived=True, group="Work")
    assert await listed() == ["Oʻzbek tili", "three"]
    assert await listed(archived=True) == ["two"]
    await change(2, group="Work")
    assert await listed(group="Work") == ["three"]
    assert (await api.get("/api/groups")).json() == [{"name": "Work", "count": 1}]
    assert (await change(2, group=None))["group"] is None
    assert (await change(2, pinned=False))["group"] is None
    assert (await api.patch(f"/api/conversations/{made[0]['id']}", json={"title": " "})).status_code == 422


async def test_pages_do_not_overlap(api: Api, provider: FakeProvider) -> None:
    for number in range(45):
        await follow(api, await send(api, f"n{number}"))
    seen: list[str] = []
    after = None
    while True:
        page = (await api.get("/api/conversations", params={"after": after} if after else {})).json()
        seen += [c["id"] for c in page["conversations"]]
        after = page["next"]
        if after is None:
            break
    assert len(seen) == len(set(seen)) == 45


async def test_a_title_from_the_user_is_never_replaced(api: Api, provider: FakeProvider) -> None:
    gate = asyncio.Event()
    provider.scripts = [answer("ok"), [TITLE, gate, *answer('{"title": "From the model"}')]]
    begun = await send(api)
    following = asyncio.create_task(follow(api, begun))
    await until(lambda: gate in provider.held)
    await api.patch(f"/api/conversations/{begun['id']}", json={"title": "Mine"})
    gate.set()
    events = await following
    assert not any(e["type"] == "title" for e in events)
    assert (await api.get(f"/api/conversations/{begun['id']}")).json()["title"] == "Mine"


async def test_deleting_leaves_nothing_behind(api: Api, provider: FakeProvider, settings: Settings) -> None:
    provider.scripts = [answer("The zanzibar answer"), [TITLE, *answer('{"title": "Zanzibar"}')]]
    done = await finished(api, await send(api, "zanzibar question"))
    assert b"zanzibar" in b"".join(p.read_bytes() for p in settings.data_dir.glob("zehn.db*"))
    assert (await api.delete(f"/api/conversations/{done['id']}")).status_code == 204
    assert (await api.get(f"/api/conversations/{done['id']}")).status_code == 404
    assert (await api.get("/api/search", params={"q": "zanzibar"})).json() == []
    left = b"".join(p.read_bytes() for p in settings.data_dir.glob("zehn.db*")).lower()
    assert b"zanzibar" not in left
    assert (await api.get("/api/usage")).json()["models"][0]["requests"] == 2


async def test_deleting_while_an_answer_runs(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [[TextDelta("x"), asyncio.Event()]]
    begun = await send(api)
    await until(lambda: provider.held)
    assert (await api.delete(f"/api/conversations/{begun['id']}")).status_code == 204
    assert provider.closed_early == 1
    assert (await api.get("/api/runs")).json() == []


async def test_search_forgives_spelling(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [answer("Oʻzbekistonning poytaxti — Toshkent."), answer("Мой ёжик любит яблоки 🍎 и груши")]
    first = await finished(api, await send(api, "Poytaxt qaysi?"))
    second = await finished(api, await send(api, "Расскажи про ежа"))

    async def find(query: str) -> list[tuple[str, str]]:
        reply = await api.get("/api/search", params={"q": query})
        assert reply.status_code == 200, reply.text
        return [
            (
                result["conversation"]["id"],
                "".join(f["text"] for hit in result["hits"] for f in hit["fragments"] if f["hit"]),
            )
            for result in reply.json()
        ]

    for query in ("o'zbekiston", "oʻzbekiston", "O‘ZBEKISTON", "ozbek"):
        [(found, hit)] = await find(query)
        assert found == first["id"] and hit.startswith("Oʻzbek"), query
    [(found, hit)] = await find("ежик")
    assert (found, hit) == (second["id"], "ёжик")
    [(found, hit)] = await find("груш")
    assert hit == "груш"  # The emoji before it must not move the highlight.
    assert await find("poytaxt mavjud-emas") == []
    for harmless in ('"', "*", "AND", "title:x", "(", "-", "NEAR(", "'"):
        await find(harmless)


def test_search_shows_the_place_where_most_words_meet() -> None:
    start = "Mountains are formed over millions of years. Mountains have steep slopes. " * 6
    text = f"{start}The highest is Mount Everest, in the Himalayas. {start}"

    def found(query: str) -> tuple[str, list[str]]:
        parts = fragments(text, query)
        return "".join(p.text for p in parts), [p.text for p in parts if p.hit]

    shown, hits = found("mount everest")
    assert "Mount Everest" in shown and shown.startswith("…") and shown.endswith("…")
    assert "Everest" in hits and len(shown) < 260
    # A whole word is a better match than the beginning of a longer one.
    assert "Mount Everest" in found("mount")[0]
    assert found("mountain")[0].startswith("Mountains are formed")
    assert found("nothing") == (text[:240] + "…", [])


@pytest.mark.parametrize(
    ("markdown", "expected"),
    [
        ("## Natija\n\n**Muhim:** *shoshma*, `x = 1`.", "Natija Muhim: shoshma, x = 1."),
        ("| Shahar | Aholi |\n|:---|---:|\n| Toshkent | 3 mln |", "Shahar, Aholi Toshkent, 3 mln"),
        ("Tanlang: a | b", "Tanlang: a | b"),
        ("1. Bir\n2. Ikki\n   - ichki\n> iqtibos", "1. Bir 2. Ikki ichki iqtibos"),
        ("```python\nprint(a * b)\n```", "print(a * b)"),
        ("[Hujjat](https://example.com/a_b_c) va ![rasm](x.png)", "Hujjat va rasm"),
        ("2*3*4 = 24, snake_case_name, 10 * 2 * 3, a_b", "2*3*4 = 24, snake_case_name, 10 * 2 * 3, a_b"),
        ("\\( a^2 \\) va $$b$$, narxi $5", "a^2 va b, narxi $5"),
    ],
)
def test_plain_text_of_markdown(markdown: str, expected: str) -> None:
    assert " ".join(plain(markdown).split()) == expected


def test_plain_text_is_fast_for_hostile_text() -> None:
    began = time.perf_counter()
    for text in ("*" * 200_000, "[" * 200_000, "`a" * 100_000, "_a " * 100_000, "| " * 100_000, "-" * 200_000 + "x"):
        plain(text)
    assert time.perf_counter() - began < 3


async def test_an_answer_that_goes_in_circles_is_stopped(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [[TextDelta("Bir gap. "), *[TextDelta("yoki qoʻlga kiritish, ") for _ in range(500)]]]
    answer = (await finished(api, await send(api)))["messages"][-1]
    assert (answer["status"], answer["halted"]) == ("complete", "circling")
    assert answer["content"].startswith("Bir gap. yoki")
    assert len(answer["content"]) < 2000
    assert provider.closed_early == 1


def test_what_only_looks_like_a_circle() -> None:
    circle = Circle()
    rows = [f"| {n} | {n * n} | yes |\n" for n in range(400)]
    assert not any(circle.closes(row) for row in rows)
    assert not any(circle.closes("ha ") for _ in range(400))
    assert circle.closes("ha " * 100)


async def test_when_the_user_speaks_the_model_knows(api: Api, provider: FakeProvider) -> None:
    first = await finished(api, await send(api, "Salom", spoken=True))
    assert "conversation by voice" in provider.requests[0].messages[0].text
    parent = first["messages"][-1]["id"]
    await finished(api, await send(api, "Yana salom", conversation_id=first["id"], parent_id=parent))
    assert "conversation by voice" not in provider.requests[-1].messages[0].text
