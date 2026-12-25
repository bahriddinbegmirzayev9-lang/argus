"""Videos on YouTube: what is said in them, and if necessary their sound and their picture. yt-dlp reads them.

It runs apart from everything else and sees the network, but nothing of this computer. It asks for what the site
shows to everybody: without a login, without cookies, and without pretending to be somebody else. If YouTube does
not give a video out, that is reported, and nobody tries to get around it.
"""

import json
import logging
import re
import shutil
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal

from .. import sandbox
from ..errors import AppError, ErrorCode
from ..files.media import LONGEST_MS
from ..files.reading import line as one_line
from ..knowledge.passages import Said

log = logging.getLogger(__name__)

type Report = Callable[[float], None]
type Wanted = Literal["sound", "picture"]

_ABOUT = "about.json"
_LARGEST = "3G"
_FORMATS: dict[Wanted, str] = {
    # Speech needs no more than this. "drc" is a version with a changed volume.
    "sound": "ba[format_id!*=drc][abr<=80]/ba[format_id!*=drc]/ba/b[height<=480]/b",
    # Large enough to read a slide.
    "picture": "bv[height<=480][vcodec^=vp]/bv[height<=480][vcodec^=avc]/bv[height<=480]/b[height<=480]/b",
}
#: YouTube does not understand Uzbek. It takes it for one of these, and what it writes down then is of no use.
_MISTAKEN = frozenset({"uz", "tr", "az", "kk", "ky", "tk", "tt", "ba", "ug"})
_OWN = ("uz", "ru", "en")

_REFUSED = re.compile(r"not a bot|captcha|HTTP Error 4(?:03|29)", re.I)
_UNREACHABLE = re.compile(r"resolve|timed out|connection|network|HTTP Error 5\d\d|getaddrinfo", re.I)

#: Sounds that are not words, and marks for another speaker.
_NOISE = re.compile(r"\[[^\]]*\]|♪[^♪]*♪?|^\s*(?:>>|-)\s*|>>")
_ENDED = re.compile(r"[.!?…][\"'»”)]*$")
#: Milliseconds of silence after which something new begins, and the longest sentence, in characters.
_PAUSE = 1200
_LONGEST = 320


@dataclass(frozen=True, slots=True)
class Video:
    title: str
    author: str | None
    #: The day, as in 2026-12-23.
    published: str | None
    duration_ms: int
    #: Titles and the moments at which they begin.
    chapters: tuple[tuple[str, int], ...]
    #: What is spoken, as far as YouTube knows.
    language: str | None
    #: Languages in which somebody typed what is said.
    typed: tuple[str, ...]
    #: Whether YouTube itself has written it down.
    automatic: str | None


@dataclass(frozen=True, slots=True)
class Captions:
    said: list[Said]
    language: str


@cache
def _runtime() -> tuple[str, Path] | None:
    """YouTube's page has small programs in it that have to be run. yt-dlp needs one of these for them."""
    home = Path.home()
    places = f"/usr/bin:/usr/local/bin:{home / '.deno/bin'}"
    for name in ("deno", "node"):
        if found := shutil.which(name, path=places):
            return name, Path(found).resolve()
    return None


def available() -> bool:
    return _runtime() is not None


async def _run(arguments: Sequence[str], place: Path, *, patience: float, report: Report | None = None) -> bytes:
    runtime = _runtime()
    if runtime is None:
        raise AppError(422, ErrorCode.NO_MEDIA_TOOLS, "node or deno")
    name, program = runtime
    command = ["--ignore-config", "--no-cache-dir", "--no-playlist", "--no-warnings", "--socket-timeout", "20"]
    command += ["--js-runtimes", f"{name}:{program}", "--retries", "3", "--max-filesize", _LARGEST]
    see = [*sandbox.python_paths(), *([] if program.is_relative_to("/usr") else [program])]
    apart = sandbox.apart(
        sandbox.python("yt_dlp", *command, "-P", str(place), *arguments), see=see, write=place, network=True
    )
    errors: list[str] = []

    def note(text: bytes) -> None:
        if text.startswith(b"ERROR:"):
            errors.append(text[6:].decode("utf-8", "replace").strip())

    def progress(text: bytes) -> None:
        done, _, total = text.decode("ascii", "replace").strip().partition("/")
        if report and done.isdigit() and re.fullmatch(r"\d+(?:\.\d+)?", total) and float(total) > 0:
            report(min(1.0, int(done) / float(total)))

    try:
        ended = await sandbox.run(apart, patience=patience, on_line=progress if report else None, on_note=note)
    except sandbox.TookTooLong:
        raise AppError(504, ErrorCode.SITE_UNREACHABLE, "it took too long") from None
    if ended.code != 0:
        reason = errors[-1] if errors else f"yt-dlp ended with {ended.code}"
        log.info("YouTube did not give out a video: %s", reason)
        raise _failure(reason)
    return ended.output


def _failure(reason: str) -> AppError:
    detail = re.sub(r"^\[youtube\]\s+(?:[\w-]{11}:\s*)?", "", reason)[:200]
    if _REFUSED.search(reason):
        return AppError(502, ErrorCode.SITE_REFUSED, detail)
    if _UNREACHABLE.search(reason):
        return AppError(502, ErrorCode.SITE_UNREACHABLE, detail)
    return AppError(404, ErrorCode.VIDEO_UNAVAILABLE, detail)


