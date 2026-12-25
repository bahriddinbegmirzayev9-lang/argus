import io
import shutil
import struct
import sys
import wave
from pathlib import Path

import httpx
import numpy as np
import pytest

from argus.errors import AppError
from argus.speech.worker import Models
from argus.voice import ears
from argus.voice.ears import once
from argus.voice.helper import Helper
from argus.voice.words import number, ordinal, uzbek


@pytest.mark.parametrize(
    ("value", "said"),
    [
        (0, "nol"),
        (15, "oʻn besh"),
        (100, "yuz"),
        (245, "ikki yuz qirq besh"),
        (1000, "ming"),
        (2026, "ikki ming yigirma olti"),
        (1_000_000, "bir million"),
        (3_012_005, "uch million oʻn ikki ming besh"),
    ],
)
def test_numbers_in_words(value: int, said: str) -> None:
    assert number(value) == said


def test_which_one_in_a_row() -> None:
    assert [ordinal(n) for n in (1, 2, 6, 7, 20)] == ["birinchi", "ikkinchi", "oltinchi", "yettinchi", "yigirmanchi"]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("2026-yil 24 dekabr", "ikki ming yigirma oltinchi yil yigirma toʻrtinchi dekabr"),
        ("Narxi 12 000 soʻm.", "Narxi oʻn ikki ming soʻm."),
        ("Taxminan 78,5 sm² ga teng.", "Taxminan yetmish sakkiz butun oʻndan besh kvadrat santimetr ga teng."),
        ("50% va $20", "ellik foiz va yigirma dollar"),
        ("Soat 15:30 da, 9:00 da", "Soat oʻn besh oʻttiz da, toʻqqiz da"),
        ("2 + 2 = 4", "ikki plyus ikki teng toʻrt"),
        ("007 va 5-masala", "nol nol yetti va beshinchi masala"),
        ("GTX1650 va B2B", "GTX1650 va B2B"),
        ("Bunda hech narsa yoʻq.", "Bunda hech narsa yoʻq."),
    ],
)
def test_uzbek_is_written_as_it_is_read_out(text: str, said: str) -> None:
    assert uzbek(text) == said


async def test_what_there_is(api: httpx.AsyncClient) -> None:
    found = (await api.get("/api/voice")).json()
    assert found["hears"] == {"uz": None, "ru": None, "en": None}
    refused = await api.post("/api/voice/hear", params={"language": "uz"}, content=b"")
    assert refused.json()["error"]["code"] in ("no_speech_model", "no_sandbox")
    assert (await api.post("/api/voice/hear", content=b"abc")).status_code == 422


@pytest.mark.skipif(shutil.which("espeak-ng") is None, reason="espeak-ng is missing")
@pytest.mark.parametrize("voice", ["simple/uz", "simple/uz+f3", "simple/ru", "simple/en-us+f3"])
async def test_a_sentence_becomes_sound(api: httpx.AsyncClient, voice: str) -> None:
    assert voice in [one["id"] for one in (await api.get("/api/voice")).json()["voices"]]
    answer = await api.post("/api/voice/say", json={"text": "Salom, 2026", "voice": voice, "speed": 1})
    assert answer.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(answer.content)) as sound:
        assert sound.getnchannels() == 1
        assert 0.8 < sound.getnframes() / sound.getframerate() < 8
        samples = struct.unpack(f"<{sound.getnframes()}h", sound.readframes(sound.getnframes()))
    assert max(samples) > 3000
    faster = await api.post("/api/voice/say", json={"text": "Salom, 2026", "voice": voice, "speed": 2})
    assert len(faster.content) < len(answer.content) * 0.7


async def test_without_a_text_it_only_gets_ready(api: httpx.AsyncClient) -> None:
    silent = await api.post("/api/voice/say", json={"text": " ", "voice": "simple/uz"})
    assert (silent.status_code, len(silent.content)) == (200, 44)


@pytest.mark.parametrize("voice", ["simple/../../etc", "simple/xx", "-v", "simple/ru -f /etc/passwd"])
async def test_only_voices_that_there_are(api: httpx.AsyncClient, voice: str) -> None:
    refused = await api.post("/api/voice/say", json={"text": "Salom", "voice": voice})
    assert refused.status_code in (404, 422)


