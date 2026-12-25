"""What keeps going wrong is noticed, a model proposes a change, and the creator decides."""

import json
from typing import Any

import httpx
import pytest

from argus.config import Settings
from argus.errors import ErrorCode, ProviderError
from argus.providers.base import Model

from .support import LARGE, FakeProvider, answer, wants
from .test_agent import asked, decide, finished, send
from .test_creator import turn_on
from .test_skills import PROGRAM, home, needs_sandbox, ready
from .test_tools import open_folder

type Api = httpx.AsyncClient
type Json = dict[str, Any]

__all__ = ["home"]
RULE = {"kind": "rule", "text": "Look for a file before you read it.", "reason": "It guessed the names."}


@pytest.fixture
async def creator(api: Api) -> dict[str, str]:
    return await turn_on(api)


async def fail(api: Api, provider: FakeProvider, name: str = "yoq.txt", tries: int = 1) -> None:
    """An answer in which a file is read that is not there."""
    provider.scripts = [*(wants(("read_file", {"path": f"work/{name}"})) for _ in range(tries)), answer("Topilmadi.")]
    await finished(api, await send(api, f"{name} ni oʻqi", model=LARGE.id))


async def overview(api: Api) -> Json:
    return dict((await api.get("/api/proposals")).json())


async def propose(api: Api, provider: FakeProvider, idea: object, observation: str, model: str = LARGE.id) -> Json:
    provider.json["_Idea"] = [idea]
    body = {"observation": observation, "model": model, "language": "uz"}
    reply = await api.post("/api/proposals", json=body)
    assert reply.status_code == 200, reply.text
    return dict(reply.json())


async def test_what_happens_once_or_twice_is_not_worth_a_thought(api: Api, provider: FakeProvider) -> None:
    await fail(api, provider, tries=2)
    await fail(api, provider)
    assert (await overview(api))["observations"] == []
    await fail(api, provider, "boshqa.txt")
    (seen,) = (await overview(api))["observations"]
    assert (seen["kind"], seen["tool"], seen["error"], seen["times"]) == ("failed", "read_file", "not_found", 3)
    assert [case["about"] for case in seen["cases"]] == ["work/boshqa.txt", "work/yoq.txt", "work/yoq.txt"]
    assert seen["cases"][0]["conversation"]["id"]


async def test_a_rule_is_proposed_and_accepted(api: Api, provider: FakeProvider, creator: dict[str, str]) -> None:
    for name in ("a.txt", "b.txt", "c.txt"):
        await fail(api, provider, name)
    made = await propose(api, provider, RULE, "failed:read_file:not_found")
    assert (made["kind"], made["text"], made["reason"]) == ("rule", RULE["text"], RULE["reason"])
    (request,) = provider.asked("_Idea")
    told = request.messages[-1].text
    assert "read_file" in told and "c.txt" in told and "in Uzbek" in told
    now = await overview(api)
    # It is not noticed again before it has happened that often again.
    assert now["observations"] == [] and now["proposals"] == [made]
    # What was said in conversations is not copied: they can be deleted.
    assert made["observation"]["cases"] == [] and made["observation"]["times"] == 3
    path = f"/api/proposals/{made['id']}/accept"
    wanted = {"text": "Always look for a file before you read it."}
    assert (await api.post(path, json=wanted)).json()["error"]["code"] == ErrorCode.CREATOR_ONLY
    assert (await api.get("/api/creator")).json()["rules"] == []
    reply = await api.post(path, json=wanted, headers=creator)
    assert reply.status_code == 200, reply.text
    assert [rule["text"] for rule in (await api.get("/api/creator")).json()["rules"]] == [wanted["text"]]
    assert (await overview(api))["proposals"] == []
    assert (await api.post(path, json=wanted, headers=creator)).status_code == 404
    entries = (await api.get("/api/journal")).json()["entries"]
    assert [entry["action"] for entry in entries[:3]] == ["proposal_accepted", "rule_added", "proposal_made"]
    assert [entry["actor"] for entry in entries[:3]] == ["creator", "creator", "assistant"]
    # And it can be taken back like any other.
    undone = await api.post(f"/api/journal/{entries[1]['id']}/undo", headers=creator)
    assert undone.status_code == 200 and (await api.get("/api/creator")).json()["rules"] == []


async def test_declining_and_leaving_it(api: Api, provider: FakeProvider) -> None:
    for _ in range(3):
        await fail(api, provider)
    made = await propose(api, provider, RULE, "failed:read_file:not_found")
    assert (await api.post(f"/api/proposals/{made['id']}/decline")).status_code == 204
    assert await overview(api) == {"observations": [], "proposals": []}
    for _ in range(3):
        await fail(api, provider)
    assert len((await overview(api))["observations"]) == 1
    body = {"observation": "failed:read_file:not_found"}
    assert (await api.post("/api/proposals/settle", json=body)).status_code == 204
    assert await overview(api) == {"observations": [], "proposals": []}
    assert (await api.post("/api/proposals/settle", json=body)).status_code == 404
    entries = (await api.get("/api/journal")).json()["entries"]
    assert [entry["action"] for entry in entries] == ["proposal_declined", "proposal_made"]
    assert RULE["text"] not in json.dumps(entries)


