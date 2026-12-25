"""Recordings and videos. ffmpeg makes small ones, and a made-up speech model says what is heard in them."""

import asyncio
import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest

from argus.config import Settings
from argus.errors import AppError, ErrorCode
from argus.files import media
from argus.knowledge.service import kind_of
from argus.speech import listen

from .support import FakeProvider, texts
from .test_conversations import finished, send
from .test_library import add, drawing, read, settled
from .test_links import Web, link, web
from .test_speech import model
from .test_youtube import VIDEO, Tube, tube

type Api = httpx.AsyncClient

__all__ = ["tube", "web"]

needs_ffmpeg = pytest.mark.skipif(not media.available(), reason="ffmpeg is not installed")

LESSON: list[dict[str, Any]] = [
    {"language": "uz", "model": "x"},
    {"said": "Bugun suv aylanishini oʻrganamiz.", "start": 0, "end": 2000},
    {"said": "Quyosh dengiz suvini bugʻlatadi.", "start": 2000, "end": 4000},
    {"until": 4000},
    {"said": "Bugʻ sovib, bulutga aylanadi.", "start": 4500, "end": 6000},
    {"until": 6000},
    {"end": True},
]


# The program that listens


def noise(seconds: float = 6, frequency: int = 300) -> list[str]:
    return ["-f", "lavfi", "-i", f"sine=frequency={frequency}:duration={seconds}"]


def record(path: Path, *arguments: str) -> bytes:
    """Has ffmpeg make a recording."""
    assert media.FFMPEG is not None
    subprocess.run([media.FFMPEG, "-v", "error", "-y", *arguments, str(path)], check=True)  # noqa: S603
    return path.read_bytes()


async def kept_of(settings: Settings, source: dict[str, Any], wanted: set[str]) -> set[str]:
    """The kinds of files that are kept for a source. They are cleared away right after it has been read."""
    for _ in range(100):
        kinds = {path.suffix for path in (settings.library / source["id"]).iterdir()}
        if kinds == wanted:
            break
        await asyncio.sleep(0.02)
    return kinds


class Ears:
    """Stands for the program that listens. It hears whatever it is told to."""

    def __init__(self) -> None:
        self.lines: list[dict[str, Any]] = LESSON
        self.asked: list[dict[str, Any]] = []
        self.before_end: Callable[[], None] | None = None

    async def run(self, arguments: Sequence[str], see: object, take: Callable[[bytes], None], total: int) -> None:
        self.asked.append(json.loads(arguments[0]))
        first = self.asked[-1]["first"]
        for line in self.lines:
            if self.before_end is not None and "end" in line and "start" not in line:
                self.before_end()
            if line.get("start", first) >= first:
                take(json.dumps(line).encode() + b"\n")
            await asyncio.sleep(0)


