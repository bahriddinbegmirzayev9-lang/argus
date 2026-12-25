"""Videos on YouTube. Nothing here goes to YouTube: a made-up yt-dlp answers instead."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest

from argus.errors import AppError, ErrorCode
from argus.links import youtube
from argus.links.youtube import Video, choose, sentences_in, understand

from .test_library import read
from .test_links import link

type Api = httpx.AsyncClient

ABOUT: dict[str, Any] = {
    "title": "Suv  aylanishi",
    "channel": "Maktab",
    "duration": 6,
    "upload_date": "20210225",
    "language": "uz",
    "subtitles": {},
    "automatic_captions": {},
    "chapters": [{"title": "Kirish", "start_time": 0}, {"title": "Bulutlar", "start_time": 4.2}],
}
WORDS = {
    "events": [
        {"tStartMs": 0, "dDurationMs": 2000, "segs": [{"utf8": "Bugun suv aylanishini\noʻrganamiz. Quyosh"}]},
        {"tStartMs": 2000, "dDurationMs": 2000, "segs": [{"utf8": "suvni bugʻlatadi."}]},
        {"tStartMs": 4300, "dDurationMs": 1500, "segs": [{"utf8": "[musiqa] Bulut paydo boʻladi."}]},
    ]
}


class Tube:
    """Stands for yt-dlp."""

    def __init__(self) -> None:
        self.about = ABOUT
        self.files: dict[str, bytes] = {}
        self.asked: list[str] = []
        self.failure: str | None = None

    async def run(self, arguments: Sequence[str], place: Path, *, patience: float, report: object = None) -> bytes:
        what = arguments[arguments.index("-o") + 1].partition(".")[0] if "-o" in arguments else "about"
        self.asked.append(what)
        if self.failure:
            raise youtube._failure(self.failure)
        if what == "about":
            return json.dumps(self.about).encode()
        assert (place / "about.json").is_file()
        if what in self.files:
            (place / f"{what}.uz.json3").write_bytes(self.files[what])
        return b""


@pytest.fixture
def tube(monkeypatch: pytest.MonkeyPatch) -> Tube:
    made = Tube()
    monkeypatch.setattr(youtube, "_run", made.run)
    return made


VIDEO = "https://youtu.be/abcdefghijk"


async def test_the_captions_of_a_video_are_read(api: Api, tube: Tube) -> None:
    tube.about = ABOUT | {"subtitles": {"uz": []}}
    tube.files["words"] = json.dumps(WORDS).encode()
    source = await link(api, VIDEO, look=False)
    assert (source["reading"]["state"], source["name"], source["author"]) == ("done", "Suv aylanishi", "Maktab")
    assert (source["kind"], source["version"], source["duration_ms"]) == ("video", "2021-02-25", 6000)
    whole = await read(api, source["id"])
    # No passage goes over the border between two chapters.
    assert [(p["heading"], p["start_ms"], p["text"].strip()) for p in whole["passages"]] == [
        ("Kirish", 0, "Bugun suv aylanishini oʻrganamiz. Quyosh suvni bugʻlatadi."),
        ("Bulutlar", 4300, "Bulut paydo boʻladi."),
    ]
    # Neither its sound nor its picture was needed. That nobody has looked at it is said.
    assert tube.asked == ["about", "words"]
    assert source["gaps"] == [{"what": "time", "why": "not_seen", "count": 1, "ranges": [[0, 6000]], "names": []}]
    assert (source["sound"], source["original"]) == (False, False)


async def test_a_video_that_is_not_given_out(api: Api, tube: Tube) -> None:
    tube.failure = "[youtube] abcdefghijk: Private video. Sign in if you've been granted access to this video"
    source = await link(api, VIDEO)
    assert (source["reading"]["state"], source["reading"]["error"]) == ("failed", "video_unavailable")
    assert source["reading"]["detail"].startswith("Private video.")


@pytest.mark.parametrize(
    ("reason", "code"),
    [
        ("[youtube] abcdefghijk: Sign in to confirm you're not a bot", ErrorCode.SITE_REFUSED),
        ("[youtube] abcdefghijk: Unable to download webpage: Failed to resolve host", ErrorCode.SITE_UNREACHABLE),
        ("[youtube] abcdefghijk: Video unavailable", ErrorCode.VIDEO_UNAVAILABLE),
    ],
)
def test_why_a_video_cannot_be_read(reason: str, code: ErrorCode) -> None:
    assert youtube._failure(reason).code is code


@pytest.mark.parametrize(
    ("language", "typed", "automatic", "spoken", "chosen"),
    [
        ("ru", ["en", "ru"], "ru-orig", None, ("ru", True)),
        ("en-US", ["en-GB"], "en-US-orig", None, ("en-GB", True)),
        ("ru", [], "ru-orig", None, ("ru-orig", False)),
        # YouTube takes Uzbek for Turkish. What it wrote down then is worth nothing.
        ("tr", [], "tr-orig", None, None),
        ("ru", [], "ru-orig", "uz", None),
        ("ja", ["en", "de"], None, None, ("en", True)),
        ("de", [], "de-orig", None, ("de-orig", False)),
        (None, [], None, None, None),
    ],
)
def test_which_captions_are_the_best(
    language: str | None, typed: list[str], automatic: str | None, spoken: str | None, chosen: object
) -> None:
    video = Video("", None, None, 1000, (), language, tuple(typed), automatic)
    assert choose(video, spoken) == chosen


def test_captions_become_sentences() -> None:
    events = [
        {"tStartMs": 0, "dDurationMs": 9000, "id": 1},
        {
            "tStartMs": 4000,
            "dDurationMs": 3000,
            "segs": [
                {"utf8": "Разбираем"},
                {"utf8": " фотосинтез.", "tOffsetMs": 640},
                {"utf8": " Это", "tOffsetMs": 1200},
            ],
        },
        {"tStartMs": 6000, "dDurationMs": 100, "aAppend": 1, "segs": [{"utf8": "\n"}]},
        {"tStartMs": 6200, "dDurationMs": 1000, "segs": [{"utf8": "просто"}, {"utf8": " процесс", "tOffsetMs": 300}]},
        {"tStartMs": 12_000, "dDurationMs": 1000, "segs": [{"utf8": ">> [музыка] Дальше"}]},
    ]
    assert [(one.start_ms, one.text) for one in sentences_in({"events": events})] == [
        (4000, "Разбираем фотосинтез."),
        (5200, "Это просто процесс"),
        (12_000, "Дальше"),
    ]


def test_what_is_known_about_a_video() -> None:
    found = understand(
        ABOUT | {"automatic_captions": {"ab": [], "ru-orig": [], "uz": []}, "subtitles": {"live_chat": [], "ru": []}}
    )
    assert (found.automatic, found.typed) == ("ru-orig", ("ru",))
    assert found.chapters == (("Kirish", 0), ("Bulutlar", 4200))
    with pytest.raises(AppError):
        understand(ABOUT | {"duration": 90_000})
