"""Recordings and videos, with ffmpeg. It runs apart from everything else and sees only the file it works on."""

import asyncio
import json
import logging
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import sandbox
from ..errors import AppError, ErrorCode
from .moments import HEIGHT, STEP, WIDTH, Moment, choose
from .reading import line

log = logging.getLogger(__name__)

_PLACES = "/usr/bin:/usr/local/bin:/bin"
FFMPEG = shutil.which("ffmpeg", path=_PLACES)
FFPROBE = shutil.which("ffprobe", path=_PLACES)
PDFTOPPM = shutil.which("pdftoppm", path=_PLACES)

LONGEST_MS = 24 * 3600 * 1000
#: What the speech models want: one channel, 16,000 numbers of two bytes for each second.
RATE = 16_000
_MEMORY = 4 * 1024**3
_ONLY_FILES = ("-protocol_whitelist", "file,pipe")


@dataclass(frozen=True, slots=True)
class Media:
    duration_ms: int
    has_sound: bool
    has_picture: bool
    title: str | None
    author: str | None


def available() -> bool:
    return FFMPEG is not None and FFPROBE is not None


def _tool(path: str | None) -> str:
    if path is None:
        raise AppError(422, ErrorCode.NO_MEDIA_TOOLS)
    return path


async def _run(command: list[str], file: Path, *, patience: float, write: Path | None = None) -> bytes:
    apart = sandbox.apart(command, see=[file], write=write, memory=_MEMORY, seconds=int(patience))
    try:
        ended = await sandbox.run(sandbox.low_priority(apart) if patience > 60 else apart, patience=patience)
    except sandbox.TookTooLong:
        raise AppError(422, ErrorCode.FILE_DAMAGED, "reading the recording took too long") from None
    if ended.code != 0:
        raise AppError(422, ErrorCode.FILE_DAMAGED, f"ffmpeg ended with {ended.code}")
    return ended.output


async def probe(file: Path) -> Media:
    """What is in a recording, without reading all of it."""
    command = [_tool(FFPROBE), "-v", "error", *_ONLY_FILES, "-of", "json", "-show_format", "-show_streams", str(file)]
    found = json.loads(await _run(command, file, patience=60) or b"{}")
    streams = found.get("streams") or []
    about = found.get("format") or {}
    seconds = [about.get("duration"), *(stream.get("duration") for stream in streams)]
    lengths = [float(value) for value in seconds if value and re.fullmatch(r"\d+(\.\d+)?", str(value))]
    tags = {name.lower(): value for name, value in (about.get("tags") or {}).items()}
    duration = round(max(lengths, default=0) * 1000)
    if duration > LONGEST_MS:
        raise AppError(413, ErrorCode.FILE_TOO_LARGE, "longer than a day")
    return Media(
        duration_ms=duration,
        has_sound=any(stream.get("codec_type") == "audio" for stream in streams),
        # The cover of an album is a picture too, but nothing moves in it.
        has_picture=any(
            stream.get("codec_type") == "video" and not (stream.get("disposition") or {}).get("attached_pic")
            for stream in streams
        ),
        title=line(tags.get("title")),
        author=line(tags.get("artist") or tags.get("author")),
    )


def _patience(duration_ms: int) -> float:
    """Decoding is many times faster than listening, even on a slow computer."""
    return max(120.0, duration_ms / 1000 / 2)


async def keep_sound(file: Path, folder: Path, name: str, duration_ms: int) -> None:
    """A small copy of the sound, to listen to later: about 14 MB for an hour."""
    command = [_tool(FFMPEG), "-v", "error", "-nostdin", "-y", *_ONLY_FILES, "-i", str(file), "-map", "0:a:0", "-vn"]
    command += ["-ac", "1", "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", str(folder / name)]
    await _run(command, file, patience=_patience(duration_ms), write=folder)


async def write_samples(file: Path, folder: Path, name: str, duration_ms: int) -> None:
    """The sound as plain numbers, for a speech model."""
    command = [_tool(FFMPEG), "-v", "error", "-nostdin", "-y", *_ONLY_FILES, "-i", str(file), "-map", "0:a:0", "-vn"]
    command += ["-ac", "1", "-ar", str(RATE), "-f", "s16le", str(folder / name)]
    await _run(command, file, patience=_patience(duration_ms), write=folder)


# Moments of a video


async def moments(file: Path, duration_ms: int) -> tuple[list[Moment], int]:
    """What a video shows, one after the other: a slide, a scene. And how many more there are, if it is too much."""
    # Pictures that no other one builds on are left out, which nearly halves the work.
    command = [_tool(FFMPEG), "-v", "info", "-nostdin", "-skip_frame", "noref", *_ONLY_FILES, "-i", str(file)]
    now_and_then = f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{STEP - 0.05})'"
    command += ["-an", "-vf", f"{now_and_then},scale={WIDTH}:{HEIGHT}:flags=area,format=gray,showinfo"]
    command += ["-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    times: list[int] = []

    def note(text: bytes) -> None:
        if match := re.search(rb"Parsed_showinfo.* pts_time:\s*([\d.]+)", text):
            times.append(round(float(match[1]) * 1000))

    apart = sandbox.apart(command, see=[file], memory=_MEMORY, seconds=int(_patience(duration_ms)))
    try:
        ended = await sandbox.run(sandbox.low_priority(apart), patience=_patience(duration_ms), on_note=note)
    except sandbox.TookTooLong:
        return [], 0
    count = min(len(times), len(ended.output) // (WIDTH * HEIGHT))
    if ended.code != 0 or not count:
        log.info("No moments were found in a video: ffmpeg ended with %d", ended.code)
        return [], 0
    pictures = np.frombuffer(ended.output, np.uint8, count * WIDTH * HEIGHT).reshape(count, HEIGHT, WIDTH)
    return await asyncio.to_thread(choose, times[:count], pictures, duration_ms)


async def take_picture(file: Path, at_ms: int) -> bytes:
    """The picture of a video at one moment, as JPEG."""
    command = [_tool(FFMPEG), "-v", "error", "-nostdin", "-ss", f"{at_ms / 1000:.3f}", *_ONLY_FILES, "-i", str(file)]
    command += ["-an", "-frames:v", "1", "-vf", "scale='min(1600,iw)':-2", "-q:v", "3", "-f", "image2pipe"]
    command += ["-c:v", "mjpeg", "-"]
    return await _run(command, file, patience=60)


# Pages that are pictures


async def draw_page(file: Path, page: int) -> bytes:
    """One page of a PDF file as a picture that a model can read."""
    command = [_tool(PDFTOPPM), "-f", str(page), "-l", str(page), "-singlefile", "-scale-to", "1800"]
    command += ["-jpeg", "-jpegopt", "quality=82", str(file)]
    return await _run(command, file, patience=60)
