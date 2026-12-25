"""The work on an answer: steps, permissions, questions to the user, limits, and stopping."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from argus.agent import acting
from argus.chat import run as running
from argus.chat import runs
from argus.config import Settings
from argus.errors import ErrorCode, ProviderError
from argus.providers.base import Finished, TextDelta, Usage

from .support import LARGE, MODEL, FakeProvider, answer, texts, until, wants

type Api = httpx.AsyncClient


async def send(api: Api, text: str, *, model: str = LARGE.id, conversation: Any = None) -> Any:
    """Sends a message, and returns the conversation while the answer is being written."""
    response = await api.post(
        "/api/messages",
        json={
            "conversation_id": conversation and conversation["id"],
            "parent_id": conversation and conversation["messages"][-1]["id"],
            "text": text,
            "attachments": [],
            "model": model,
            "thinking": None,
            "uses_memory": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def events(api: Api, run_id: str) -> list[Any]:
    response = await api.get(f"/api/runs/{run_id}/events")
    return [json.loads(line) for line in response.text.splitlines() if line]


async def finished(api: Api, begun: Any) -> Any:
    """The answer once it is there."""
    try:
        async with asyncio.timeout(20):
            await events(api, begun["messages"][-1]["id"])
    except TimeoutError:
        waiting = [one["step"] for one in (await api.get("/api/waiting")).json()]
        raise AssertionError(f"not finished, and the user is asked about {waiting}") from None
    return (await api.get(f"/api/conversations/{begun['id']}")).json()["messages"][-1]


async def asked(api: Api) -> Any:
    """The step that waits for the user."""
    async with asyncio.timeout(10):
        while not (found := (await api.get("/api/waiting")).json()):  # noqa: ASYNC110
            await asyncio.sleep(0.005)
    return found[0]


async def decide(api: Api, waiting: Any, decision: str, words: str = "") -> httpx.Response:
    return await api.post(f"/api/steps/{waiting['step']['id']}/decide", json={"decision": decision, "words": words})


async def allow(api: Api, **changes: Any) -> None:
    """Sets permissions the way the user does, in Creator Mode."""
    token = (await api.post("/api/creator/on", json={"passphrase": None})).json()["token"]
    given = (await api.get("/api/permissions")).json()["permissions"]
    response = await api.put("/api/permissions", json=given | changes, headers={"x-argus-creator": token})
    assert response.status_code == 200, response.text


def told(provider: FakeProvider, number: int = -1) -> list[str]:
    """What tools said, as a model has read it with one of the requests for an answer."""
    return [message.text for message in provider.asked()[number].messages if message.role == "tool"]


async def test_a_step_is_carried_out_and_the_model_is_told(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [
        wants(("calculate", {"expressions": ["1250 * 1.12"]}), text="Hisoblab koʻraman.", thoughts="Multiply."),
        answer("Jami 1400.", Usage(input=130, output=7)),
    ]
    begun = await send(api, "1250 ga 12 foiz qoʻshilsa qancha boʻladi?")
    seen = await events(api, begun["messages"][-1]["id"])
    message = (await api.get(f"/api/conversations/{begun['id']}")).json()["messages"][-1]

    assert message["content"] == "Hisoblab koʻraman.\n\nJami 1400." and message["status"] == "complete"
    [step] = message["steps"]
    assert (step["tool"], step["status"], step["about"], step["effect"]) == (
        "calculate",
        "done",
        "1250 * 1.12",
        "none",
    )
    # The page shows the step where it happened, between the two sentences.
    assert step["at"] == len("Hisoblab koʻraman.") and step["ended_at"] >= step["began_at"]
    # What it took is a sum. How full the context is comes from the last request alone.
    assert message["tokens"] == {"input": 230, "output": 27, "reasoning": None, "cached": None, "context": 137}

    first, second = provider.asked()
    assert {"plan", "calculate", "read_file", "search_web"} <= {tool.name for tool in first.tools}
    *_, call, result = second.messages
    assert call.role == "assistant" and call.text == "Hisoblab koʻraman." and call.reasoning == "Multiply."
    assert call.tool_calls[0].name == "calculate" and result.tool_call_id == call.tool_calls[0].id
    assert result.text.startswith("1250 * 1.12 = 1400") and "[Answer in Uzbek" in result.text

    kinds = [event["type"] for event in seen]
    assert kinds.index("step") < kinds.index("done")
    phases = [event["phase"] for event in seen if event["type"] in ("phase", "snapshot")]
    assert "acting" in phases or "preparing" in phases


async def test_a_plan_is_shown_and_not_a_step(api: Api, provider: FakeProvider) -> None:
    def plan(*states: str) -> dict[str, Any]:
        names = ("Oʻqish", "Yozish", "Tekshirish")
        return {"steps": [{"text": n, "state": s} for n, s in zip(names, states, strict=True)]}

    provider.scripts = [
        wants(("plan", plan("doing", "open", "open"))),
        wants(("clock", {}), ("plan", plan("done", "done", "doing"))),
        answer("Tayyor."),
    ]
    begun = await send(api, "Uchta ish bor.")
    seen = await events(api, begun["messages"][-1]["id"])
    message = (await api.get(f"/api/conversations/{begun['id']}")).json()["messages"][-1]
    assert [item["state"] for item in message["plan"]] == ["done", "done", "doing"]
    assert [step["tool"] for step in message["steps"]] == ["clock"]
    assert all(event["step"]["tool"] != "plan" for event in seen if event["type"] == "step")
    [task] = (await api.get("/api/tasks")).json()["tasks"]
    assert task["question"] == "Uchta ish bor." and len(task["plan"]) == 3 and task["steps"] == 1


async def test_files_are_made_in_its_own_folder_and_can_be_taken_back(
    api: Api, provider: FakeProvider, settings: Settings
) -> None:
    provider.scripts = [
        wants(("write_file", {"path": "work/reja.md", "text": "# Reja\n"})),
        wants(("edit_file", {"path": "work/reja.md", "changes": [{"old": "# Reja", "new": "# Haftalik reja"}]})),
        answer("Faylni yozdim."),
    ]
    message = await finished(api, await send(api, "Reja yoz."))
    path = settings.work / "reja.md"
    assert path.read_text() == "# Haftalik reja\n"
    made, edited = message["steps"]
    assert made["effect"] == "make" and made["checked"] is True and made["touched"][0]["change"] == "made"
    assert edited["effect"] == "change" and edited["undo"] == "possible"
    assert "Checked: it is on the disk" in told(provider)[0]

    # Only the latest state can be taken back.
    response = await api.post(f"/api/steps/{made['id']}/undo")
    assert response.status_code == 409 and response.json()["error"]["code"] == "changed"
    assert (await api.post(f"/api/steps/{edited['id']}/undo")).json()["undo"] == "done"
    assert path.read_text() == "# Reja\n"
    assert (await api.post(f"/api/steps/{made['id']}/undo")).json()["undo"] == "done" and not path.exists()
    assert (await api.post(f"/api/steps/{made['id']}/undo")).status_code == 404

    entries = [entry["action"] for entry in (await api.get("/api/journal")).json()["entries"]]
    assert entries[:4] == ["files_restored", "files_restored", "files_changed", "files_changed"]


async def test_all_changes_of_an_answer_can_be_taken_back_at_once(
    api: Api, provider: FakeProvider, settings: Settings
) -> None:
    provider.scripts = [
        wants(
            ("write_file", {"path": "work/a.txt", "text": "1"}), ("write_file", {"path": "work/b.txt", "text": "2"})
        ),
        wants(("move_files", {"files": [{"path": "work/a.txt", "to": "work/c/a.txt"}]})),
        answer("Boʻldi."),
    ]
    message = await finished(api, await send(api, "Fayllar qil."))
    assert (settings.work / "c/a.txt").read_text() == "1"
    [task] = (await api.get("/api/tasks")).json()["tasks"]
    assert [(item["name"], item["change"]) for item in task["changes"]] == [
        ("work/a.txt", "made"),
        ("work/b.txt", "made"),
        ("work/c/a.txt", "moved"),
    ]
    done = (await api.post(f"/api/tasks/{message['id']}/undo")).json()
    assert len(done) == 3 and not [path for path in settings.work.rglob("*") if path.is_file()]


async def test_the_user_is_asked_before_anything_is_deleted(
    api: Api, provider: FakeProvider, settings: Settings
) -> None:
    (settings.work / "eski.txt").write_text("eski")
    provider.scripts = [wants(("delete_files", {"paths": ["work/eski.txt"]})), answer("Oʻchirmadim.")]
    begun = await send(api, "Eski faylni oʻchir.")
    waiting = await asked(api)
    step = waiting["step"]
    assert waiting["conversation"]["id"] == begun["id"] and step["reasons"] == ["deletes"]
    assert step["status"] == "asking" and step["preview"]["for_task"] is False
    assert step["preview"]["paths"][0][0].endswith("work/eski.txt")
    [active] = (await api.get("/api/runs")).json()
    assert active["phase"] == "asking" and active["step"]["id"] == step["id"]

    # Deleting cannot be allowed for all that follows, and nobody else's step can be allowed.
    assert (await decide(api, waiting, "task")).status_code == 422
    assert (await api.post(f"/api/steps/{'0' * 16}/decide", json={"decision": "once"})).status_code == 409
    assert (await decide(api, waiting, "no", "Kerak boʻladi")).status_code == 204
    message = await finished(api, begun)
    assert (settings.work / "eski.txt").exists()
    [refused] = message["steps"]
    assert (refused["status"], refused["decision"]) == ("refused", "no")
    assert "has not allowed" in told(provider)[0] and "Kerak boʻladi" in told(provider)[0]
    # A decision counts once.
    assert (await decide(api, waiting, "once")).status_code == 409


async def test_after_a_yes_it_is_done(api: Api, provider: FakeProvider, settings: Settings) -> None:
    (settings.work / "eski.txt").write_text("eski")
    provider.scripts = [wants(("delete_files", {"paths": ["work/eski.txt"]})), answer("Oʻchirdim.")]
    begun = await send(api, "Eski faylni oʻchir.")
    await decide(api, await asked(api), "once")
    message = await finished(api, begun)
    [step] = message["steps"]
    assert step["status"] == "done" and step["decision"] == "once" and not (settings.work / "eski.txt").exists()
    entries = (await api.get("/api/journal")).json()["entries"]
    assert [entry["action"] for entry in entries[:2]] == ["files_changed", "step_allowed"]
    await api.post(f"/api/steps/{step['id']}/undo")
    assert (settings.work / "eski.txt").read_text() == "eski"


async def test_what_was_shown_is_what_is_done(api: Api, provider: FakeProvider, settings: Settings) -> None:
    """If a file changes while the user decides, they have not agreed to what would happen now."""
    path = settings.work / "a.txt"
    path.write_text("one")
    await allow(api, autonomy="assist")
    provider.scripts = [
        wants(("edit_file", {"path": "work/a.txt", "changes": [{"old": "one", "new": "two"}]})),
        answer("Oʻzgargan ekan."),
    ]
    begun = await send(api, "Oʻzgartir.")
    waiting = await asked(api)
    assert [line["kind"] for line in waiting["step"]["preview"]["lines"]] == ["gone", "new"]
    path.write_text("one and more")
    await decide(api, waiting, "once")
    [step] = (await finished(api, begun))["steps"]
    assert (step["status"], step["error"]) == ("failed", "changed") and path.read_text() == "one and more"


async def test_a_permission_for_the_task_covers_the_same_kind_of_step(
    api: Api, provider: FakeProvider, settings: Settings
) -> None:
    await allow(api, autonomy="assist")
    provider.scripts = [
        wants(("write_file", {"path": "work/1.txt", "text": "1"})),
        wants(("write_file", {"path": "work/2.txt", "text": "2"})),
        answer("Tayyor."),
        wants(("write_file", {"path": "work/3.txt", "text": "3"})),
        answer("Boʻlmadi."),
    ]
    begun = await send(api, "Uchta fayl yoz.")
    waiting = await asked(api)
    assert waiting["step"]["reasons"] == ["level"] and waiting["step"]["preview"]["for_task"] is True
    await decide(api, waiting, "task")
    first = await finished(api, begun)
    assert [step["decision"] for step in first["steps"]] == ["task", None]
    # With the next answer it is over.
    conversation = (await api.get(f"/api/conversations/{begun['id']}")).json()
    begun = await send(api, "Yana bitta.", conversation=conversation)
    await decide(api, await asked(api), "no")
    await finished(api, begun)
    assert sorted(path.name for path in settings.work.iterdir()) == ["1.txt", "2.txt"]


async def test_permissions_count_from_the_next_step_on(api: Api, provider: FakeProvider, settings: Settings) -> None:
    gate = asyncio.Event()
    provider.scripts = [
        wants(("write_file", {"path": "work/1.txt", "text": "1"})),
        [gate, *wants(("write_file", {"path": "work/2.txt", "text": "2"}))],
        answer("Toʻxtadim."),
    ]
    begun = await send(api, "Yoz.")
    await until(lambda: provider.held)
    given = (await api.get("/api/permissions")).json()["permissions"]
    # Taking something away needs no Creator Mode.
    assert (await api.put("/api/permissions", json=given | {"acting": False})).status_code == 200
    gate.set()
    message = await finished(api, begun)
    assert [step["status"] for step in message["steps"]] == ["done", "refused"]
    assert [path.name for path in settings.work.iterdir()] == ["1.txt"]
    assert "switched this off" in told(provider)[-1]


async def test_with_everything_switched_off_there_are_no_tools(api: Api, provider: FakeProvider) -> None:
    await allow(api, acting=False)
    message = await finished(api, await send(api, "Salom"))
    [request] = provider.asked()
    assert not request.tools and "What you cannot do" in request.messages[0].text and message["steps"] == []


async def test_only_to_advise(api: Api, provider: FakeProvider) -> None:
    await allow(api, autonomy="advise")
    await finished(api, await send(api, "Salom"))
    names = {tool.name for tool in provider.asked()[0].tools}
    assert "read_file" in names and "search_web" in names
    assert not names & {"write_file", "edit_file", "move_files", "delete_files", "run_python", "add_source"}


async def test_a_model_that_knows_no_tools_just_answers(api: Api, provider: FakeProvider) -> None:
    provider.known = [replace(LARGE, tools=False)]
    await finished(api, await send(api, "Salom"))
    [request] = provider.asked()
    assert not request.tools and "The user can choose another one" in request.messages[0].text


async def test_a_small_model_gets_only_what_it_can_handle(api: Api, provider: FakeProvider) -> None:
    await finished(api, await send(api, "Salom", model=MODEL.id))
    names = {tool.name for tool in provider.asked()[0].tools}
    assert "search_library" in names and "plan" not in names and len(names) < 10


@pytest.mark.parametrize(
    ("call", "error", "said"),
    [
        (("fly", {}), "unknown_tool", "There is no such tool"),
        (("read_file", {}), "bad_arguments", "path: Field required"),
        (("read_file", {"path": "work/a", "sudo": True}), "bad_arguments", "sudo"),
        (("read_file", {"path": "work/missing.txt"}), "not_found", "There is no file work/missing.txt"),
        (("read_file", {"path": "/etc/passwd"}), "outside", "Every name begins with one of the folders"),
        (("read_file", {"path": "work/../../.env"}), "outside", '".."'),
    ],
)
async def test_the_model_is_told_what_went_wrong(
    api: Api, provider: FakeProvider, call: tuple[str, dict[str, Any]], error: str, said: str
) -> None:
    provider.scripts = [wants(call), answer("Boʻlmadi.")]
    message = await finished(api, await send(api, "Qil."))
    [step] = message["steps"]
    assert (step["status"], step["error"]) == ("failed", error) and said in told(provider)[0]
    assert message["status"] == "complete"


async def test_a_mistake_in_a_tool_does_not_end_the_answer(
    api: Api, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object, **__: object) -> None:
        raise RuntimeError("private details")

    monkeypatch.setattr("argus.agent.thinking.evaluate", broken)
    provider.scripts = [wants(("calculate", {"expressions": ["1 + 1"]})), answer("Hisoblay olmadim.")]
    message = await finished(api, await send(api, "Hisobla."))
    assert message["steps"][0]["error"] == "internal" and message["content"] == "Hisoblay olmadim."
    assert "private details" not in told(provider)[0]


async def test_the_same_step_again_and_again_is_refused(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [*(wants(("clock", {})) for _ in range(4)), answer("Soat besh.")]
    message = await finished(api, await send(api, "Soat nechi?"))
    assert [step["status"] for step in message["steps"]] == ["done", "done", "refused", "refused"]
    assert message["halted"] == "repeated" and message["content"] == "Soat besh."
    last = provider.asked()[-1]
    assert not last.may_call and "No more steps are possible" in last.messages[-1].text


async def test_after_a_change_the_same_look_is_new(api: Api, provider: FakeProvider) -> None:
    look = ("list_files", {"folder": "work"})
    provider.scripts = [
        wants(look),
        wants(look),
        wants(("write_file", {"path": "work/a.txt", "text": "a"})),
        wants(look),
        answer("Mana."),
    ]
    message = await finished(api, await send(api, "Koʻr."))
    assert {step["status"] for step in message["steps"]} == {"done"} and message["halted"] is None
    assert "work/a.txt" in told(provider)[-1]


async def test_there_is_a_limit_for_steps(api: Api, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(acting, "MOST_STEPS", 3)
    calls = [("calculate", {"expressions": [f"{n} + 1"]}) for n in range(5)]
    provider.scripts = [wants(*calls), answer("Yetarli.")]
    message = await finished(api, await send(api, "Hisobla."))
    assert len(message["steps"]) == 3 and message["halted"] == "steps" and message["content"] == "Yetarli."
    results = told(provider)
    assert len(results) == 5 and results[3].startswith("This was not done")


async def test_there_is_a_limit_for_requests(
    api: Api, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(acting, "MOST_TURNS", 2)
    provider.scripts = [
        *(wants(("calculate", {"expressions": [f"{n} + 1"]})) for n in range(2)),
        # It may not call any more. If it does all the same, nothing happens.
        [TextDelta("Boʻldi."), *wants(("calculate", {"expressions": ["9 + 9"]}))],
    ]
    message = await finished(api, await send(api, "Hisobla."))
    assert len(message["steps"]) == 2 and message["content"] == "Boʻldi." and message["halted"] == "steps"


async def test_when_time_runs_out_it_writes_what_it_has(
    api: Api, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(running, "LONGEST_RUN", 60.0)
    monkeypatch.setattr(runs, "_LAST_WORDS", 60.0)
    provider.scripts = [wants(("clock", {})), answer("Shuncha topdim.")]
    message = await finished(api, await send(api, "Qidir."))
    assert message["halted"] == "time" and message["content"] == "Shuncha topdim."


async def test_waiting_for_the_user_does_not_take_time(
    api: Api, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    monkeypatch.setattr(running, "LONGEST_RUN", 1.0)
    monkeypatch.setattr(runs, "_LAST_WORDS", 0.0)
    (settings.work / "a.txt").write_text("a")
    provider.scripts = [wants(("delete_files", {"paths": ["work/a.txt"]})), answer("Oʻchirdim.")]
    begun = await send(api, "Oʻchir.")
    waiting = await asked(api)
    await asyncio.sleep(1.2)
    await decide(api, waiting, "once")
    message = await finished(api, begun)
    assert message["status"] == "complete" and not (settings.work / "a.txt").exists()


async def test_an_answer_can_be_stopped_while_it_asks(api: Api, provider: FakeProvider, settings: Settings) -> None:
    (settings.work / "a.txt").write_text("a")
    provider.scripts = [
        wants(("delete_files", {"paths": ["work/a.txt"]}), ("clock", {}), text="Endi oʻchiraman."),
    ]
    begun = await send(api, "Oʻchir.")
    await asked(api)
    assert (await api.post(f"/api/runs/{begun['messages'][-1]['id']}/stop")).json() is True
    message = await finished(api, begun)
    assert message["status"] == "stopped" and message["content"] == "Endi oʻchiraman."
    assert [step["status"] for step in message["steps"]] == ["stopped", "stopped"]
    assert (settings.work / "a.txt").exists() and (await api.get("/api/waiting")).json() == []


async def test_after_a_restart_nothing_goes_on(
    start: Callable[[], Awaitable[Api]], provider: FakeProvider, settings: Settings
) -> None:
    api = await start()
    (settings.work / "a.txt").write_text("a")
    provider.scripts = [wants(("delete_files", {"paths": ["work/a.txt"]}))]
    begun = await send(api, "Oʻchir.")
    await asked(api)
    api = await start()
    message = (await api.get(f"/api/conversations/{begun['id']}")).json()["messages"][-1]
    assert (message["status"], message["error"]) == ("failed", "interrupted")
    assert message["steps"][0]["status"] == "stopped" and (settings.work / "a.txt").exists()


async def test_what_the_user_adds_is_read_before_the_next_step(api: Api, provider: FakeProvider) -> None:
    gate = asyncio.Event()
    provider.scripts = [[TextDelta("Boshladim."), gate, *wants(("clock", {}))], answer("Qisqa yozdim.")]
    begun = await send(api, "Hisobot yoz.")
    run_id = begun["messages"][-1]["id"]
    await until(lambda: provider.held)
    said = (await api.post(f"/api/runs/{run_id}/tell", json={"text": "Qisqaroq boʻlsin"})).json()
    assert (said["tool"], said["status"], said["about"]) == ("said", "waiting", "Qisqaroq boʻlsin")
    gate.set()
    message = await finished(api, begun)
    clock, said = message["steps"]
    assert clock["tool"] == "clock" and said["status"] == "done"  # In the order in which the model has read them.
    *_, result, words = provider.asked()[-1].messages
    assert result.role == "tool" and words.role == "user" and words.text.startswith("Qisqaroq boʻlsin")
    # Once the answer is there, it is too late.
    assert (await api.post(f"/api/runs/{run_id}/tell", json={"text": "Yana"})).status_code == 409


async def test_nothing_is_changed_before_new_words_are_read(
    api: Api, provider: FakeProvider, settings: Settings
) -> None:
    (settings.work / "reja.txt").write_text("Dushanba")
    gate = asyncio.Event()
    provider.scripts = [
        [
            gate,
            *wants(
                ("read_file", {"path": "work/reja.txt"}),
                ("write_file", {"path": "work/hisobot.md", "text": "Uzun"}),
            ),
        ],
        wants(("write_file", {"path": "work/hisobot.md", "text": "Qisqa"})),
        answer("Qisqa yozdim."),
    ]
    begun = await send(api, "Hisobot yoz.")
    await until(lambda: provider.held)
    await api.post(f"/api/runs/{begun['messages'][-1]['id']}/tell", json={"text": "Qisqaroq boʻlsin"})
    gate.set()
    message = await finished(api, begun)
    assert [(step["tool"], step["status"], step["reasons"]) for step in message["steps"]] == [
        ("read_file", "done", []),
        ("write_file", "refused", ["said"]),
        ("said", "done", []),
        ("write_file", "done", []),
    ]
    assert "which you read next" in told(provider, 1)[1]
    assert (settings.work / "hisobot.md").read_text() == "Qisqa"


async def test_words_that_come_with_the_last_sentence_get_another_answer(api: Api, provider: FakeProvider) -> None:
    gate = asyncio.Event()
    provider.scripts = [[TextDelta("Toshkent."), gate, Finished("stop")], answer("Astana.")]
    begun = await send(api, "Poytaxt?")
    await until(lambda: provider.held)
    await api.post(f"/api/runs/{begun['messages'][-1]['id']}/tell", json={"text": "Qozogʻistonniki"})
    gate.set()
    message = await finished(api, begun)
    assert message["content"] == "Toshkent.\n\nAstana." and message["steps"][0]["at"] == len("Toshkent.")
    assert texts(provider.asked()[-1].messages) == [
        ("user", "Poytaxt?"),
        ("assistant", "Toshkent."),
        ("user", "Qozogʻistonniki"),
    ]
    # Later questions come after all of it, in the same order.
    provider.scripts = [answer("Yaxshi.")]
    conversation = (await api.get(f"/api/conversations/{begun['id']}")).json()
    await finished(api, await send(api, "Rahmat", conversation=conversation))
    assert texts(provider.asked()[-1].messages) == [
        ("user", "Poytaxt?"),
        ("assistant", "Toshkent."),
        ("user", "Qozogʻistonniki"),
        ("assistant", "Astana."),
        ("user", "Rahmat"),
    ]


async def test_a_pause_begins_after_the_step_and_ends_when_the_user_says_so(api: Api, provider: FakeProvider) -> None:
    gate = asyncio.Event()
    provider.scripts = [[gate, *wants(("clock", {}))], answer("Davom etdim.")]
    begun = await send(api, "Ishla.")
    run_id = begun["messages"][-1]["id"]
    await until(lambda: provider.held)
    assert (await api.post(f"/api/runs/{run_id}/pause")).json() is True
    gate.set()
    async with asyncio.timeout(10):
        while (await api.get("/api/runs")).json()[0]["phase"] != "paused":  # noqa: ASYNC110
            await asyncio.sleep(0.005)
    assert len(provider.asked()) == 1
    assert (await api.post(f"/api/runs/{run_id}/resume")).json() is True
    message = await finished(api, begun)
    assert message["content"] == "Davom etdim." and message["steps"][0]["status"] == "done"
    assert (await api.post(f"/api/runs/{run_id}/pause")).json() is False


async def test_who_waits_for_the_user_does_not_keep_others_waiting(
    api: Api, provider: FakeProvider, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runs, "MOST_RUNS", 1)
    (settings.work / "a.txt").write_text("a")
    provider.scripts = [wants(("delete_files", {"paths": ["work/a.txt"]})), answer("Salom!"), answer("Qoldirdim.")]
    begun = await send(api, "Oʻchir.")
    waiting = await asked(api)
    other = await finished(api, await send(api, "Salom"))
    assert other["content"] == "Salom!"
    await decide(api, waiting, "no")
    assert (await finished(api, begun))["content"] == "Qoldirdim."


async def test_a_model_that_only_acts_is_asked_for_an_answer(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [wants(("clock", {})), [Finished("stop")], answer("Soat besh.")]
    message = await finished(api, await send(api, "Soat nechi?"))
    assert message["content"] == "Soat besh." and len(provider.asked()) == 3
    assert "Now write your answer" in provider.asked()[-1].messages[-1].text


async def test_a_model_that_only_says_it_has_written_a_file_is_told_so(
    api: Api, provider: FakeProvider, settings: Settings
) -> None:
    provider.scripts = [
        answer("270 000. Natijani `work/transport.txt` fayliga yozdim."),
        wants(("write_file", {"path": "work/transport.txt", "text": "270 000"})),
        answer("Endi fayl joyida."),
    ]
    message = await finished(api, await send(api, "Jamini work/transport.txt ga yoz."))
    assert "work/transport.txt does not exist" in provider.asked()[1].messages[-1].text
    assert message["content"].endswith("yozdim.\n\nEndi fayl joyida.") and message["absent"] == []
    assert (settings.work / "transport.txt").read_text() == "270 000"


async def test_who_goes_on_saying_so_is_not_believed(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [answer("work/a.txt ga yozdim."), answer("work/a.txt joyida.")]
    message = await finished(api, await send(api, "work/a.txt ga yoz."))
    assert message["absent"] == ["work/a.txt"] and len(provider.asked()) == 2


@pytest.mark.parametrize("local", [False, True])
async def test_a_large_model_may_name_files_that_it_could_make(
    api: Api, provider: FakeProvider, *, local: bool
) -> None:
    """Small ones that run here do not do that. They mean that the file is there."""
    provider.known = [replace(LARGE, local=local)]
    provider.scripts = [answer("Xohlasangiz, work/reja.md ga yozaman."), answer("Hali yozmadim.")]
    message = await finished(api, await send(api, "Reja tuz."))
    assert len(provider.asked()) == 1 + local and message["absent"] == (["work/reja.md"] if local else [])


async def test_what_was_deleted_earlier_is_known_to_be_gone(
    api: Api, provider: FakeProvider, settings: Settings
) -> None:
    provider.known = [replace(LARGE, local=True)]
    provider.scripts = [
        wants(
            ("write_file", {"path": "work/a.txt", "text": "a"}), ("write_file", {"path": "work/b.txt", "text": "b"})
        ),
        wants(("delete_files", {"paths": ["work/a.txt"]})),
        answer("Tayyor."),
        answer("work/a.txt oʻchirilgan."),
        answer("work/b.txt joyida."),
        answer("Yoʻq ekan."),
    ]
    begun = await send(api, "Ikkita fayl yoz, birinchisini oʻchir.")
    await decide(api, await asked(api), "once")
    await finished(api, begun)
    (settings.work / "b.txt").unlink()  # By the user, without Argus.
    first = await finished(api, await send(api, "a.txt qani?"))
    second = await finished(api, await send(api, "b.txt qani?"))
    assert first["absent"] == [] and second["absent"] == ["work/b.txt"]


async def test_what_a_step_was_about_needs_no_correction(
    api: Api, provider: FakeProvider, settings: Settings
) -> None:
    (settings.work / "b.txt").write_text("b")
    provider.scripts = [
        wants(("read_file", {"path": "work/a.txt"}), ("read_file", {"path": "work/b.txt"})),
        answer("work/a.txt yoʻq, work/b.txt da b yozilgan."),
    ]
    message = await finished(api, await send(api, "work/a.txt va work/b.txt da nima bor?"))
    assert len(provider.asked()) == 2 and message["absent"] == []


async def test_each_request_is_counted(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [wants(("clock", {})), answer("Besh.", Usage(input=120, output=3))]
    await finished(api, await send(api, "Soat nechi?"))
    usage = (await api.get("/api/usage")).json()["models"]
    [large] = [entry for entry in usage if entry["model"] == "large"]
    # Two for the answer, one for the title, and one to learn from the question.
    assert large["requests"] >= 3 and large["input"] >= 220


async def test_a_failure_in_the_middle_keeps_what_was_done(api: Api, provider: FakeProvider) -> None:
    provider.scripts = [
        wants(("clock", {}), text="Qarayapman."),
        [ProviderError(ErrorCode.NO_BALANCE, "HTTP 402")],
    ]
    message = await finished(api, await send(api, "Soat nechi?"))
    assert (message["status"], message["error"], message["content"]) == ("failed", "no_balance", "Qarayapman.")
    assert message["steps"][0]["status"] == "done"


async def test_earlier_steps_stay_in_the_conversation(api: Api, provider: FakeProvider, settings: Settings) -> None:
    (settings.work / "uzun.txt").write_text("soʻz " * 3000)
    provider.scripts = [
        wants(("read_file", {"path": "work/uzun.txt"}), text="Oʻqiyman.", thoughts="First look."),
        answer("Oʻqidim."),
        answer("Uzun matn edi."),
    ]
    begun = await send(api, "Faylni oʻqi.")
    await finished(api, begun)
    assert len(told(provider)[0]) > 10_000
    conversation = (await api.get(f"/api/conversations/{begun['id']}")).json()
    await finished(api, await send(api, "Nima yozilgan edi?", conversation=conversation))
    system, question, call, result, reply, again = provider.asked()[-1].messages
    assert [m.role for m in (system, question, call, result, reply, again)] == [
        "system",
        "user",
        "assistant",
        "tool",
        "assistant",
        "user",
    ]
    assert call.text == "Oʻqiyman." and call.reasoning == "First look." and call.tool_calls[0].name == "read_file"
    assert result.tool_call_id == call.tool_calls[0].id and len(result.text) < 4300
    assert "more characters stood here" in result.text and result.text.rstrip().endswith(">")
    assert reply.text == "Oʻqidim." and not reply.reasoning


async def test_long_work_is_shortened_until_it_fits(api: Api, provider: FakeProvider, settings: Settings) -> None:
    for number in range(4):
        (settings.work / f"{number}.txt").write_text(f"{number} soʻz " * 1500)
    provider.scripts = [
        *(wants(("read_file", {"path": f"work/{number}.txt"})) for number in range(4)),
        answer("Hammasini oʻqidim."),
    ]
    message = await finished(api, await send(api, "Oʻqi.", model=MODEL.id))
    assert message["status"] == "complete"
    results = told(provider)
    assert len(results) == 4 and len(results[-1]) > 2000 and len(results[0]) < 900


async def test_a_request_that_does_not_fit_is_sent_again_with_less(
    api: Api, provider: FakeProvider, settings: Settings
) -> None:
    (settings.work / "a.txt").write_text("soʻz " * 2000)
    provider.scripts = [
        wants(("read_file", {"path": "work/a.txt"})),
        [ProviderError(ErrorCode.TOO_LONG, "HTTP 400")],
        answer("Oʻqidim."),
    ]
    message = await finished(api, await send(api, "Oʻqi.", model=MODEL.id))
    assert message["status"] == "complete" and len(provider.asked()) == 3
    assert len(told(provider, 2)[0]) < len(told(provider, 1)[0])


async def test_calls_that_are_no_json_can_be_sent_back(api: Api, provider: FakeProvider) -> None:
    from argus.providers.base import ToolCall

    broken = Finished("tool_calls", tool_calls=(ToolCall("", "clock", '{"zone": '), ToolCall("", "clock", "{}")))
    provider.scripts = [[broken], answer("Besh.")]
    message = await finished(api, await send(api, "Soat?"))
    assert [step["error"] for step in message["steps"]] == ["bad_arguments", None]
    call = provider.asked()[-1].messages[-3]
    ids = [one.id for one in call.tool_calls]
    assert all(ids) and len(set(ids)) == 2 and json.loads(call.tool_calls[0].arguments)


async def test_the_history_shows_what_went_out_or_left_something(
    api: Api, provider: FakeProvider, settings: Settings
) -> None:
    provider.scripts = [
        wants(("clock", {}), ("write_file", {"path": "work/a.txt", "text": "Salom"})),
        answer("Tayyor."),
    ]
    begun = await send(api, "Yoz.")
    await finished(api, begun)
    page = (await api.get("/api/steps")).json()
    [past] = page["steps"]
    assert past["step"]["tool"] == "write_file" and past["conversation"]["id"] == begun["id"]
    assert len((await api.get("/api/steps?everything=true")).json()["steps"]) == 2
    details = (await api.get(f"/api/steps/{past['step']['id']}")).json()
    assert json.loads(details["arguments"]) == {"path": "work/a.txt", "text": "Salom"}
    assert details["model"] == LARGE.id and details["result"].startswith("Made: work/a.txt")
    file = await api.get(f"/api/steps/{past['step']['id']}/file")
    assert file.text == "Salom" and file.headers["content-type"] == "application/octet-stream"
    assert "attachment" in file.headers["content-disposition"]
    # Of a conversation that is deleted, the steps go with it. That files were changed stays in the journal.
    await api.delete(f"/api/conversations/{begun['id']}")
    assert (await api.get("/api/steps?everything=true")).json()["steps"] == []
    entries = (await api.get("/api/journal")).json()["entries"]
    [changed] = [entry for entry in entries if entry["action"] == "files_changed"]
    assert changed["actor"] == "assistant" and changed["details"][0]["after"].endswith("work/a.txt")


def test_the_folder_for_tests_is_not_the_real_one(settings: Settings, tmp_path: Path) -> None:
    assert settings.work.is_relative_to(tmp_path)
