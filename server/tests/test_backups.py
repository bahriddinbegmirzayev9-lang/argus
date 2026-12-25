"""Backups, going back to one, and taking everything out as files."""

import io
import json
import os
import stat
import time
import zipfile
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest

from argus import backups as module
from argus.config import Settings
from argus.db import Database

from .support import SEEING, FakeProvider, answer, wants
from .test_conversations import finished, send
from .test_creator import add_rule, journal, state, turn_on
from .test_files import picture
from .test_library import add as add_source
from .test_memory import add as add_memory
from .test_memory import overview
from .test_tools import open_folder

type Api = httpx.AsyncClient


async def back_up(api: Api) -> dict[str, Any]:
    reply = await api.post("/api/backups")
    assert reply.status_code == 201, reply.text
    return dict(reply.json())


async def backups(api: Api) -> list[dict[str, Any]]:
    return list((await api.get("/api/backups")).json()["backups"])


async def test_a_backup_brings_everything_back(api: Api, provider: FakeProvider, settings: Settings) -> None:
    provider.known = [SEEING]
    file = (await api.post("/api/files", content=picture("PNG"), headers={"x-file-name": "a.png"})).json()
    begun = await finished(api, await send(api, "What is this?", attachments=[file["id"]]))
    await add_memory(api, "Osh yoqadi.")
    source = await add_source(api)
    creator = await turn_on(api)
    await add_rule(api, creator, "One.")
    made = await back_up(api)
    assert (made["reason"], made["conversations"], made["memories"], made["sources"]) == ("manual", 1, 1, 1)

    await api.delete(f"/api/conversations/{begun['id']}")
    await api.delete("/api/memories")
    await api.delete(f"/api/sources/{source['id']}")
    await add_rule(api, creator, "Two.")
    assert (await api.get(f"/api/files/{file['id']}")).status_code == 404

    restored = await api.post(f"/api/backups/{made['id']}/restore", headers=creator)
    assert restored.status_code == 204, restored.text
    back = (await api.get(f"/api/conversations/{begun['id']}")).json()
    assert [message["content"] for message in back["messages"]] == ["What is this?", "Hello!"]
    assert (await api.get(f"/api/files/{file['id']}")).content.startswith(b"\x89PNG")
    assert [memory["text"] for memory in (await overview(api))["memories"]] == ["Osh yoqadi."]
    assert [rule["text"] for rule in (await state(api))["rules"]] == ["One."]
    assert len((await api.get("/api/search", params={"q": "what"})).json()) == 1
    assert "4 500 000" in (await api.get(f"/api/sources/{source['id']}")).json()["passages"][0]["text"]
    assert "4 500 000" in (await api.get(f"/api/sources/{source['id']}/original")).text
    # The queue works again afterwards.
    assert (await add_source(api, "b.txt", "Boshqa matn"))["passages"] == 1

    # The journal does not go back: it says what happened after the backup too.
    actions = [entry["action"] for entry in await journal(api)]
    assert actions[:4] == ["source_added", "backup_restored", "rule_added", "source_deleted"]
    assert actions[4:6] == ["memories_deleted", "backup_made"]
    # What was there before is kept, and can be brought back as well.
    before = next(backup for backup in await backups(api) if backup["reason"] == "restore")
    assert (before["conversations"], before["memories"]) == (0, 0)
    # Creator Mode is over, because the rules are other ones now.
    refused = await api.post(f"/api/backups/{before['id']}/restore", headers=creator)
    assert refused.json()["error"]["code"] == "creator_only"
    await api.post(f"/api/backups/{before['id']}/restore", headers=await turn_on(api))
    assert [rule["text"] for rule in (await state(api))["rules"]] == ["One.", "Two."]


async def test_an_old_backup_is_no_way_around_a_passphrase(api: Api) -> None:
    creator = await turn_on(api)
    made = await back_up(api)
    await api.put("/api/creator/passphrase", json={"passphrase": "qizil olma 42"}, headers=creator)
    await api.post(f"/api/backups/{made['id']}/restore", headers=creator)
    assert (await state(api))["locked"]
    refused = await api.post("/api/creator/on", json={"passphrase": None})
    assert refused.json()["error"]["code"] == "wrong_passphrase"


