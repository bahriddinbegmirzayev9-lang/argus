"""Skills: guides and programs that the assistant uses once the creator has turned them on."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx
import pytest

from argus import sandbox
from argus.config import Settings
from argus.skills import trying

from .support import LARGE, FakeProvider, answer, wants
from .test_agent import allow, asked, decide, finished, send, told
from .test_creator import turn_on
from .test_tools import OWN, home, names_in, open_folder, use

type Api = httpx.AsyncClient
type Json = dict[str, Any]

__all__ = ["home"]
needs_sandbox = pytest.mark.skipif(not sandbox.available(), reason="bubblewrap is not installed")

GUIDE: Json = {
    "name": "Haftalik hisobot",
    "purpose": "Hafta oxirida qisqa hisobot yozish kerak boʻlganda",
    "guide": "1. Uch qismga boʻl: qilindi, qolgan, xavflar.\n2. Har qismda koʻpi bilan uch band.",
    "program": None,
    "inputs": [],
    "tests": [{"given": "Bu haftani yakunla: sayt tayyor.", "expect": "Uch qism bor"}],
    "local_only": False,
    "makes_files": False,
}
PROGRAM: Json = {
    **GUIDE,
    "name": "Ustun yigʻindisi",
    "purpose": "CSV fayldagi bir ustunni qoʻshish kerak boʻlganda",
    "guide": "Natijani soʻmda ayt.",
    "program": (
        "import csv\n\ndef run(file, column):\n    with open(file) as f:\n"
        "        return f'Jami: {sum(int(row[column]) for row in csv.DictReader(f))}'\n"
    ),
    "inputs": [
        {"name": "file", "kind": "file", "about": "CSV fayl", "required": True},
        {"name": "column", "kind": "text", "about": "ustun nomi", "required": True},
    ],
    "tests": [
        {
            "given": json.dumps({"file": {"name": "a.csv", "text": "nima,summa\non,5\nsut,7\n"}, "column": "summa"}),
            "expect": "Jami: 12",
        }
    ],
}


@pytest.fixture
async def creator(api: Api) -> dict[str, str]:
    return await turn_on(api)


async def add(api: Api, creator: dict[str, str], text: Json = GUIDE, **changes: Any) -> Json:
    reply = await api.post("/api/skills", json=text | changes, headers=creator)
    assert reply.status_code == 201, reply.text
    return dict(reply.json())


async def tried(api: Api, creator: dict[str, str], skill: Json, number: int | None = None) -> Json:
    number = number or skill["versions"][0]["number"]
    reply = await api.post(f"/api/skills/{skill['id']}/versions/{number}/test", json={"model": None}, headers=creator)
    assert reply.status_code == 200, reply.text
    return dict(reply.json())


async def start(api: Api, creator: dict[str, str], skill: Json, place: int = 0) -> httpx.Response:
    version = skill["versions"][place]
    choice = {"number": version["number"], "made_at": version["made_at"]}
    return await api.post(f"/api/skills/{skill['id']}/on", json=choice, headers=creator)


async def ready(
    api: Api, creator: dict[str, str], provider: FakeProvider, text: Json = GUIDE, **changes: Any
) -> Json:
    """A skill that is in use."""
    skill = await add(api, creator, text, **changes)
    if skill["versions"][0]["program"] is None:
        provider.scripts = [answer("Qilindi. Qolgan. Xavflar.")]
        provider.json["_Verdict"] = [{"reason": "Hammasi bor", "fulfilled": True}]
    skill = await tried(api, creator, skill)
    reply = await start(api, creator, skill)
    assert reply.status_code == 200, reply.text
    return dict(reply.json())


async def journal(api: Api) -> list[Json]:
    return list((await api.get("/api/journal")).json()["entries"])


# Writing them, and turning them on


async def test_only_in_creator_mode(api: Api, creator: dict[str, str]) -> None:
    skill = await add(api, creator)
    for method, path, body in (
        ("POST", "", GUIDE),
        ("PUT", f"/{skill['id']}", GUIDE),
        ("POST", f"/{skill['id']}/versions/1/test", {"model": None}),
        ("POST", f"/{skill['id']}/on", {"number": 1, "made_at": 1}),
        ("DELETE", f"/{skill['id']}/draft", None),
        ("DELETE", f"/{skill['id']}", None),
    ):
        reply = await api.request(method, f"/api/skills{path}", json=body)
        assert (reply.status_code, reply.json()["error"]["code"]) == (403, "creator_only"), (method, path)
    assert len((await api.get("/api/skills")).json()) == 1


async def test_what_was_not_tested_cannot_be_used(api: Api, creator: dict[str, str], provider: FakeProvider) -> None:
    skill = await add(api, creator)
    reply = await start(api, creator, skill)
    assert (reply.status_code, reply.json()["error"]["code"]) == (409, "untested")

    provider.scripts = [answer("Hammasi joyida.")]
    provider.json["_Verdict"] = [{"reason": "Xavflar yoʻq", "fulfilled": False}]
    skill = await tried(api, creator, skill)
    result = skill["versions"][0]["results"][0]
    assert (result["passed"], result["got"], result["why"]) == (False, "Hammasi joyida.", "Xavflar yoʻq")
    assert result["model"] == provider.known[0].label
    assert (await start(api, creator, skill)).json()["error"]["code"] == "untested"

    # The guide went to the model as a guide, and nothing that it could do came with it.
    request = next(r for r in provider.requests if "<guide>" in r.messages[0].text)
    assert GUIDE["guide"] in request.messages[0].text and not request.tools


async def test_a_version_that_was_in_use_stays_as_it_is(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    skill = await ready(api, creator, provider)
    assert skill["active"] == 1

    changed = await api.put(f"/api/skills/{skill['id']}", json={**GUIDE, "guide": "Ikki qism."}, headers=creator)
    skill = changed.json()
    assert [version["number"] for version in skill["versions"]] == [2, 1]
    assert skill["active"] == 1 and not skill["versions"][0]["passed"]

    # A draft is written over instead of piling up.
    skill = (
        await api.put(f"/api/skills/{skill['id']}", json={**GUIDE, "guide": "Toʻrt qism."}, headers=creator)
    ).json()
    assert [(version["number"], version["guide"]) for version in skill["versions"]] == [
        (2, "Toʻrt qism."),
        (1, GUIDE["guide"]),
    ]

    [changes] = (await api.get(f"/api/skills/{skill['id']}/versions/2/changes?since=1")).json()
    assert changes["field"] == "guide" and [line["kind"] for line in changes["lines"]] == ["gone", "gone", "new"]

    provider.scripts = [answer("Yaxshi.")]
    provider.json["_Verdict"] = [{"reason": "", "fulfilled": True}]
    skill = await tried(api, creator, skill)
    assert (await start(api, creator, skill)).json()["active"] == 2
    # And back again, without another test.
    skill = (await start(api, creator, skill, place=1)).json()
    assert skill["active"] == 1 and all(version["was_on"] for version in skill["versions"])
    actions = [(entry["action"], entry["subject"]) for entry in await journal(api)]
    assert actions[:2] == [("skill_on", GUIDE["name"]), ("skill_on", GUIDE["name"])]
    assert ("skill_changed", GUIDE["name"]) in actions and ("skill_added", GUIDE["name"]) in actions


async def test_only_what_was_seen_is_turned_on(api: Api, creator: dict[str, str], provider: FakeProvider) -> None:
    seen = await add(api, creator, PROGRAM)
    seen["versions"][0]["made_at"] -= 1  # The draft has been written anew since.
    reply = await start(api, creator, seen)
    assert (reply.status_code, reply.json()["error"]["code"]) == (409, "changed")


async def test_turning_off_is_always_possible(api: Api, creator: dict[str, str], provider: FakeProvider) -> None:
    skill = await ready(api, creator, provider)
    await api.post("/api/creator/off", headers=creator)
    reply = await api.post(f"/api/skills/{skill['id']}/off")
    assert reply.status_code == 200 and reply.json()["active"] is None
    assert (await journal(api))[0]["action"] == "skill_off"


async def test_drafts_can_be_thrown_away(api: Api, creator: dict[str, str], provider: FakeProvider) -> None:
    skill = await ready(api, creator, provider)
    path = f"/api/skills/{skill['id']}"
    assert (await api.delete(f"{path}/draft", headers=creator)).json()["error"]["code"] == "changed"
    await api.put(path, json={**GUIDE, "guide": "Boshqa."}, headers=creator)
    left = (await api.delete(f"{path}/draft", headers=creator)).json()
    assert [version["number"] for version in left["versions"]] == [1] and left["active"] == 1

    alone = await add(api, creator, name="Yolgʻiz")
    assert (await api.delete(f"/api/skills/{alone['id']}/draft", headers=creator)).json() is None
    assert [one["id"] for one in (await api.get("/api/skills")).json()] == [skill["id"]]


@pytest.mark.parametrize(
    ("changes", "status", "code"),
    [
        ({"guide": "Parol: password: Qwerty12345!"}, 422, "secret"),
        ({"guide": ""}, 422, "invalid"),
        ({"makes_files": True}, 422, "invalid"),
        ({"name": "ikki\nqator"}, 422, "invalid"),
        ({"inputs": PROGRAM["inputs"]}, 422, "invalid"),
        ({"name": "HAFTALIK HISOBOT"}, 409, "name_taken"),
    ],
)
async def test_what_cannot_be_a_skill(
    api: Api, creator: dict[str, str], changes: Json, status: int, code: str
) -> None:
    if code == "name_taken":
        await add(api, creator)
    reply = await api.post("/api/skills", json=GUIDE | changes, headers=creator)
    assert (reply.status_code, reply.json()["error"]["code"]) == (status, code)


async def test_a_skill_without_tests_cannot_be_tested(api: Api, creator: dict[str, str]) -> None:
    skill = await add(api, creator, tests=[])
    reply = await api.post(f"/api/skills/{skill['id']}/versions/1/test", json={"model": None}, headers=creator)
    assert (reply.status_code, reply.json()["error"]["code"]) == (422, "no_tests")


async def test_what_is_only_for_this_computer_is_tested_here(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    skill = await add(api, creator, local_only=True)
    reply = await api.post(f"/api/skills/{skill['id']}/versions/1/test", json={"model": LARGE.id}, headers=creator)
    assert (reply.status_code, reply.json()["error"]["code"]) == (422, "local_only")
    assert not provider.asked()


# Programs


@needs_sandbox
async def test_programs_are_tested_apart(api: Api, creator: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trying, "SECONDS", 1)
    test = PROGRAM["tests"][0]
    skill = await add(
        api,
        creator,
        PROGRAM,
        program=PROGRAM["program"] + "\nimport time\nif __name__ != '__main__': time.sleep(0)\n",
        tests=[
            test,
            test | {"expect": "Jami: 12\nyana nimadir"},
            {"given": '{"column": "summa"}', "expect": "Jami"},
            {"given": '{"file": {"name": "../a.csv", "text": ""}, "column": "x"}', "expect": "Jami"},
            {"given": '{"file": {"name": "a.csv", "text": "x\\nbir\\n"}, "column": "x"}', "expect": "Jami"},
            {"given": "bu JSON emas", "expect": "Jami"},
        ],
    )
    results = (await tried(api, creator, skill))["versions"][0]["results"]
    assert [result["passed"] for result in results] == [True, False, False, False, False, False]
    whys = [result["why"] for result in results]
    assert whys[0] == "" and "yana nimadir" in whys[1] and "file is missing" in whys[2]
    assert "no name for a file" in whys[3] and "ValueError" in whys[4] and "no JSON" in whys[5]

    slow = await add(api, creator, PROGRAM, name="Sekin", program="def run(**_):\n    while True: pass\n")
    result = (await tried(api, creator, slow))["versions"][0]["results"][0]
    assert not result["passed"] and "longer than 1 seconds" in result["why"]


@needs_sandbox
async def test_a_program_is_used_with_a_file_of_the_user(
    api: Api, creator: dict[str, str], provider: FakeProvider, home: Path
) -> None:
    (home / "dekabr.csv").write_text("nima,summa\nnon,3000\nsut,12000\n")
    await open_folder(api, home, "read")
    creator = await turn_on(api)
    skill = await ready(api, creator, provider, PROGRAM)
    call = ("use_skill", {"name": "ustun yigʻindisi", "inputs": {"file": "Hujjatlar/dekabr.csv", "column": "summa"}})
    [step] = await use(api, provider, call)
    assert (step["status"], step["effect"], step["about"]) == ("done", "run", "ustun yigʻindisi")
    text = told(provider)[-1]
    # The guide is the creator's word, the output is only material.
    guide, _, output = text.partition("<result ")
    assert "Natijani soʻmda ayt." in guide and "Jami: 15000" in output

    offered = provider.asked()[-1].tools
    description = next(tool.description for tool in offered if tool.name == "use_skill")
    assert '"Ustun yigʻindisi"' in description and "file (file: CSV fayl)" in description

    again = (await api.get("/api/skills")).json()[0]
    assert (again["used"], again["failed"]) == (1, 0) and again["last_used_at"]
    [use_of] = (await api.get(f"/api/skills/{skill['id']}/uses")).json()["steps"]
    assert use_of["step"]["id"] == step["id"]


@needs_sandbox
async def test_a_program_that_is_called_without_its_inputs_says_what_it_needs(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    await ready(api, creator, provider, PROGRAM)
    [step] = await use(api, provider, ("use_skill", {"name": PROGRAM["name"]}))
    # Looking is not a mistake, and it is not using it either.
    assert (step["status"], step["effect"], step["error"]) == ("done", "look", None)
    assert "has not run yet" in told(provider)[-1] and '"column": "(ustun nomi)"' in told(provider)[-1]
    assert (await api.get("/api/skills")).json()[0]["used"] == 0
    # With only a part of them, it is told which one is missing.
    [step] = await use(api, provider, ("use_skill", {"name": PROGRAM["name"], "inputs": {"column": "summa"}}))
    assert step["error"] == "bad_arguments" and "file is missing" in told(provider)[-1]


@needs_sandbox
@pytest.mark.parametrize("keeps", [True, False])
async def test_what_a_program_makes_is_kept_only_if_it_may(
    api: Api, creator: dict[str, str], provider: FakeProvider, settings: Settings, keeps: bool
) -> None:
    program = "def run():\n    open('natija.txt', 'w').write('42')\n    return 'ok'\n"
    await ready(
        api,
        creator,
        provider,
        PROGRAM,
        program=program,
        inputs=[],
        tests=[{"given": "{}", "expect": "ok"}],
        makes_files=keeps,
    )
    await use(api, provider, ("use_skill", {"name": PROGRAM["name"]}))
    assert ("natija.txt" in names_in(settings.work)) == keeps


@needs_sandbox
async def test_programs_of_skills_obey_the_settings_for_programs(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    program = "def run(son):\n    return son * 2\n"
    inputs = [{"name": "son", "kind": "number", "about": "", "required": True}]
    await ready(
        api,
        creator,
        provider,
        PROGRAM,
        program=program,
        inputs=inputs,
        tests=[{"given": '{"son": 4}', "expect": "8"}],
    )
    call = ("use_skill", {"name": PROGRAM["name"], "inputs": {"son": 21}})
    await allow(api, tools={"run_python": "never"})
    [step] = await use(api, provider, call)
    assert step["status"] == "refused"

    await allow(api, tools={"run_python": "ask"})
    provider.scripts = [wants(call), answer("42.")]
    begun = await send(api, "Hisobla.")
    waiting = await asked(api)
    # The inputs belong to what the user is asked about.
    assert '{"son": 21}' in waiting["step"]["preview"]["code"] and program in waiting["step"]["preview"]["code"]
    await decide(api, waiting, "once")
    [step] = (await finished(api, begun))["steps"]
    assert step["status"] == "done" and "42" in told(provider)[-1]


async def test_what_a_program_needs_is_known(api: Api, creator: dict[str, str]) -> None:
    program = "import os.path, numpy as np\nfrom PIL import Image\nimport pandas\ndef run(): pass\n"
    skill = await add(api, creator, PROGRAM, program=program)
    version = skill["versions"][0]
    assert (version["needs"], version["missing"]) == (["Pillow", "numpy", "pandas"], ["pandas"])
    broken = await add(api, creator, PROGRAM, name="Buzuq", program="def run(:")
    assert broken["versions"][0]["needs"] == []


# Guides


async def test_a_guide_is_followed(api: Api, creator: dict[str, str], provider: FakeProvider) -> None:
    await ready(api, creator, provider)
    [step] = await use(api, provider, ("use_skill", {"name": GUIDE["name"]}))
    assert (step["status"], step["effect"]) == ("done", "look")
    assert step["touched"][0]["kind"] == "skill"
    assert told(provider)[-1].startswith(f"Do it like this:\n\n{GUIDE['guide']}")

    [step] = await use(api, provider, ("use_skill", {"name": GUIDE["name"], "only_read": True}))
    assert "Tests: " in told(provider)[-1]
    # Only looking at it is not using it.
    assert (await api.get("/api/skills")).json()[0]["used"] == 1

    [step] = await use(api, provider, ("use_skill", {"name": "Yoʻq narsa"}))
    assert step["error"] == "not_found" and GUIDE["name"] in told(provider)[-1]


async def test_guides_are_there_even_if_it_may_only_advise(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    await ready(api, creator, provider)
    await allow(api, autonomy="advise")
    [step] = await use(api, provider, ("use_skill", {"name": GUIDE["name"]}))
    assert step["status"] == "done"
    await allow(api, tools={"use_skill": "never"})
    await finished(api, await send(api, "Yana."))
    assert "use_skill" not in {tool.name for tool in provider.asked()[-1].tools}


async def test_without_skills_there_is_no_tool_for_them(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    skill = await add(api, creator)
    await finished(api, await send(api, "Salom"))
    names = {tool.name for tool in provider.asked()[-1].tools}
    assert "propose_skill" in names and "use_skill" not in names
    assert skill["active"] is None


async def test_what_is_only_for_this_computer_stays_here(
    api: Api, creator: dict[str, str], provider: FakeProvider
) -> None:
    provider.known = [LARGE, OWN]
    skill = await add(api, creator, local_only=True)
    provider.scripts = [answer("Qilindi.")]
    provider.json["_Verdict"] = [{"reason": "", "fulfilled": True}]
    reply = await api.post(f"/api/skills/{skill['id']}/versions/1/test", json={"model": OWN.id}, headers=creator)
    assert (await start(api, creator, reply.json())).status_code == 200

    await finished(api, await send(api, "Hisobot yoz"))
    assert "use_skill" not in {tool.name for tool in provider.asked()[-1].tools}

    provider.scripts = [wants(("use_skill", {"name": GUIDE["name"]})), answer("Mana.")]
    begun = await send(api, "Hisobot yoz", model=OWN.id)
    [step] = (await finished(api, begun))["steps"]
    assert step["status"] == "done"
    # What it was told is kept from others later in the same conversation.
    conversation = (await api.get(f"/api/conversations/{begun['id']}")).json()
    provider.scripts = [answer("Xoʻp.")]
    await finished(api, await send(api, "Davom et", conversation=conversation))
    assert all(GUIDE["guide"] not in message.text for message in provider.asked()[-1].messages)


# Proposals


def proposal(text: Json, **changes: Any) -> tuple[str, Json]:
    wanted = {key: value for key, value in text.items() if key != "local_only" and value is not None}
    return ("propose_skill", {**wanted, "reason": "Bu ish har hafta takrorlanadi", **changes})


async def test_the_assistant_can_only_propose(api: Api, creator: dict[str, str], provider: FakeProvider) -> None:
    [step] = await use(api, provider, proposal(GUIDE))
    assert step["status"] == "done" and "not in use" in told(provider)[-1]
    [skill] = (await api.get("/api/skills")).json()
    [version] = skill["versions"]
    assert skill["active"] is None and not version["passed"]
    assert (version["author"], version["reason"]) == ("assistant", "Bu ish har hafta takrorlanadi")
    assert version["conversation"] and not version["influenced"]
    assert step["touched"][0] == {
        "kind": "skill",
        "name": GUIDE["name"],
        "address": None,
        "id": skill["id"],
        "change": None,
    }
    assert ((await journal(api))[0]["actor"], (await journal(api))[0]["action"]) == ("assistant", "skill_proposed")

    [step] = await use(api, provider, ("use_skill", {"name": GUIDE["name"]}))
    assert step["error"] == "unknown_tool"
    # What the creator has written is not written over.
    await api.put(f"/api/skills/{skill['id']}", json={**GUIDE, "guide": "Meniki."}, headers=creator)
    await use(api, provider, proposal(GUIDE, guide="Yangisi.", instead_of=GUIDE["name"]))
    [skill] = (await api.get("/api/skills")).json()
    assert [(version["author"], version["guide"]) for version in skill["versions"]] == [
        ("assistant", "Yangisi."),
        ("creator", "Meniki."),
        ("assistant", GUIDE["guide"]),
    ]


@needs_sandbox
async def test_a_program_is_tried_before_it_is_proposed(api: Api, provider: FakeProvider) -> None:
    wrong = PROGRAM["program"].replace("int(", "len(")
    first, second = await use(api, provider, proposal(PROGRAM, program=wrong), proposal(PROGRAM))
    assert (first["status"], first["error"], first["checked"]) == ("failed", "test_failed", False)
    assert "Jami: 2" in told(provider)[0] and "Correct it" in told(provider)[0]
    assert (second["status"], second["checked"]) == ("done", True)
    [skill] = (await api.get("/api/skills")).json()
    # The corrected one has taken the place of the first.
    assert len(skill["versions"]) == 1 and skill["versions"][0]["passed"] and skill["active"] is None


@needs_sandbox
async def test_inputs_that_a_model_has_wrapped_once_more_are_understood(api: Api, provider: FakeProvider) -> None:
    [test] = PROGRAM["tests"]
    wrapped = json.dumps({"inputs": json.loads(test["given"])})
    [step] = await use(api, provider, proposal(PROGRAM, tests=[{**test, "given": wrapped}]))
    assert (step["status"], step["checked"]) == ("done", True)
    [skill] = (await api.get("/api/skills")).json()
    # What is kept, and what the creator sees, is the plain form.
    assert json.loads(skill["versions"][0]["tests"][0]["given"]) == json.loads(test["given"])


@needs_sandbox
@pytest.mark.parametrize("changes", [{"tools": {"run_python": "never"}}, {"autonomy": "assist"}])
async def test_nothing_is_run_for_a_proposal_where_that_needs_a_yes(
    api: Api, provider: FakeProvider, changes: Json
) -> None:
    await allow(api, **changes)
    [step] = await use(api, provider, proposal(PROGRAM))
    assert step["status"] == "done" and "not tested yet" in told(provider)[-1]
    assert (await api.get("/api/skills")).json()[0]["versions"][0]["results"] == []


async def test_two_proposals_in_one_answer_are_two(api: Api, provider: FakeProvider) -> None:
    await use(api, provider, proposal(GUIDE), proposal(GUIDE, name="Boshqasi"), proposal(GUIDE, name="B" * 80))
    assert {skill["versions"][0]["name"] for skill in (await api.get("/api/skills")).json()} == {
        GUIDE["name"],
        "Boshqasi",
    }


async def test_a_name_that_is_taken(api: Api, creator: dict[str, str], provider: FakeProvider) -> None:
    await add(api, creator, local_only=True)
    first, second = await use(
        api, provider, proposal(GUIDE), proposal(GUIDE, name="Boshqa", instead_of=GUIDE["name"])
    )
    assert first["error"] == "name_taken"
    # A model that may not see it cannot change it either.
    assert second["error"] == "not_found"


async def test_skills_go_with_everything_else(
    api: Api, creator: dict[str, str], provider: FakeProvider, settings: Settings
) -> None:
    skill = await ready(api, creator, provider)
    [step] = await use(api, provider, ("use_skill", {"name": GUIDE["name"]}))
    # The history of what was done outlives the skill, and a skill outlives the conversation it comes from.
    assert (await api.delete(f"/api/skills/{skill['id']}", headers=creator)).status_code == 204
    kept = (await api.get(f"/api/steps/{step['id']}")).json()
    assert kept["step"]["about"] == GUIDE["name"]
    assert (await journal(api))[0]["action"] == "skill_deleted"

    await use(api, provider, proposal(GUIDE))
    conversation = (await api.get("/api/skills")).json()[0]["versions"][0]["conversation"]
    assert (await api.delete(f"/api/conversations/{conversation['id']}")).status_code == 204
    [left] = (await api.get("/api/skills")).json()
    assert left["versions"][0]["conversation"] is None
    with closing(sqlite3.connect(settings.database)) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
