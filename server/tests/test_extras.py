"""What is left when the Learning Center, skills and Creator Mode are not turned on, as after a fresh download."""

from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path

import pytest

from argus.config import Settings

from .conftest import Api
from .support import FakeProvider, until
from .test_conversations import send

type Start = Callable[..., Awaitable[Api]]

LEFT_OUT = ("search_library", "add_source", "use_skill", "propose_skill", "check_code")


@pytest.fixture
def settings(settings: Settings) -> Settings:
    return replace(settings, extras=False)


@pytest.mark.parametrize(("line", "on"), [("", False), ("ARGUS_EXTRAS=off", False), ("ARGUS_EXTRAS=on", True)])
def test_they_are_off_until_someone_turns_them_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, line: str, on: bool
) -> None:
    monkeypatch.delenv("ARGUS_EXTRAS", raising=False)
    (tmp_path / ".env").write_text(line)
    assert Settings.load(tmp_path).extras is on


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/sources"),
        ("GET", "/api/work"),
        ("GET", "/api/abilities"),
        ("GET", "/api/skills"),
        ("GET", "/api/proposals"),
        ("GET", "/api/code"),
        ("POST", "/api/creator/rules"),
        ("PUT", "/api/creator/character"),
        ("POST", "/api/creator/plan"),
    ],
)
async def test_their_addresses_are_refused(api: Api, method: str, path: str) -> None:
    # Also for somebody who has unlocked the permissions.
    token = (await api.post("/api/creator/on", json={"passphrase": None})).json()["token"]
    answer = await api.request(method, path, json={}, headers={"x-argus-creator": token})
    assert (answer.status_code, answer.json()["error"]["code"]) == (404, "not_found")


async def test_giving_more_still_needs_to_be_unlocked(api: Api) -> None:
    wanted = (await api.get("/api/permissions")).json()["permissions"] | {"commands": True}
    assert (await api.put("/api/permissions", json=wanted)).status_code == 403
    token = (await api.post("/api/creator/on", json={"passphrase": None})).json()["token"]
    answer = await api.put("/api/permissions", json=wanted, headers={"x-argus-creator": token})
    assert answer.status_code == 200
    assert (await api.get("/api/journal")).status_code == 200


async def test_the_model_does_not_hear_of_them(api: Api, provider: FakeProvider) -> None:
    offered = {tool["name"] for tool in (await api.get("/api/permissions")).json()["tools"]}
    assert offered
    assert not offered & set(LEFT_OUT)
    await send(api, "Salom")
    await until(provider.asked)
    system = provider.asked()[0].messages[0].text
    assert "Learning Center" not in system
    assert "skill" not in system.lower()


async def test_the_page_is_told(start: Start, settings: Settings) -> None:
    settings.web_dist.mkdir()
    (settings.web_dist / "index.html").write_text('<html lang="en"></html>')
    assert "data-extras" not in (await (await start()).get("/security")).text


async def test_the_page_is_told_that_they_are_there(tmp_path: Path) -> None:
    from argus.app import _interface

    (tmp_path / "index.html").write_text('<html lang="en"></html>')
    page = await _interface(tmp_path, extras=True)("")
    assert bytes(page.body) == b'<html data-extras="on" lang="en"></html>'