@pytest.mark.parametrize(
    "idea",
    [
        {"kind": "nothing", "text": "", "reason": "The site was down."},
        {"kind": "rule", "text": "NEVER read files.", "reason": "Because."},
        {"kind": "rule", "text": "Use sk-1234567890abcdef1234567890abcdef.", "reason": "Because."},
        {"kind": "code", "text": " ", "reason": "Because."},
    ],
)
async def test_nothing_to_change(
    api: Api, provider: FakeProvider, creator: dict[str, str], idea: dict[str, str]
) -> None:
    """The model sees nothing, repeats a rule, or its idea cannot be used."""
    await api.post("/api/creator/rules", json={"text": "Never read files."}, headers=creator)
    for _ in range(3):
        await fail(api, provider)
    made = await propose(api, provider, idea, "failed:read_file:not_found")
    assert (made["kind"], made["text"], made["reason"]) == ("nothing", "", idea["reason"])
    assert await overview(api) == {"observations": [], "proposals": []}


async def test_a_model_that_fails_settles_nothing(api: Api, provider: FakeProvider) -> None:
    for _ in range(3):
        await fail(api, provider)
    provider.json["_Idea"] = [ProviderError(ErrorCode.OVERLOADED)]
    body = {"observation": "failed:read_file:not_found", "model": LARGE.id, "language": "en"}
    assert (await api.post("/api/proposals", json=body)).status_code == 503
    assert len((await overview(api))["observations"]) == 1
    assert (await api.post("/api/proposals", json=body | {"observation": "failed:clock"})).status_code == 404


async def test_the_user_says_no(api: Api, provider: FakeProvider, home: Any) -> None:
    await open_folder(api, home, "change")
    for _ in range(3):
        provider.scripts = [wants(("delete_files", {"paths": ["Hujjatlar/reja.txt"]})), answer("Xoʻp.")]
        run = await send(api, "Tozala", model=LARGE.id)
        await decide(api, await asked(api), "no", "Buni keyin oʻzim qilaman")
        await finished(api, run)
    (seen,) = (await overview(api))["observations"]
    assert (seen["id"], seen["kind"], seen["error"], seen["times"]) == ("refused:delete_files", "refused", None, 3)
    await propose(api, provider, RULE, seen["id"])
    assert "Buni keyin oʻzim qilaman" in provider.asked("_Idea")[0].messages[-1].text


async def test_private_examples_stay_on_this_computer(api: Api, provider: FakeProvider, home: Any) -> None:
    """Which model is asked decides what it is told."""
    home_model = Model("fake", "home", "Home", context=200_000, max_output=8000, tools=True, local=True)
    provider.known.append(home_model)
    await open_folder(api, home, "read", local_only=True)
    for _ in range(3):
        provider.scripts = [
            wants(("read_file", {"path": "Hujjatlar/reja.txt"})),
            wants(("read_file", {"path": "Hujjatlar/sir.txt"})),
            answer("Yoʻq."),
        ]
        await finished(api, await send(api, "Oʻqi", model=home_model.id))
    await propose(api, provider, {**RULE, "kind": "nothing"}, "failed:read_file:not_found")
    told = provider.asked("_Idea")[-1].messages[-1].text
    assert "sir.txt" not in told and "are private" in told and "In 3 answers" in told


@needs_sandbox
async def test_a_skill_that_fails(
    api: Api, provider: FakeProvider, creator: dict[str, str], settings: Settings
) -> None:
    skill = await ready(api, creator, provider, PROGRAM)
    (settings.work / "matn.csv").write_text("nima,summa\non,besh\n")
    for _ in range(2):
        call = {"name": PROGRAM["name"], "inputs": {"file": "work/matn.csv", "column": "summa"}}
        provider.scripts = [wants(("use_skill", call)), answer("Boʻlmadi.")]
        await finished(api, await send(api, "Qoʻsh", model=LARGE.id))
    (seen,) = (await overview(api))["observations"]
    assert (seen["kind"], seen["skill"], seen["skill_id"]) == ("skill", PROGRAM["name"], skill["id"])


async def test_claims_about_files_that_are_not_there(api: Api, provider: FakeProvider) -> None:
    for _ in range(3):
        provider.scripts = [answer("work/hisobot.md ga yozdim."), answer("work/hisobot.md joyida.")]
        await finished(api, await send(api, "work/hisobot.md ga yoz.", model=LARGE.id))
    (seen,) = (await overview(api))["observations"]
    assert (seen["id"], seen["tool"], seen["times"]) == ("absent", None, 3)
    assert seen["cases"][0]["about"] == "work/hisobot.md"
