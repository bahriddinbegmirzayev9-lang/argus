"""Writes down what is said in a recording, in a process of its own.

It gets nothing but the samples of the sound, 16,000 numbers for each second, and the models. For everything it finds
out it writes a line of JSON at once, so an interruption costs a minute and not an hour:

    {"language": "uz", "model": "…"}           what is spoken, and which model writes it down
    {"said": "…", "start": 1200, "end": 5400}  a sentence or more, with its place in milliseconds
    {"unclear": true, "start": …, "end": …}    something is said there, but the model is not sure what
    {"until": 28000}                           everything before this moment is done
    {"end": true}
"""

import json
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.feature_extractor import FeatureExtractor
from faster_whisper.vad import VadOptions, get_speech_timestamps
from numpy.typing import NDArray

type Samples = NDArray[np.float32]
#: From and to, counted in samples.
type Span = tuple[int, int]

RATE = 16_000
#: Seconds that are in memory at once.
_BLOCK = 600
#: The models look at 30 seconds at a time, however little of it is filled.
_WINDOW = 28
#: Seconds. In a longer silence there is nothing to find, but models like to make something up.
_SILENCE = 2.5
#: Milliseconds of silence between two words that are enough to cut there.
_BREATH = 400
#: How sure a model has to be of its words: the mean logarithm of their probability. A model that is told the wrong
#: language is below this, and one that guesses far below.
SURE = -1.0
#: A text that can be packed this well says the same thing again and again.
_LOOP = 2.4
#: Recognising a language by itself is enough if the model is this sure.
_CERTAIN = 0.8
#: Seconds of speech that are enough to compare how well models understand it, and what is a clear difference.
_TASTE = 12
_CLEAR = 0.2


def say(**line: object) -> None:
    print(json.dumps(line, ensure_ascii=False), flush=True)


class Models:
    """The models, each loaded when it is needed for the first time."""

    def __init__(self, threads: int) -> None:
        self._threads = threads
        self._loaded: dict[str, WhisperModel] = {}

    def __getitem__(self, path: str) -> WhisperModel:
        if path not in self._loaded:
            model = WhisperModel(
                path, device="cpu", compute_type="int8", cpu_threads=self._threads, local_files_only=True
            )
            # Some models come with the settings of another one.
            if model.feature_extractor.mel_filters.shape[0] != model.model.n_mels:
                model.feature_extractor = FeatureExtractor(feature_size=model.model.n_mels)
            self._loaded[path] = model
        return self._loaded[path]

    def only(self, path: str) -> WhisperModel:
        """The one that is needed from now on. The others make room."""
        self._loaded = {path: self[path]}
        return self._loaded[path]


def take(file: Path, start: int, count: int) -> Samples:
    found = np.fromfile(file, dtype=np.int16, count=count, offset=start * 2)
    return found.astype(np.float32) / np.float32(32768)


def speech_in(audio: Samples, longest: float = _WINDOW) -> list[Span]:
    """Where somebody speaks. No part of it is longer than a window, or than the seconds that are given."""
    options = VadOptions(max_speech_duration_s=longest, min_silence_duration_ms=_BREATH, speech_pad_ms=200)
    return [(part["start"], part["end"]) for part in get_speech_timestamps(audio, options)]


def windows(speech: Sequence[Span]) -> list[Span]:
    """Puts together what belongs together and fits into one window."""
    found: list[Span] = []
    for start, end in speech:
        if found and end - found[-1][0] <= _WINDOW * RATE and start - found[-1][1] <= _SILENCE * RATE:
            found[-1] = (found[-1][0], end)
        else:
            found.append((start, end))
    return found


def all_windows(file: Path, first: int = 0) -> Iterator[tuple[int, Samples]]:
    """Everything that is said, piece by piece, with the place at which each piece begins."""
    total = file.stat().st_size // 2
    at = first
    while at < total:
        audio = take(file, at, _BLOCK * RATE)
        speech = speech_in(audio)
        following = at + len(audio)
        # What reaches to the end of a block may go on after it, so it belongs to the next one.
        if following < total and len(speech) > 1 and speech[-1][1] >= len(audio) - RATE:
            following = at + speech.pop()[0]
        for start, end in windows(speech):
            yield at + start, audio[start:end]
        at = following


def samples_of(file: Path) -> list[Samples]:
    """A few places at which somebody speaks, from all over the recording."""
    total = file.stat().st_size // 2
    length = 60 * RATE
    found: list[Samples] = []
    if total > 4 * length:
        for share in (0.1, 0.4, 0.7):
            audio = take(file, int(total * share), length)
            longest = max(windows(speech_in(audio)), key=lambda span: span[1] - span[0], default=(0, 0))
            if longest[1] - longest[0] > 3 * RATE:
                found.append(audio[slice(*longest)])
    if not found:
        found = [audio for _, (_, audio) in zip(range(2), all_windows(file), strict=False)]
    return found