@pytest.fixture
def ears(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Ears:
    """Models for all three languages, and somebody who hears."""
    place = tmp_path / "models"
    model(place, "Systran/faster-whisper-small")
    model(place, "someone/whisper-small-uz-ct2")
    object.__setattr__(settings, "speech", (place,))
    made = Ears()
    monkeypatch.setattr(listen, "_run", made.run)
    return made


@needs_ffmpeg
async def test_a_recording_is_written_down(ears: Ears, api: Api, provider: FakeProvider, tmp_path: Path) -> None:
    tags = ("-metadata", "artist=A. Olimov")
    source = await add(api, "Suv darsi.mp3", record(tmp_path / "a.mp3", *noise(), *tags))
    assert (source["reading"]["state"], source["kind"], source["language"]) == ("done", "audio", "uz")
    assert (source["author"], source["sound"], source["original"]) == ("A. Olimov", True, False)
    assert 5900 < source["duration_ms"] < 6200
    whole = await read(api, source["id"])
    [passage] = whole["passages"]
    assert passage["text"].startswith("Bugun suv aylanishini oʻrganamiz. Quyosh dengiz suvini")
    assert (passage["origin"], passage["start_ms"], passage["end_ms"]) == ("heard", 0, 6000)
    assert passage["times"] == [[0, 0], [34, 2000], [67, 4500]]
    # Its sound can be listened to, from any moment on.
    sound = await api.get(f"/api/sources/{source['id']}/sound", headers={"range": "bytes=0-3"})
    assert (sound.status_code, sound.content, sound.headers["content-type"]) == (206, b"OggS", "audio/ogg")
    # An answer names the moment, and is told that somebody only heard this.
    await finished(api, await send(api, "Quyosh nimani bugʻlatadi?"))
    told = texts(provider.asked()[-1].messages)[0][1]
    assert "at 0:00" in told and "written down from speech" in told


@needs_ffmpeg
async def test_the_recording_itself_is_not_kept(ears: Ears, api: Api, settings: Settings, tmp_path: Path) -> None:
    source = await add(api, "dars.wav", record(tmp_path / "a.wav", *noise()))
    assert await kept_of(settings, source, {".ogg"}) == {".ogg"}
    # It can still be read again, from the sound, with other models and wishes.
    ears.lines = [{"language": "ru"}, {"said": "Вода испаряется.", "start": 0, "end": 2000}, {"end": True}]
    await api.post(f"/api/sources/{source['id']}/read", json={"local_only": False, "spoken": "ru"})
    after = await settled(api, source["id"])
    assert (after["reading"]["error"], after["language"], after["kind"]) == (None, "ru", "audio")
    assert (after["sound"], after["passages"]) == (True, 1)
    assert ears.asked[-1]["language"] == "ru" and list(ears.asked[-1]["models"]) == ["ru"]
    # Whoever adds the same file again is told that it is there.
    again = await api.post(
        "/api/sources/file",
        params={"local_only": False},
        content=(tmp_path / "a.wav").read_bytes(),
        headers={"x-file-name": "yana.wav"},
    )
    assert again.json()["error"] == {"code": "source_known", "detail": source["id"]}


@needs_ffmpeg
async def test_listening_goes_on_where_it_was(ears: Ears, api: Api, tmp_path: Path) -> None:
    def fail() -> None:
        raise AppError(500, ErrorCode.INTERNAL)

    ears.before_end = fail
    source = await add(api, "dars.wav", record(tmp_path / "a.wav", *noise()))
    assert (source["reading"]["state"], source["passages"]) == ("failed", 0)
    ears.before_end = None
    await api.post(f"/api/sources/{source['id']}/read")
    after = await settled(api, source["id"])
    assert (after["reading"]["state"], after["passages"]) == ("done", 1)
    # What was written down before the interruption was not listened to again.
    assert [asked["first"] for asked in ears.asked] == [0, 6000]
    assert ears.asked[1]["language"] == "uz"
    whole = await read(api, source["id"])
    assert whole["passages"][0]["text"].count("Quyosh") == 1


@needs_ffmpeg
async def test_what_nobody_understood_is_a_gap(ears: Ears, api: Api, tmp_path: Path) -> None:
    ears.lines = [*LESSON[:3], {"unclear": True, "start": 4500, "end": 6000}, {"until": 6000}, {"end": True}]
    source = await add(api, "dars.wav", record(tmp_path / "a.wav", *noise()))
    assert source["gaps"] == [{"what": "time", "why": "unclear", "count": 1, "ranges": [[4500, 6000]], "names": []}]


@needs_ffmpeg
async def test_music_is_not_learned_from(ears: Ears, api: Api, tmp_path: Path) -> None:
    ears.lines = [{"end": True}]
    source = await add(api, "kuy.wav", record(tmp_path / "a.wav", *noise()))
    assert (source["reading"]["state"], source["reading"]["error"]) == ("failed", "no_speech")
    assert (source["read_at"], source["sound"]) == (None, False)


@needs_ffmpeg
async def test_without_a_speech_model_nothing_is_claimed(api: Api, tmp_path: Path, settings: Settings) -> None:
    source = await add(api, "dars.wav", record(tmp_path / "a.wav", *noise()))
    assert (source["reading"]["state"], source["reading"]["error"]) == ("failed", "no_speech_model")
    # The recording stays, so that it can be read as soon as there is one.
    assert source["original"] is True
    assert await kept_of(settings, source, {".wav"}) == {".wav"}


# Videos


@pytest.fixture
def film(tmp_path: Path) -> bytes:
    """Three slides of two seconds each. The first one comes back at the end."""
    size = (640, 360)
    for number, (words, shade) in enumerate((("Suv aylanishi", "white"), ("Bulutlar", "#223355")), 1):
        (tmp_path / f"{number}.png").write_bytes(drawing(words, size=size, colour=shade))
    slides = [f"file '{tmp_path / name}'\nduration 2\n" for name in ("1.png", "2.png", "1.png")]
    (tmp_path / "list.txt").write_text("".join(slides), "utf-8")
    pictures = ("-f", "concat", "-safe", "0", "-i", str(tmp_path / "list.txt"))
    return record(tmp_path / "film.mp4", *pictures, *noise(), "-r", "10", "-g", "10", "-pix_fmt", "yuv420p")


@needs_ffmpeg
async def test_a_video_is_heard_and_seen(
    ears: Ears, api: Api, provider: FakeProvider, film: bytes, settings: Settings
) -> None:
    provider.looks = ["# Suv aylanishi\nDengizdan bugʻ koʻtariladi.", "Bulut sovuq havoda paydo boʻladi."]
    source = await add(api, "Dars.mp4", film)
    assert (source["reading"]["state"], source["kind"], source["pictures"]) == ("done", "video", 2)
    whole = await read(api, source["id"])
    assert [(p["origin"], p["start_ms"]) for p in whole["passages"]] == [("heard", 0), ("seen", 0), ("seen", 2000)]
    assert [shown["at_ms"] for shown in whole["pictures"]] == [0, 2000]
    assert [shown["passage_id"] for shown in whole["pictures"]] == [p["id"] for p in whole["passages"][1:]]
    assert whole["passages"][1]["end_ms"] == 2000
    assert "one moment of a video" in provider.looked()[0].messages[0].text
    # The video is gone, but what it showed can be looked at again.
    assert await kept_of(settings, source, {".ogg", ".jpg"}) == {".ogg", ".jpg"}
    provider.requests.clear()
    provider.looks = ["Yana bir marta qaralgan rasm.", "NOTHING"]
    await api.post(f"/api/sources/{source['id']}/read")
    after = await settled(api, source["id"])
    assert (after["kind"], after["pictures"], len(provider.looked())) == ("video", 1, 2)


@pytest.mark.parametrize(
    ("head", "kind"),
    [
        (b"\x00\x00\x00\x20ftypisom", "video"),
        (b"\x00\x00\x00\x20ftypM4A ", "audio"),
        (b"\x1aE\xdf\xa3", "video"),
        (b"RIFF\x00\x00\x00\x00AVI ", "video"),
        (b"RIFF\x00\x00\x00\x00WAVE", "audio"),
        (b"ID3\x04", "audio"),
        (b"OggS", "audio"),
    ],
)
def test_a_recording_is_named_before_it_was_read(head: bytes, kind: str) -> None:
    assert kind_of(head) == kind


@needs_ffmpeg
async def test_the_pictures_of_a_private_video_stay_here(
    ears: Ears, api: Api, provider: FakeProvider, film: bytes
) -> None:
    source = await add(api, "Dars.mp4", film, local_only=True)
    assert (source["reading"]["state"], provider.looked(), source["pictures"]) == ("done", [], 2)
    # Nobody has looked at them, and that is said.
    assert source["gaps"] == [{"what": "picture", "why": "not_seen", "count": 2, "ranges": [], "names": []}]


@needs_ffmpeg
async def test_a_silent_video_teaches_by_its_pictures(
    ears: Ears, api: Api, provider: FakeProvider, tmp_path: Path, film: bytes
) -> None:
    provider.looks = ["Birinchi slayd matni.", "Ikkinchi slayd matni."]
    (tmp_path / "film.mp4").write_bytes(film)
    silent = record(tmp_path / "jim.mp4", "-i", str(tmp_path / "film.mp4"), "-an", "-c:v", "copy")
    source = await add(api, "jim.mp4", silent)
    assert (source["reading"]["state"], source["kind"], source["passages"]) == ("done", "video", 2)
    # There is no sound to keep instead of it.
    assert (source["original"], source["sound"], ears.asked) == (True, False, [])


# From the web


@needs_ffmpeg
async def test_a_recording_on_the_web(ears: Ears, api: Api, web: Web, tmp_path: Path) -> None:
    web.put("https://maktab.uz/darslar/Suv%20darsi.mp3", record(tmp_path / "a.mp3", *noise()), "audio/mpeg")
    source = await link(api, "https://maktab.uz/darslar/Suv%20darsi.mp3")
    assert (source["reading"]["state"], source["kind"], source["name"]) == ("done", "audio", "Suv darsi.mp3")
    assert (source["sound"], source["passages"]) == (True, 1)
    # Its sound is here, so it is not fetched once more.
    await api.post(f"/api/sources/{source['id']}/read")
    assert (await settled(api, source["id"]))["reading"]["state"] == "done"
    assert len(web.asked) == 1


@needs_ffmpeg
async def test_a_video_without_captions_is_listened_to(
    ears: Ears, api: Api, tube: Tube, provider: FakeProvider, film: bytes, settings: Settings
) -> None:
    tube.files |= {"sound": film, "picture": film}
    provider.looks = ["Suv aylanishi sxemasi.", "NOTHING"]
    source = await link(api, VIDEO)
    assert (source["reading"]["state"], source["passages"], source["pictures"]) == ("done", 3, 1)
    assert tube.asked == ["about", "sound", "picture"]
    assert source["gaps"] == []
    # Only words and pictures of it are kept.
    assert await kept_of(settings, source, {".jpg"}) == {".jpg"}
