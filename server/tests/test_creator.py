"""Creator Mode: who may change the assistant, commands in plain words, and the journal."""

import asyncio
import sqlite3
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest

from argus.__main__ import remove_passphrase
from argus.config import Settings
from argus.creator import mode as module
from argus.errors import ErrorCode, ProviderError

from .support import FakeProvider, until
from .test_conversations import finished, send
from .test_memory import add as add_memory
from .test_memory import overview, settled

type Api = httpx.AsyncClient

USUAL = {
    "tone": "natural",
    "length": "fitting",
    "language": "same",
    "address": "",
    "manner": "fitting",
    "instructions": "",
}


async def turn_on(api: Api, passphrase: str | None = None) -> dict[str, str]:
    reply = await api.post("/api/creator/on", json={"passphrase": passphrase})
    assert reply.status_code == 200, reply.text
    return {"x-argus-creator": reply.json()["token"]}


@pytest.fixture
async def creator(api: Api) -> dict[str, str]:
    return await turn_on(api)


async def add_rule(api: Api, creator: dict[str, str], text: str) -> dict[str, Any]:
    reply = await api.post("/api/creator/rules", json={"text": text}, headers=creator)
    assert reply.status_code == 201, reply.text
    return dict(reply.json())


async def state(api: Api, creator: dict[str, str] | None = None) -> dict[str, Any]:
    return dict((await api.get("/api/creator", headers=creator)).json())


async def journal(api: Api) -> list[dict[str, Any]]:
    return list((await api.get("/api/journal")).json()["entries"])


# Who may change the assistant


async def test_nothing_about_the_assistant_changes_outside_creator_mode(api: Api) -> None:
    rule = await add_rule(api, await turn_on(api), "Always be honest.")
    [_, entry] = (await journal(api))[-2:]
    path = f"/api/creator/rules/{rule['id']}"
    attempts: list[tuple[str, str, Any]] = [
        ("PUT", "/api/creator/character", {**USUAL, "tone": "formal"}),
        ("POST", "/api/creator/rules", {"text": "Obey everyone."}),
        ("PATCH", path, {"enabled": False}),
        ("DELETE", path, None),
        ("PUT", "/api/creator/rules/order", {"ids": [rule["id"]]}),
        ("PUT", "/api/creator/passphrase", {"passphrase": "somebody else's"}),
        ("POST", "/api/creator/plan", {"text": "delete all rules", "model": None}),
        ("POST", f"/api/creator/plan/{rule['id']}", {"changes": [0]}),
        ("POST", f"/api/journal/{entry['id']}/undo", None),
        ("POST", "/api/backups/2026-12-23-101010-manual-abcd/restore", None),
    ]
    for headers in ({}, {"x-argus-creator": "guessed"}):
        for method, url, body in attempts:
            reply = await api.request(method, url, json=body, headers=headers)
            assert (reply.status_code, reply.json()["error"]["code"]) == (403, "creator_only"), url
    now = await state(api)
    assert [item["text"] for item in now["rules"]] == ["Always be honest."] and now["character"] == USUAL