async def test_a_damaged_backup_changes_nothing(api: Api, settings: Settings) -> None:
    await add_memory(api, "Osh yoqadi.")
    creator = await turn_on(api)
    made = await back_up(api)
    copy = settings.data_dir / "backups" / made["id"] / "zehn.db"
    whole = copy.read_bytes()
    for damaged in (whole[: len(whole) // 2], b"not a database", b""):
        copy.write_bytes(damaged)
        reply = await api.post(f"/api/backups/{made['id']}/restore", headers=creator)
        assert (reply.status_code, reply.json()["error"]["code"]) == (409, "backup_damaged")
    assert [memory["text"] for memory in (await overview(api))["memories"]] == ["Osh yoqadi."]
    assert (await state(api, creator))["until"]


async def test_backups_are_private_and_can_be_deleted(api: Api, settings: Settings) -> None:
    made = await back_up(api)
    folder = settings.data_dir / "backups"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stat.S_IMODE((folder / made["id"] / "zehn.db").stat().st_mode) == 0o600
    for wrong in ("..", "2026-12-23-101010-manual-abcd", "data"):
        assert (await api.delete(f"/api/backups/{wrong}")).status_code in (404, 405, 422)
    assert (await api.delete(f"/api/backups/{made['id']}")).status_code == 204
    assert await backups(api) == [] and list(folder.iterdir()) == []


async def test_a_backup_is_made_every_day(
    api: Api, settings: Settings, monkeypatch: pytest.MonkeyPatch, start: Callable[[], Awaitable[Api]]
) -> None:
    database = Database(settings.database)
    database.open()
    daily = module.Backups(database)
    # Nothing is stored yet, so there is nothing to keep.
    assert not await daily.make_daily()
    await add_memory(api, "Osh yoqadi.")
    assert await daily.make_daily()
    assert not await daily.make_daily()
    folder = settings.data_dir / "backups"
    for day in range(1, 11):
        for backup in folder.iterdir():
            copy = backup / "zehn.db"
            moment = copy.stat().st_mtime - 25 * 3600
            os.utime(copy, (moment, moment))
        assert await daily.make_daily(), day
    assert [backup["reason"] for backup in await backups(api)] == ["daily"] * module.DAILY_KEPT
    assert (await backups(api))[0]["made_at"] / 1000 == pytest.approx(time.time(), abs=60)

    assert (await api.put("/api/backups/policy", json={"daily": False})).json() == {"daily": False}
    for backup in folder.iterdir():
        os.utime(backup / "zehn.db", (1, 1))
    assert not await daily.make_daily()
    database.close()


async def test_what_the_assistant_did_can_be_taken_out(api: Api, provider: FakeProvider, settings: Settings) -> None:
    folder = settings.roots[0] / "Hujjatlar"
    folder.mkdir(parents=True)
    await open_folder(api, folder, "change")
    provider.scripts = [
        wants(
            ("write_file", {"path": "Hujjatlar/a.txt", "text": "Salom"}), ("read_file", {"path": "Hujjatlar/b.txt"})
        ),
        answer("a.txt tayyor."),
    ]
    await finished(api, await send(api, "a.txt yoz."))
    archive = zipfile.ZipFile(io.BytesIO((await api.get("/api/export")).content))
    wrote, read = json.loads(archive.read("steps.json"))
    assert json.loads(wrote["arguments"]) == {"path": "Hujjatlar/a.txt", "text": "Salom"}
    assert (wrote["step"]["undo"], read["step"]["error"]) == ("possible", "not_found")
    [readable] = [name for name in archive.namelist() if name.startswith("conversations/")]
    text = archive.read(readable).decode()
    assert "- write_file: Hujjatlar/a.txt\n- read_file: Hujjatlar/b.txt (failed)\n\na.txt tayyor." in text
    about = json.loads(archive.read("assistant.json"))
    assert about["permissions"]["acting"] is True and about["folders"][0]["access"] == "change"


async def test_everything_can_be_taken_out_as_files(api: Api, provider: FakeProvider, settings: Settings) -> None:
    provider.known = [SEEING]
    provider.scripts = [answer("Bu qizil rasm."), answer("Yaxshi: 4 500 000 soʻm [1]")]
    file = (await api.post("/api/files", content=picture("PNG"), headers={"x-file-name": "a.png"})).json()
    paper = (await api.post("/api/files", content=b"Salom, matn", headers={"x-file-name": "b.txt"})).json()
    await add_source(api, "a/b: ijara?.txt")
    begun = await finished(api, await send(api, "Bu nima?", attachments=[file["id"], paper["id"]]))
    await finished(api, await send(api, "Ijara haqi har oy qancha?", begun))
    await api.patch(f"/api/conversations/{begun['id']}", json={"title": "Rasm / 1: <sinov>"})
    await add_memory(api, "Osh yoqadi.")

    reply = await api.get("/api/export")
    assert reply.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(reply.content))
    names = archive.namelist()
    assert json.loads(archive.read("steps.json")) == []
    [readable] = [name for name in names if name.startswith("conversations/")]
    assert readable.endswith(" Rasm 1 sinov.md")
    text = archive.read(readable).decode()
    assert "# Rasm / 1: <sinov>" in text and "Bu qizil rasm." in text and "[1] b: ijara?.txt" in text
    [whole] = json.loads(archive.read("conversations.json"))
    assert len(whole["messages"]) == 4
    assert archive.read(f"pictures/{file['id']}.png").startswith(b"\x89PNG")
    assert archive.read(f"attachments/{paper['id']} b.txt.txt").decode() == "Salom, matn"
    assert "4 500 000" in archive.read("library/b ijara.txt.txt").decode()
    assert "4 500 000" in archive.read("originals/b ijara.txt").decode()
    assert json.loads(archive.read("memory.json"))["memories"][0]["text"] == "Osh yoqadi."
    assert {"README.txt", "library.json", "learned.json", "quizzes.json", "assistant.json", "journal.json"} <= set(
        names
    )
    # The file does not stay on the disk.
    assert [path.name for path in settings.data_dir.iterdir() if "export" in path.name] == []
