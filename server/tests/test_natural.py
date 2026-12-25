"""The natural voices. The real ones are never fetched here."""

import asyncio
import hashlib
import json
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import replace
from pathlib import Path

import httpx
import numpy as np
import pytest

from argus.config import Settings
from argus.exactly import Exact
from argus.knowledge.folder import Arrived
from argus.links import fetch
from argus.voice import natural
from argus.voice.cyrillic import cyrillic
from argus.voice.mouth import even, numbers_of, paced, parts_of

type Api = httpx.AsyncClient

INVENTED = b"a voice " * 4000
SIGNS = b"{}"


def _exact(name: str, content: bytes) -> Exact:
    return Exact(
        name, f"https://huggingface.co/{name}", len(content), f"sha256:{hashlib.sha256(content).hexdigest()}"
    )


class Site:
    """Hands out invented files, piece by piece, and stops in the middle if it is told to."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.goes_on = asyncio.Event()
        self.goes_on.set()
        self.content = INVENTED

    async def fetch(
        self, address: str, keep: Callable[[AsyncIterator[bytes]], Awaitable[Arrived]], **_: object
    ) -> object:
        self.asked.append(address)
        whole = SIGNS if address.endswith("signs") else self.content

        async def parts() -> AsyncIterator[bytes]:
            yield whole[: len(whole) // 2]
            await self.goes_on.wait()
            yield whole[len(whole) // 2 :]

        return fetch.Fetched(address, await keep(parts()), "application/octet-stream", None, None)


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Site:
    site = Site()
    monkeypatch.setattr(fetch, "fetch", site.fetch)
    voice = replace(natural.NATURAL[0], model=_exact("model", INVENTED), signs=_exact("signs", SIGNS))
    monkeypatch.setattr(natural, "NATURAL", (voice,))
    return site


async def state(api: Api) -> dict[str, object]:
    found: dict[str, object] = (await api.get("/api/voice")).json()["voices"][0]
    return found


async def arrived(api: Api) -> dict[str, object]:
    for _ in range(200):
        found = await state(api)
        if found["installation"] is None or found["installation"]["error"]:  # type: ignore[index]
            return found
        await asyncio.sleep(0.01)
    raise AssertionError("it never arrived")


async def test_a_voice_comes_only_when_the_user_asks(api: Api, site: Site, settings: Settings) -> None:
    before = await state(api)
    assert (before["natural"], before["installed"], before["source"]) == (True, False, "huggingface.co")
    refused = await api.post("/api/voice/say", json={"text": "Salom", "voice": "natural/uz-girl"})
    assert (refused.status_code, refused.json()["error"]["code"]) == (404, "no_voice")
    assert site.asked == []

    site.goes_on.clear()
    await api.post("/api/voice/natural/uz-girl")
    await asyncio.sleep(0.02)
    assert (await state(api))["installation"] is not None
    # Asking twice does not fetch it twice.
    await api.post("/api/voice/natural/uz-girl")
    site.goes_on.set()
    assert (await arrived(api))["installed"] is True
    assert site.asked == ["https://huggingface.co/signs", "https://huggingface.co/model"]
    folder = settings.models / "voices" / "natural-uz-girl"
    assert sorted(one.name for one in folder.iterdir()) == ["model", "signs"]
    [entry] = [one for one in (await api.get("/api/journal")).json()["entries"] if one["action"] == "model_installed"]
    assert entry["subject"] == "natural/uz-girl"

    assert (await api.delete("/api/voice/natural/uz-girl")).json()["voices"][0]["installed"] is False
    assert not folder.exists()


async def test_another_file_is_thrown_away(api: Api, site: Site, settings: Settings) -> None:
    site.content = INVENTED[:-1] + b"!"
    await api.post("/api/voice/natural/uz-girl")
    found = await arrived(api)
    assert found["installed"] is False
    assert found["installation"] == {"model": "natural/uz-girl", "progress": None, "error": "wrong_file"}
    assert [one.name for one in (settings.models / "voices" / "natural-uz-girl").iterdir()] == ["signs"]


async def test_fetching_can_be_stopped(api: Api, site: Site, settings: Settings) -> None:
    site.goes_on.clear()
    await api.post("/api/voice/natural/uz-girl")
    await asyncio.sleep(0.02)
    assert (await api.delete("/api/voice/natural/uz-girl")).json()["voices"][0]["installation"] is None
    assert not (settings.models / "voices" / "natural-uz-girl").exists()
    assert (await api.post("/api/voice/natural/nobody")).status_code == 404


async def test_what_the_program_says_becomes_a_sound(
    api: Api, site: Site, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = tmp_path / "mouth.py"
    program.write_text(
        "import json, sys\n"
        "while line := sys.stdin.buffer.readline():\n"
        "    said = json.dumps(json.loads(line)).encode() * 2\n"
        "    sys.stdout.buffer.write(json.dumps({'rate': 16000, 'bytes': len(said)}).encode() + b'\\n' + said)\n"
        "    sys.stdout.buffer.flush()\n"
    )
    monkeypatch.setattr("argus.voice.helper.sandbox.apart", lambda *_, **__: [sys.executable, str(program)])
    await api.post("/api/voice/natural/uz-girl")
    await arrived(api)
    said = await api.post("/api/voice/say", json={"text": "24 ta oʻrik", "voice": "natural/uz-girl", "speed": 1.2})
    assert said.content[:4] == b"RIFF"
    asked = json.JSONDecoder().raw_decode(said.content[44:].decode())[0]
    assert (asked["text"], asked["speed"], asked["kind"]) == ("йигирма тўрт та ўрик", 1.2, "letters")


@pytest.mark.parametrize(
    ("latin", "letters"),
    [
        ("Oʻzbekiston Respublikasi", "ўзбекистон республикаси"),
        ("Toʻgʻri, shoshma!", "тўғри, шошма!"),
        ("yoʻl, yoz, yulduz, yangi, yer", "йўл, ёз, юлдуз, янги, ер"),
        ("ertaga eshik, poeziya", "эртага эшик, поэзия"),
        ("maʼno, sanʼat", "маъно, санъат"),
        ("Isʼhoq", "исҳоқ"),
        ("PDF va AI", "пе де эф ва а и"),
        ("кирил цирк", "кирил тсирк"),
    ],
)
def test_uzbek_in_cyrillic_letters(latin: str, letters: str) -> None:
    assert cyrillic(latin) == letters


def test_pauses_where_the_marks_are() -> None:
    assert parts_of("salom, yaxshimisiz? ha") == [("salom", 0.16), ("yaxshimisiz", 0.38), ("ha", 0.0)]
    assert parts_of("... !") == []


def test_sounds_as_numbers() -> None:
    signs = {"_": [0], "^": [1], "$": [2], "a": [7], "i": [8], "\u0306": [9]}
    # й is и with a sign above it, and what the voice does not know is left out.
    assert numbers_of("a?i\u0306", signs) == [1, 0, 7, 0, 8, 0, 9, 0, 2]


@pytest.mark.parametrize("speed", [0.7, 1.0, 1.4])
def test_faster_is_shorter_but_not_higher(speed: float) -> None:
    rate = 16_000
    tone = np.sin(2 * np.pi * 220 * np.arange(rate * 2) / rate).astype(np.float32)
    made = paced(tone, speed, rate)
    assert len(made) / len(tone) == pytest.approx(1 / speed, abs=0.04)
    middle = made[4000:12000]
    top = np.argmax(np.abs(np.fft.rfft(middle * np.hanning(len(middle))))) * rate / len(middle)
    assert top == pytest.approx(220, abs=4)


def test_every_sentence_is_as_loud_as_the_others() -> None:
    tone = np.sin(np.arange(16_000) / 10).astype(np.float32)
    loud, quiet = (np.frombuffer(even([tone * much, np.zeros(8000, np.float32)]), np.int16) for much in (0.9, 0.05))
    assert np.abs(loud).max() == pytest.approx(np.abs(quiet).max(), rel=0.02)
    assert not np.frombuffer(even([np.zeros(100, np.float32)]), np.int16).any()