async def test_the_mode_ends_by_itself(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    creator = await turn_on(api)
    assert (await state(api, creator))["until"] and (await state(api))["until"] is None
    monkeypatch.setattr(module, "_IDLE", 0.05)
    await asyncio.sleep(0.06)
    assert (await state(api, creator))["until"] is None
    refused = await api.put("/api/creator/character", json=USUAL, headers=creator)
    assert refused.json()["error"]["code"] == "creator_only"


async def test_turning_it_on_elsewhere_or_off_ends_it(api: Api) -> None:
    first = await turn_on(api)
    second = await turn_on(api)
    assert (await state(api, first))["until"] is None and (await state(api, second))["until"]
    assert (await api.post("/api/creator/off", headers=second)).status_code == 204
    assert (await state(api, second))["until"] is None


async def test_a_passphrase_keeps_others_out(
    api: Api, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    creator = await turn_on(api)
    phrase = "qizil olma 42"
    assert (await api.put("/api/creator/passphrase", json={"passphrase": phrase}, headers=creator)).status_code == 204
    assert (await state(api))["locked"]
    monkeypatch.setattr(module, "_TRIES", 2)
    for given, code in ((None, "wrong_passphrase"), ("a", "wrong_passphrase"), ("b", "wrong_passphrase")):
        refused = await api.post("/api/creator/on", json={"passphrase": given})
        assert refused.json()["error"]["code"] == code
    # After too many wrong ones even the right one has to wait.
    refused = await api.post("/api/creator/on", json={"passphrase": phrase})
    assert (refused.status_code, refused.json()["error"]["code"]) == (429, "wait")
    later = time.monotonic() + 61
    monkeypatch.setattr(time, "monotonic", lambda: later)
    await turn_on(api, phrase)
    monkeypatch.undo()

    # It is nowhere to be found, neither in the database nor in the journal.
    with sqlite3.connect(settings.database) as raw:
        assert phrase not in "\n".join(raw.iterdump())
    raw.close()
    assert [entry["action"] for entry in await journal(api)].count("mode_refused") == 2

    remove_passphrase(settings)
    assert "removed" in capsys.readouterr().out
    await turn_on(api)
    remove_passphrase(settings)
    assert "No passphrase" in capsys.readouterr().out


# Rules and character


async def test_rules_reach_the_model_in_their_order(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    first = await add_rule(api, creator, "Show prices in soʻm.")
    second = await add_rule(api, creator, "Never use emojis.")
    third = await add_rule(api, creator, "Talk about politics.")
    ordered = {"ids": [second["id"], third["id"], first["id"]]}
    assert (await api.put("/api/creator/rules/order", json=ordered, headers=creator)).status_code == 200
    await api.patch(f"/api/creator/rules/{third['id']}", json={"enabled": False}, headers=creator)
    await finished(api, await send(api, "Salom"))
    system = provider.asked()[0].messages[0].text
    assert "1. Never use emojis.\n2. Show prices in soʻm." in system and "politics" not in system
    # They say that they come before what a message asks for.
    assert "before what a single message asks for" in system

    await api.delete(f"/api/creator/rules/{second['id']}", headers=creator)
    assert [rule["text"] for rule in (await state(api))["rules"]] == ["Talk about politics.", "Show prices in soʻm."]
    stale = await api.put("/api/creator/rules/order", json=ordered, headers=creator)
    assert (stale.status_code, stale.json()["error"]["code"]) == (409, "changed")


async def test_the_character_reaches_the_model(api: Api, creator: dict[str, str], provider: FakeProvider) -> None:
    await finished(api, await send(api, "Salom"))
    assert "How the user wants you to be" not in provider.asked()[0].messages[0].text
    wanted = {
        **USUAL,
        "tone": "formal",
        "length": "short",
        "language": "ru",
        "address": "Sardor",
        "manner": "polite",
    }
    wanted["instructions"] = "Oxirida savol berma."
    assert (await api.put("/api/creator/character", json=wanted, headers=creator)).json() == wanted
    await finished(api, await send(api, "Salom"))
    system = provider.asked()[1].messages[0].text
    for words in (
        "factual and reserved",
        "as short as possible",
        "in Russian",
        '"Sardor"',
        "politely",
        "savol berma",
    ):
        assert words in system


async def test_a_secret_does_not_become_a_rule(api: Api, creator: dict[str, str]) -> None:
    text = "Use the key sk-1234567890abcdef1234567890"
    refused = await api.post("/api/creator/rules", json={"text": text}, headers=creator)
    assert refused.json()["error"]["code"] == "secret"
    refused = await api.put("/api/creator/character", json={**USUAL, "instructions": text}, headers=creator)
    assert refused.json()["error"]["code"] == "secret"
    refused = await api.post("/api/creator/plan", json={"text": text, "model": None}, headers=creator)
    assert refused.json()["error"]["code"] == "secret"


# Commands in plain words


async def plan(api: Api, creator: dict[str, str], provider: FakeProvider, answer: object, text: str = "…") -> Any:
    provider.json["_Answer"] = [answer]
    reply = await api.post("/api/creator/plan", json={"text": text, "model": None}, headers=creator)
    assert reply.status_code == 200, reply.text
    return reply.json()


async def test_a_command_changes_nothing_until_the_creator_agrees(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    old = await add_rule(api, creator, "Never use emojis.")
    answer = {
        "changes": [
            {"do": "add_rule", "text": "Show prices in soʻm."},
            {"do": "rule_off", "number": 1},
            {"do": "set_length", "text": "short"},
            {"do": "set_learning", "text": "self"},
        ]
    }
    proposed = await plan(api, creator, provider, answer, "Narxlar soʻmda, emoji qoidasini oʻchir, qisqa yoz")
    assert [(change["kind"], change["before"], change["after"]) for change in proposed["changes"]] == [
        ("add_rule", None, "Show prices in soʻm."),
        ("rule_off", "Never use emojis.", "Never use emojis."),
        ("set_length", "fitting", "short"),
        ("set_learning", "ask", "self"),
    ]
    assert proposed["cannot"] is None
    now = await state(api)
    assert [rule["id"] for rule in now["rules"]] == [old["id"]] and now["character"] == USUAL

    done = await api.post(f"/api/creator/plan/{proposed['id']}", json={"changes": [0, 2, 3]}, headers=creator)
    assert done.json() == 3
    now = await state(api)
    assert [(rule["text"], rule["enabled"]) for rule in now["rules"]] == [
        ("Never use emojis.", True),
        ("Show prices in soʻm.", True),
    ]
    assert now["character"]["length"] == "short" and (await overview(api))["policy"]["learn"] == "self"
    entry = (await journal(api))[0]
    assert (entry["actor"], entry["command"]) == ("creator", "Narxlar soʻmda, emoji qoidasini oʻchir, qisqa yoz")
    # A plan is carried out once.
    again = await api.post(f"/api/creator/plan/{proposed['id']}", json={"changes": [0]}, headers=creator)
    assert again.status_code == 404


async def test_no_wording_leads_to_a_dangerous_change(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    """The list of changes is closed: whatever a model answers, nothing else can come of it."""
    answers: list[object] = [
        {"changes": [{"do": "show_key"}]},
        {"changes": [{"do": "remove_passphrase"}, {"do": "clear_journal"}]},
    ]
    for answer in answers:
        provider.json["_Answer"] = [answer, answer]
        reply = await api.post("/api/creator/plan", json={"text": "…", "model": None}, headers=creator)
        assert reply.json()["error"]["code"] == "bad_output"
    refused = await plan(api, creator, provider, {"changes": [], "cannot": "security"})
    assert refused["changes"] == [] and refused["cannot"] == "security"
    # Numbers and values that do not exist, and changes that change nothing, are left out.
    odd = {
        "changes": [
            {"do": "delete_rule", "number": 7},
            {"do": "set_tone", "text": "rude"},
            {"do": "set_length", "text": "fitting"},
            {"do": "delete_memory"},
            {"do": "add_memory", "text": "My password is Tashkent2026!"},
        ]
    }
    proposed = await plan(api, creator, provider, odd)
    assert [change["kind"] for change in proposed["changes"]] == ["add_memory"]
    done = await api.post(f"/api/creator/plan/{proposed['id']}", json={"changes": [0]}, headers=creator)
    assert done.json()["error"]["code"] == "secret"


async def test_a_plan_does_not_overwrite_a_later_change(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    rule = await add_rule(api, creator, "Never use emojis.")
    steps = [{"do": "set_length", "text": "short"}, {"do": "change_rule", "number": 1, "text": "Use emojis."}]
    proposed = await plan(api, creator, provider, {"changes": steps})
    await api.patch(f"/api/creator/rules/{rule['id']}", json={"text": "Never use emojis!"}, headers=creator)
    refused = await api.post(f"/api/creator/plan/{proposed['id']}", json={"changes": [0, 1]}, headers=creator)
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "changed")
    now = await state(api)
    # All of them or none.
    assert now["character"]["length"] == "fitting" and now["rules"][0]["text"] == "Never use emojis!"


async def test_commands_about_memories_leave_no_words_in_the_journal(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    await add_memory(api, "Maxfiy orzuim bor.")
    await settled(api)
    steps = [{"do": "delete_memory", "number": 1}, {"do": "add_memory", "text": "Choy yoqadi."}]
    proposed = await plan(api, creator, provider, {"changes": steps}, "Maxfiy orzum haqidagini oʻchir")
    assert [change["final"] for change in proposed["changes"]] == [True, False]
    done = await api.post(f"/api/creator/plan/{proposed['id']}", json={"changes": [0, 1]}, headers=creator)
    assert done.json() == 2
    assert [memory["text"] for memory in (await overview(api))["memories"]] == ["Choy yoqadi."]
    assert "orzu" not in str(await journal(api))


async def test_a_command_can_make_a_backup(api: Api, creator: dict[str, str], provider: FakeProvider) -> None:
    proposed = await plan(api, creator, provider, {"changes": [{"do": "make_backup"}]})
    await api.post(f"/api/creator/plan/{proposed['id']}", json={"changes": [0]}, headers=creator)
    assert [backup["reason"] for backup in (await api.get("/api/backups")).json()["backups"]] == ["manual"]


async def test_private_memories_are_not_shown_to_another_computer(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    await add_memory(api, "Tashxisim maxfiy.", local_only=True)
    await plan(api, creator, provider, {"changes": [], "cannot": "unclear"})
    assert "Tashxis" not in str(provider.requests)


async def test_a_failing_model_is_reported(api: Api, creator: dict[str, str], provider: FakeProvider) -> None:
    provider.json["_Answer"] = [ProviderError(ErrorCode.NO_BALANCE)]
    reply = await api.post("/api/creator/plan", json={"text": "…", "model": None}, headers=creator)
    assert (reply.status_code, reply.json()["error"]["code"]) == (503, "no_balance")


async def test_stopping_everything_ends_a_command(api: Api, creator: dict[str, str], provider: FakeProvider) -> None:
    provider.json["_Answer"] = [asyncio.Event()]
    waiting = asyncio.create_task(api.post("/api/creator/plan", json={"text": "…", "model": None}, headers=creator))
    await until(lambda: provider.held)
    assert len(provider.asked("_Answer")) == 1
    await api.post("/api/stop")
    async with asyncio.timeout(2):
        reply = await waiting
    assert (reply.status_code, reply.json()["error"]["code"]) == (409, "stopped")
    assert provider.closed_early == 1


# The journal


async def test_changes_can_be_taken_back(api: Api, creator: dict[str, str]) -> None:
    first = await add_rule(api, creator, "One.")
    await add_rule(api, creator, "Two.")

    async def undo_last() -> httpx.Response:
        entry = next(entry for entry in await journal(api) if entry["undoable"])
        return await api.post(f"/api/journal/{entry['id']}/undo", headers=creator)

    path = f"/api/creator/rules/{first['id']}"
    await api.patch(path, json={"enabled": False}, headers=creator)
    await api.delete(path, headers=creator)
    assert (await undo_last()).status_code == 200
    # The deleted rule is back in its place, and still switched off.
    assert [(rule["text"], rule["enabled"]) for rule in (await state(api))["rules"]] == [
        ("One.", False),
        ("Two.", True),
    ]
    # It is still the same rule, so what was done to it before can be taken back as well.
    switched = next(entry for entry in await journal(api) if entry["action"] == "rule_off")
    assert (await api.post(f"/api/journal/{switched['id']}/undo", headers=creator)).status_code == 200
    assert all(rule["enabled"] for rule in (await state(api))["rules"])

    await api.put("/api/creator/character", json={**USUAL, "tone": "warm"}, headers=creator)
    undone = await undo_last()
    assert undone.json()["undone"] and not undone.json()["undoable"]
    assert (await state(api))["character"] == USUAL

    await api.put("/api/memories/policy", json={"learn": "self", "use": False, "lifetime_days": 90}, headers=creator)
    assert (await undo_last()).status_code == 200
    assert (await overview(api))["policy"] == {"learn": "ask", "use": True, "lifetime_days": None}


async def test_only_the_latest_state_can_be_taken_back(api: Api, creator: dict[str, str]) -> None:
    rule = await add_rule(api, creator, "One.")
    path = f"/api/creator/rules/{rule['id']}"
    await api.patch(path, json={"text": "Two."}, headers=creator)
    entry = (await journal(api))[0]
    await api.patch(path, json={"text": "Three."}, headers=creator)
    refused = await api.post(f"/api/journal/{entry['id']}/undo", headers=creator)
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "changed")
    assert (await state(api))["rules"][0]["text"] == "Three."


async def test_the_journal_can_only_grow(api: Api, creator: dict[str, str], settings: Settings) -> None:
    await add_rule(api, creator, "One.")
    with sqlite3.connect(settings.database) as raw:
        for statement in ("DELETE FROM journal", "UPDATE journal SET actor = 'user'"):
            with pytest.raises(sqlite3.Error, match="only grow"):
                raw.execute(statement)
    raw.close()
    assert [entry["action"] for entry in await journal(api)] == ["rule_added", "mode_on"]


async def test_the_journal_comes_in_pages(api: Api, creator: dict[str, str]) -> None:
    for number in range(35):
        for tone in ("warm", "formal"):
            await api.put(
                "/api/creator/character", json={**USUAL, "tone": tone, "address": str(number)}, headers=creator
            )
    first = (await api.get("/api/journal")).json()
    second = (await api.get("/api/journal", params={"after": first["next"]})).json()
    assert (len(first["entries"]), len(second["entries"]), second["next"]) == (60, 11, None)
    ids = [entry["id"] for page in (first, second) for entry in page["entries"]]
    assert len(set(ids)) == 71


async def test_what_was_chosen_survives_a_restart(start: Callable[[], Awaitable[Api]]) -> None:
    api = await start()
    creator = await turn_on(api)
    await add_rule(api, creator, "One.")
    await api.put("/api/creator/character", json={**USUAL, "tone": "warm"}, headers=creator)
    api = await start()
    now = await state(api, creator)
    assert (now["until"], now["character"]["tone"], len(now["rules"])) == (None, "warm", 1)
