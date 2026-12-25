"""Finding things by what they mean. A made-up model knows which words belong together in three languages."""

import asyncio
import zlib
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from dataclasses import replace
from typing import Any

import httpx
import numpy as np
import pytest

from argus.errors import ErrorCode, ProviderError
from argus.knowledge.likeness import FACTS, PASSAGES, QUESTIONS, Range, measure, normal
from argus.knowledge.vectors import KINDS, _Index, pack
from argus.providers.base import EmbeddingModel

from .support import MODEL, FakeProvider, answer, texts
from .test_conversations import finished, send
from .test_library import RENT, add, read, settled
from .test_study import BOILING, WATER, learn, learned, lessons, outline, verdict

type Api = httpx.AsyncClient

MEANINGS = (
    ("qaynay", "кипит", "boil"),
    ("ijara", "аренд", "rent", "kvartira"),
    ("it ", "собак", "dog", "kuchuk"),
)
SIZE = len(FACTS) + len(MEANINGS) + 24


class Mind(FakeProvider):
    """Texts about the same thing get nearly the same vector, whatever their words."""

    def __init__(self) -> None:
        super().__init__()
        self.there = [EmbeddingModel("embeddinggemma:latest", 600, "v1")]
        self.embedded: list[str] = []
        self.unreadable: str | None = None
        self.failure: ProviderError | None = None
        self.gate = asyncio.Event()
        self.gate.set()
        self.arriving: list[int | ProviderError] = []

    async def embedding_models(self) -> list[EmbeddingModel]:
        if self.failure:
            raise self.failure
        return self.there

    async def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        assert model == self.there[0].name
        await self.gate.wait()
        if self.failure:
            raise self.failure
        if self.unreadable and any(self.unreadable in text for text in texts):
            raise ProviderError(ErrorCode.PROVIDER_FAILED, "HTTP 500: unsupported value: NaN")
        self.embedded += texts
        return [self.vector(text) for text in texts]

    def vector(self, text: str) -> list[float]:
        numbers = np.random.default_rng(zlib.crc32(text.encode())).normal(0, 0.1, SIZE)
        for place, fact in enumerate(FACTS):
            if any(part in text for language in fact for part in language):
                numbers[place] += 1
        for place, words in enumerate(MEANINGS, len(FACTS)):
            if any(word in text.lower() for word in words):
                numbers[place] += 1
        return [float(number) for number in numbers]

    async def fetch(self, model: str) -> AsyncGenerator[int]:
        for step in self.arriving:
            await self.gate.wait()
            if isinstance(step, ProviderError):
                raise step
            yield step
        self.there = [EmbeddingModel(model, KINDS[0].size, "v1")]


@pytest.fixture
def provider() -> Mind:
    return Mind()


async def abilities(api: Api) -> dict[str, Any]:
    return dict((await api.get("/api/abilities")).json())


async def known(api: Api, count: int = 1) -> dict[str, Any]:
    """Waits until so many passages can be found by their meaning."""
    for _ in range(500):
        found = await abilities(api)
        if found["meant"] >= count and found["meant"] == found["passages"]:
            return found
        await asyncio.sleep(0.01)
    raise AssertionError(found)


def given(conversation: dict[str, Any]) -> list[dict[str, Any]]:
    """The passages that the last answer was given."""
    recalled = conversation["messages"][-1]["recalled"] or {}
    return list(recalled.get("passages", []))


# Without the server


def test_a_scale_from_known_facts() -> None:
    mind = Mind()
    questions, passages = (normal([mind.vector(text) for text in some]) for some in (QUESTIONS, PASSAGES))
    scale = measure("a", questions, passages)
    assert scale.asked is not None and scale.said is not None
    assert scale.asked[0] < 0.6 < scale.asked[1]
    # A model for which everything is the same, or nothing, cannot be used.
    nonsense = normal([list(row) for row in np.random.default_rng(3).normal(size=(30, 40))])
    assert measure("b", nonsense, nonsense[::-1]).asked is None


def test_strength_on_the_scale_of_words() -> None:
    near = Range(0.3, 0.7).strength(np.asarray([0.1, 0.3, 0.44, 0.7, 0.99], np.float32))
    assert near.tolist() == pytest.approx([0, 0, 0.4, 0.9, 1])