def write_down(model: WhisperModel, audio: Samples, language: str, *, careful: bool = True) -> list[Any]:
    segments, _ = model.transcribe(
        audio,
        language=language,
        beam_size=5 if careful else 1,
        # If the first try is not convincing, once more with some variety. More tries only cost time.
        temperature=[0.0, 0.3] if careful else 0.0,
        # Told the wrong language, a model can go on and on.
        max_new_tokens=None if careful else 100,
        condition_on_previous_text=False,
        vad_filter=False,
    )
    return list(segments)


def how_sure(model: WhisperModel, audio: Samples, language: str) -> float:
    found = write_down(model, audio[: _TASTE * RATE], language, careful=False)
    weights = sum(segment.end - segment.start for segment in found)
    if weights <= 0:
        return -10.0
    return float(sum(segment.avg_logprob * (segment.end - segment.start) for segment in found) / weights)


def recognise(models: Models, samples: Sequence[Samples], paths: dict[str, str], general: str | None) -> str:
    """Which language is spoken: one of those in `paths`, or another one that the general model knows.

    Whisper by itself often takes Uzbek for Turkish or Hungarian. So unless it is certain, the models of all
    languages write down the same piece, and the one that is most sure of its words is right.
    """
    guessed, chance = guess(models[general], samples) if general else (None, 0.0)
    if guessed and chance >= _CERTAIN and paths.get(guessed) == general:
        return guessed
    able = dict(paths)
    if general and guessed and guessed not in paths and chance >= 0.3:
        able[guessed] = general
    if len(able) < 2:
        return next(iter(able))
    sure: dict[str, float] = {}
    for audio in samples[:2]:
        for language, path in able.items():
            # Another language has to be clearly better, because the user's own ones are far more likely.
            doubt = 0.0 if language in paths else 0.1
            sure[language] = sure.get(language, 0.0) + how_sure(models[path], audio, language) - doubt
        first, second = sorted(sure.values(), reverse=True)[:2]
        if first - second > _CLEAR:
            break
    return max(sure, key=lambda key: sure[key])


def guess(model: WhisperModel, samples: Sequence[Samples]) -> tuple[str, float]:
    """The most likely language, and how likely it is over all samples."""
    chances: dict[str, float] = {}
    for audio in samples:
        _, _, probabilities = model.detect_language(audio)
        for language, chance in probabilities:
            chances[language] = chances.get(language, 0.0) + chance / len(samples)
    best = max(chances, key=lambda key: chances[key])
    return best, chances[best]


def is_doubtful(segment: Any) -> bool:
    return bool(
        segment.avg_logprob < SURE
        or segment.compression_ratio > _LOOP
        or (segment.no_speech_prob > 0.6 and segment.avg_logprob < -0.7)
    )


def tell(segments: Sequence[Any], offset: int, length: int) -> None:
    """What was found in one window, with times that fit into it and follow each other."""
    base = round(offset / RATE * 1000)
    most = round(length / RATE * 1000)
    starts = [min(max(round(segment.start * 1000), 0), most) for segment in segments]
    ends = [min(max(round(segment.end * 1000), start), most) for segment, start in zip(segments, starts, strict=True)]
    ends = [min(end, following) for end, following in zip(ends, [*starts[1:], most], strict=False)]
    for segment, start, end in zip(segments, starts, ends, strict=True):
        place = {"start": base + start, "end": base + max(start, end)}
        if is_doubtful(segment):
            say(unclear=True, **place)
        elif any(letter.isalnum() for letter in segment.text):
            say(said=segment.text.strip(), **place)


def main() -> None:
    wanted = json.loads(sys.argv[1])
    file, models = Path(wanted["samples"]), Models(int(wanted["threads"]))
    paths: dict[str, str] = wanted["models"]
    general: str | None = wanted["general"]
    language: str | None = wanted["language"]
    if language is None:
        samples = samples_of(file)
        if not samples:
            say(end=True)
            return
        language = recognise(models, samples, paths, general)
    path = paths.get(language) or general
    if path is None:
        raise SystemExit(3)
    say(language=language, model=path)
    model = models.only(path)
    first = int(wanted["first"]) * RATE // 1000
    for offset, audio in all_windows(file, first):
        tell(write_down(model, audio, language), offset, len(audio))
        say(until=round((offset + len(audio)) / RATE * 1000))
    say(end=True)


if __name__ == "__main__":
    main()