@pytest.mark.parametrize(
    ("heard", "said"),
    [
        ("Salom, bugun havo qanday? Salom, bugun havo qanday? Salom, bug", "Salom, bugun havo qanday?"),
        ("Bir ikki uch toʻrt. Bir ikki", "Bir ikki uch toʻrt."),
        ("Stop. Stop. Stop.", "Stop."),
        ("Yoʻq, yoʻq, yoʻq", "Yoʻq"),
        ("Rahmat, xayr. Rahmat, xayr.", "Rahmat, xayr."),
        ("Yoʻq, bunday emas.", "Yoʻq, bunday emas."),
        ("Bugun men bozorga boraman, keyin uyga qaytaman.", "Bugun men bozorga boraman, keyin uyga qaytaman."),
        ("", ""),
    ],
)
def test_a_sentence_that_begins_again_is_written_once(heard: str, said: str) -> None:
    assert once(heard) == said


def _spoken(monkeypatch: pytest.MonkeyPatch, *spans: tuple[float, float]) -> None:
    """Somebody speaks from one second to the other."""
    monkeypatch.setattr(ears, "speech_in", lambda *_: [(int(a * 16000), int(b * 16000)) for a, b in spans])


def test_long_speech_is_cut_where_somebody_takes_a_breath(monkeypatch: pytest.MonkeyPatch) -> None:
    _spoken(monkeypatch, (1, 4), (5, 12), (12.5, 20), (21, 24))
    cut = ears.pieces(np.zeros(30 * 16000, np.float32))
    assert [(start / 16000, end / 16000) for start, end in cut] == [(1, 12), (12.5, 24)]


def test_what_is_not_understood_leaves_a_mark(monkeypatch: pytest.MonkeyPatch) -> None:
    heard = iter([("Bozorga bordim.", -0.3), ("um um um", -1.4), ("Keyin qaytdim.", -0.4), ("mmm", -2.0)])
    monkeypatch.setattr(ears, "write_down", lambda *_: next(heard))
    monkeypatch.setattr(Models, "__getitem__", lambda *_: None)
    models = Models(1)
    wanted = {"models": {"uz": "/m"}, "general": None, "language": "uz"}
    sound = np.zeros(30 * 16000, np.int16).tobytes()
    _spoken(monkeypatch, (0, 10), (10, 20), (20, 29))
    assert ears.understand(models, wanted, sound) == {"text": "Bozorga bordim. … Keyin qaytdim.", "language": "uz"}
    _spoken(monkeypatch, (0, 2))
    assert ears.understand(models, wanted, sound)["text"] == ""


#: Answers with what it was asked, as the program that listens does.
ECHO = """
import json, os, sys
while line := sys.stdin.buffer.readline():
    wanted = json.loads(line)
    sound = sys.stdin.buffer.read(wanted["bytes"])
    if wanted.get("fall"):
        sys.exit(1)
    while wanted.get("hang"):
        pass
    print(json.dumps({"heard": len(sound), "by": os.getpid(), **wanted.get("extra", {})}), flush=True)
"""


@pytest.fixture
def helper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Helper:
    program = tmp_path / "echo.py"
    program.write_text(ECHO)
    monkeypatch.setattr("argus.voice.helper.sandbox.apart", lambda *_, **__: [sys.executable, str(program)])
    return Helper("argus.voice.ears")


async def test_the_program_stays_for_the_next_question(helper: Helper) -> None:
    first = await helper.ask({}, b"12345678", see=[], patience=10)
    second = await helper.ask({}, b"", see=[], patience=10)
    assert (first["heard"], second["heard"]) == (8, 0)
    assert helper.awake
    await helper.end()
    assert not helper.awake


async def test_it_begins_anew_after_trouble(helper: Helper) -> None:
    for trouble in ("fall", "hang"):
        with pytest.raises(AppError):
            await helper.ask({trouble: True}, see=[], patience=1)
        assert not helper.awake
    assert (await helper.ask({}, b"1", see=[], patience=10))["heard"] == 1
    with pytest.raises(AppError, match="too little memory"):
        await helper.ask({"extra": {"trouble": "too little memory"}}, see=[], patience=10)
    await helper.end()


async def test_it_rests_after_a_while(helper: Helper) -> None:
    helper._rest = 0.05
    await helper.ask({}, see=[], patience=10)
    process = helper._process
    assert process is not None
    await process.wait()
    assert not helper.awake
    assert (await helper.ask({}, b"12", see=[], patience=10))["heard"] == 2
    await helper.end()