def test_vectors_in_few_bytes() -> None:
    vectors = normal([list(row) for row in np.random.default_rng(5).normal(size=(200, 256))])
    index = _Index(list(enumerate(pack(vectors))))
    exact = vectors @ vectors[7]
    assert np.abs(index.near(vectors[7]) - exact).max() < 0.01
    assert index.near(index.of(7)).argmax() == 7
    # A question from another model fits to nothing.
    assert not index.near(np.ones(3, np.float32)).any()


# With it


async def test_a_question_with_other_words_finds_its_passage(api: Api, provider: Mind) -> None:
    source = await add(api)
    await add(api, "suv.md", WATER)
    state = await known(api, 2)
    assert (state["meaning"]["installed"], state["meaning"]["size"]) == (True, 600)
    # Neither word of the question stands in the contract.
    provider.scripts = [answer("Har oyning 5-sanasigacha [1].")]
    begun = await finished(api, await send(api, "Когда вносить арендную плату?"))
    [passage] = given(begun)
    assert passage["source_id"] == source["id"]
    assert RENT.splitlines()[0] in texts(provider.asked()[-1].messages)[-1][1]
    # What has nothing to do with anything finds nothing.
    begun = await finished(api, await send(api, "Kuchuk nima yeydi?"))
    assert given(begun) == []


async def test_the_library_is_searched_by_meaning_too(api: Api, provider: Mind) -> None:
    source = await add(api)
    await known(api)
    found = (await api.get("/api/sources/search", params={"q": "kvartira"})).json()
    assert found["by_meaning"] is True
    [hits] = found["sources"]
    assert hits["source_id"] == source["id"] and hits["hits"][0]["by_meaning"] is True
    found = (await api.get("/api/sources/search", params={"q": "ijara"})).json()
    assert [hit["by_meaning"] for hit in found["sources"][0]["hits"]] == [False]


async def test_every_text_is_read_only_once(start: Callable[[], Awaitable[Api]], provider: Mind) -> None:
    api = await start()
    source = await add(api)
    await known(api)
    assert sum("IJARA" in text for text in provider.embedded) == 1
    assert next(text for text in provider.embedded if "IJARA" in text).startswith("title: ijara.txt")
    # Neither the scale nor the vectors are made again after a restart.
    provider.embedded.clear()
    api = await start()
    await known(api)
    await asyncio.sleep(0.05)
    assert provider.embedded == []
    # A new version of the model means that everything is read again.
    provider.there = [replace(provider.there[0], version="v2")]
    api = await start()
    await known(api)
    assert sum("IJARA" in text for text in provider.embedded) == 1
    # A source that changes is read again, and one that is gone is not found any more.
    await api.put(f"/api/sources/{source['id']}/file", content=b"Kuchuk hovlida.", headers={"x-file-name": "a.txt"})
    await settled(api, source["id"])
    await known(api)
    found = (await api.get("/api/sources/search", params={"q": "dog"})).json()
    assert found["sources"][0]["hits"][0]["fragments"][0]["text"].startswith("Kuchuk")
    await api.delete(f"/api/sources/{source['id']}")
    assert (await api.get("/api/sources/search", params={"q": "dog"})).json()["sources"] == []


async def test_without_a_model_words_still_count(api: Api, provider: Mind) -> None:
    provider.failure = ProviderError(ErrorCode.UNREACHABLE)
    source = await add(api)
    state = await abilities(api)
    assert (state["meaning"], state["meant"], state["passages"]) == (None, 0, 1)
    begun = await finished(api, await send(api, "Oylik ijara haqi qancha?"))
    assert given(begun)[0]["source_id"] == source["id"]