async def look_up(address: str, place: Path) -> Video:
    """What YouTube says about a video. It is kept in `place` for the other questions."""
    output = await _run(["--dump-single-json", "--skip-download", address], place, patience=90)
    about = json.loads(output)
    if about.get("live_status") in ("is_live", "is_upcoming", "post_live"):
        raise AppError(404, ErrorCode.VIDEO_UNAVAILABLE, "it is still live, or has not begun")
    (place / _ABOUT).write_bytes(output)
    return understand(about)


def understand(about: dict[str, Any]) -> Video:
    duration = round(float(about.get("duration") or 0) * 1000)
    if duration > LONGEST_MS:
        raise AppError(413, ErrorCode.FILE_TOO_LARGE, "longer than a day")
    day = str(about.get("upload_date") or "")
    # A translation by a machine is on offer for each language. Only the one marked like this is what was heard.
    heard = next((name for name in about.get("automatic_captions") or {} if name.endswith("-orig")), None)
    chapters = [
        (one_line(chapter.get("title")), round(float(chapter.get("start_time") or 0) * 1000))
        for chapter in about.get("chapters") or []
    ]
    return Video(
        title=one_line(about.get("title")) or "YouTube",
        author=one_line(about.get("channel") or about.get("uploader")),
        published=f"{day[:4]}-{day[4:6]}-{day[6:]}" if re.fullmatch(r"\d{8}", day) else None,
        duration_ms=duration,
        chapters=tuple((title, start) for title, start in chapters if title),
        language=str(about["language"]) if about.get("language") else None,
        typed=tuple(name for name in about.get("subtitles") or {} if name != "live_chat"),
        automatic=heard,
    )


def choose(video: Video, spoken: str | None) -> tuple[str, bool] | None:
    """The captions that say best what is said, and whether somebody typed them. None: better listen to it."""
    language = spoken or _main(video.language)

    def typed(wanted: str | None) -> str | None:
        return next((name for name in video.typed if wanted and _main(name) == wanted), None)

    if found := typed(language):
        return found, True
    heard = _main(video.automatic.removesuffix("-orig")) if video.automatic else None
    if video.automatic and heard not in _MISTAKEN and spoken in (None, heard):
        return video.automatic, False
    # A translation that somebody typed is worth more than nothing, but less than the words themselves.
    found = next((name for wanted in _OWN if (name := typed(wanted))), None)
    return (found, True) if found else None


def _main(language: str | None) -> str | None:
    """ "en-US" is English."""
    return language.partition("-")[0].lower() if language else None


async def captions(video: Video, place: Path, spoken: str | None) -> Captions | None:
    chosen = choose(video, spoken)
    if chosen is None:
        return None
    name, typed = chosen
    options = ["--load-info-json", str(place / _ABOUT), "--skip-download", "--sub-format", "json3"]
    options += ["--write-subs" if typed else "--write-auto-subs", "--sub-langs", re.escape(name)]
    try:
        await _run([*options, "-o", "words.%(ext)s"], place, patience=90)
    except AppError as error:
        log.info("Captions could not be fetched: %s", error)
        return None
    file = _made(place, "words")
    said = sentences_in(json.loads(file.read_bytes())) if file else []
    return Captions(said, _main(name.removesuffix("-orig")) or "") if said else None


async def fetch(video: Video, wanted: Wanted, place: Path, report: Report) -> Path:
    """The sound or the picture, as a file in `place`."""
    options = ["--load-info-json", str(place / _ABOUT), "-f", _FORMATS[wanted], "-o", f"{wanted}.%(ext)s"]
    template = "download:%(progress.downloaded_bytes)s/%(progress.total_bytes,progress.total_bytes_estimate)s"
    options += ["--no-part", "--no-mtime", "--fixup", "never", "--newline", "--progress", "--quiet"]
    await _run([*options, "--progress-template", template], place, patience=3600, report=report)
    file = _made(place, wanted)
    if file is None:
        raise AppError(413, ErrorCode.FILE_TOO_LARGE)
    return file


def _made(place: Path, name: str) -> Path | None:
    return next(iter(sorted(place.glob(f"{name}.*"))), None)


# Captions


def sentences_in(captions: dict[str, Any]) -> list[Said]:
    """Captions are cut to fit the screen. This puts their words together to sentences again."""
    words = list(_words(captions.get("events") or []))
    found: list[Said] = []
    text = ""
    start = 0
    for index, (at, until, word) in enumerate(words):
        if not text:
            start = at
        text += (" " if text else "") + word
        following = words[index + 1][0] if index + 1 < len(words) else None
        if following is None or _ENDED.search(word) or following - until >= _PAUSE or len(text) >= _LONGEST:
            found.append(Said(start, max(start, min(until, following or until)), text))
            text = ""
    return found


def _words(events: Iterable[dict[str, Any]]) -> Iterable[tuple[int, int, str]]:
    """Each word, when it begins, and when it has been said at the latest."""
    for event in events:
        at, length = int(event.get("tStartMs") or 0), int(event.get("dDurationMs") or 0)
        parts = [(int(part.get("tOffsetMs") or 0), str(part.get("utf8") or "")) for part in event.get("segs") or []]
        line = _NOISE.sub(" ", "".join(text for _, text in parts))
        if not line.strip():
            continue
        if len(parts) == 1:  # Typed: the words of a line share its time.
            words = line.split()
            step = length / len(words)
            yield from ((at + round(n * step), at + round((n + 1) * step), word) for n, word in enumerate(words))
            continue
        for index, (offset, text) in enumerate(parts):
            ends = parts[index + 1][0] if index + 1 < len(parts) else min(length, offset + 600)
            for word in _NOISE.sub(" ", text).split():
                yield at + offset, at + max(ends, offset), word
