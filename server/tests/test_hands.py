"""The file that finds hands. The real one is never fetched here."""

import hashlib
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import replace

import httpx
import pytest

from argus import hands
from argus.config import Settings
from argus.knowledge.folder import Arrived
from argus.links import fetch

type Api = httpx.AsyncClient

INVENTED = b"PK\x03\x04 finds hands" * 40


def kept(settings: Settings) -> list[str]:
    return [one.name for one in settings.models.glob("*")]


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """A site with an invented file, instead of the real one. It notes who was asked."""
    asked: list[str] = []
    mark = f"md5:{hashlib.md5(INVENTED, usedforsecurity=False).hexdigest()}"
    monkeypatch.setitem(hands.MODELS, "hand", replace(hands.MODELS["hand"], size=len(INVENTED), mark=mark))

    async def parts() -> AsyncIterator[bytes]:
        yield INVENTED[:100]
        yield INVENTED[100:]

    async def deliver(
        address: str, keep: Callable[[AsyncIterator[bytes]], Awaitable[Arrived]], **_: object
    ) -> object:
        asked.append(address)
        return fetch.Fetched(address, await keep(parts()), "application/octet-stream", None, None)

    monkeypatch.setattr(fetch, "fetch", deliver)
    return asked


async def test_nothing_is_fetched_before_the_user_asks(api: Api, site: list[str]) -> None:
    found = (await api.get("/api/hands/model")).json()
    assert found == {
        "name": "hand_landmarker.task",
        "source": "storage.googleapis.com",
        "size": len(INVENTED),
        "installed": False,
    }
    missing = await api.get("/api/hands/model/file")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "not_found")
    assert site == []


async def test_it_is_kept_served_and_deleted(api: Api, site: list[str], settings: Settings) -> None:
    assert (await api.post("/api/hands/model")).json()["installed"] is True
    assert site == [hands.MODELS["hand"].address]
    assert (await api.get("/api/hands/model/file")).content == INVENTED
    assert kept(settings) == ["hand_landmarker.task"]
    # What is there is not fetched again.
    assert (await api.post("/api/hands/model")).json()["installed"] is True and len(site) == 1
    assert (await api.delete("/api/hands/model")).json()["installed"] is False
    assert kept(settings) == []


@pytest.mark.parametrize("change", ["other", "shorter", "longer"])
async def test_only_this_exact_file_is_accepted(
    api: Api, site: list[str], settings: Settings, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    if change == "other":
        monkeypatch.setitem(hands.MODELS, "hand", replace(hands.MODELS["hand"], mark="md5:" + "a" * 32))
    else:
        size = len(INVENTED) + (1 if change == "shorter" else -1)
        monkeypatch.setitem(hands.MODELS, "hand", replace(hands.MODELS["hand"], size=size))
    refused = await api.post("/api/hands/model")
    assert (refused.status_code, refused.json()["error"]["code"]) == (502, "wrong_file")
    assert kept(settings) == []


async def test_pages_may_run_webassembly_but_no_other_code(api: Api) -> None:
    policy = (await api.get("/api/status")).headers["content-security-policy"]
    assert "script-src 'self' 'wasm-unsafe-eval';" in policy
    assert "'unsafe-eval'" not in policy and "connect-src 'self';" in policy


async def test_the_file_for_faces_is_another_one(api: Api, site: list[str]) -> None:
    face = (await api.get("/api/faces/model")).json()
    assert (face["name"], face["installed"]) == ("face_landmarker.task", False)
    assert (await api.get("/api/faces/model/file")).status_code == 404
    # The invented site hands out something else, so it is not kept.
    refused = await api.post("/api/faces/model")
    assert refused.json()["error"]["code"] == "wrong_file"
    assert site == [hands.MODELS["face"].address]