async def test_an_answer_does_not_wait_for_a_slow_model(
    api: Api, provider: Mind, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("argus.knowledge.vectors._PATIENCE", 0.05)
    await add(api)
    await known(api)
    provider.gate.clear()
    begun = await finished(api, await send(api, "When is the rent due?"))
    assert begun["messages"][1]["status"] == "complete"
    assert given(begun) == []
    provider.gate.set()


async def test_one_text_does_not_stand_in_the_way_of_the_others(api: Api, provider: Mind) -> None:
    provider.unreadable = "Buzuq"
    await add(api, "buzuq.txt", "Buzuq matn.")
    await add(api)
    for _ in range(500):
        state = await abilities(api)
        if state["meant"] == 1:
            break
        await asyncio.sleep(0.01)
    assert (state["meant"], state["passages"]) == (1, 2)


async def test_contradictions_between_languages(api: Api, provider: Mind) -> None:
    russian = {**BOILING, "text": "На уровне моря вода кипит при 90 градусах.", "sentences": [1]}
    provider.json["_Outline"] = [outline(), outline()]
    provider.json["_Lessons"] = [lessons(BOILING), lessons(russian)]
    provider.json["_Relations"] = [verdict("conflict", "100 ≠ 90")]
    first = await add(api, "suv.md", WATER)
    await learn(api, first["id"])
    assert provider.asked("_Relations") == []
    second = await add(api, "вода.md", "На уровне моря вода кипит при 90 градусах.")
    await learn(api, second["id"])
    # They have no word in common.
    [conflict] = (await learned(api))["conflicts"]
    assert {conflict["a"]["source_id"], conflict["b"]["source_id"]} == {first["id"], second["id"]}


# Fetching the model


async def test_the_model_is_only_fetched_when_asked(start: Callable[[], Awaitable[Api]], provider: Mind) -> None:
    provider.there = []
    api = await start()
    await add(api)
    state = await abilities(api)
    assert state["meaning"] == {
        "id": "embeddinggemma:300m",
        "origin": "ollama.com",
        "size": 621_875_501,
        "installed": False,
    }
    assert (state["installation"], state["meant"]) == (None, 0)
    provider.arriving = [KINDS[0].size // 2, KINDS[0].size]
    provider.gate.clear()
    begun = await api.post("/api/abilities/meaning")
    assert (begun.status_code, begun.json()["installation"]["progress"]) == (202, None)
    provider.gate.set()
    state = await known(api)
    assert (state["installation"], state["meaning"]["installed"]) == (None, True)
    journal = (await api.get("/api/journal")).json()["entries"]
    assert (journal[0]["action"], journal[0]["subject"]) == ("model_installed", "embeddinggemma:300m")


async def test_fetching_can_be_stopped_and_can_fail(start: Callable[[], Awaitable[Api]], provider: Mind) -> None:
    provider.there = []  # Before the server looks for a model for the first time.
    api = await start()
    provider.arriving = [1000]
    provider.gate.clear()
    await api.post("/api/abilities/meaning")
    assert (await api.delete("/api/abilities/meaning")).json()["installation"] is None
    provider.arriving = [ProviderError(ErrorCode.UNREACHABLE)]
    provider.gate.set()
    await api.post("/api/abilities/meaning")
    state = await abilities(api)
    while state["installation"]["error"] is None:
        await asyncio.sleep(0.01)
        state = await abilities(api)
    assert state["installation"] == {"model": "embeddinggemma:300m", "progress": None, "error": "unreachable"}
    assert state["meaning"]["installed"] is False


async def test_abilities_and_speech_models(api: Api) -> None:
    state = await abilities(api)
    assert state["speech_now"] == {"uz": None, "ru": None, "en": None}
    assert state["speech"] == [] and state["sight"] == ["fake/seeing"]
    wanted = {"uz": "someone/whisper", "ru": None, "en": None}
    assert (await api.put("/api/abilities/speech", json=wanted)).status_code == 404


def test_private_texts_are_only_read_here() -> None:
    assert MODEL.local is False
    assert (len(QUESTIONS), len(PASSAGES)) == (30, 30)


async def test_what_is_read_can_be_looked_up(api: Api, provider: Mind) -> None:
    source = await add(api, local_only=True)
    await known(api)
    # A model on this computer read it, but one elsewhere does not get it.
    begun = await finished(api, await send(api, "Когда вносить арендную плату?"))
    assert given(begun) == []
    assert begun["messages"][1]["recalled"]["withheld"] == 1
    assert (await read(api, source["id"]))["passages"]
