"""Writes down single sentences, in a process of its own that stays for the next one.

It gets a line of JSON and the samples of the sound, and answers with a line of JSON. Nothing is kept.
"""

import json
import re
import sys
import zlib
from typing import Any

import ctranslate2  # type: ignore[import-untyped]
import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.tokenizer import Tokenizer

from ..speech.worker import RATE, SURE, Models, Samples, Span, speech_in

#: Whisper always looks at 30 seconds, which takes two seconds of work here. For a sentence, a window that is only a
#: little longer than what was said gives the same text in a quarter of the time. In a shorter one than the least,
#: it repeats single words. (Seconds.)
_SPARE = 2.5
_LEAST = 9.0
_LONGER = (15.0, 30.0)
_LONGEST = 30.0
#: With more at once, the Uzbek model begins to say the same thing again and again. (Seconds.)
_PIECE = 12.0
#: How sure the general model has to be to decide about the language alone.
_CERTAIN = 0.8
_LOOP = 2.2
#: The same syllables three times, one after another.
_STUCK = re.compile(r"\b(\w{2,6})(?:[-\s,]+\1){2,}", re.IGNORECASE)

#: Its own name is no word that the model would expect. For the Uzbek one, such a hint does harm.
_HINTS = {"en": " Argus."}

type Written = tuple[str, float]


def _window(length: float) -> float:
    return min(max(length + _SPARE, _LEAST), _LONGEST)


def _encoded(model: WhisperModel, audio: Samples, seconds: float) -> Any:
    count = int(seconds * RATE) // 320 * 320
    room = np.zeros(count, np.float32)
    room[: len(audio)] = audio[:count]
    features = model.feature_extractor(room, padding=0)[None, :, : count // 160].astype(np.float32)
    return model.model.encode(ctranslate2.StorageView.from_array(np.ascontiguousarray(features)))


def once(text: str) -> str:
    """Without the repetition, if a sentence or a word begins again from its start, as it may in a short window."""
    words = text.split()
    for size in (1, 2):
        said = [[word.strip(".,!?…").casefold() for word in words[i : i + size]] for i in range(0, len(words), size)]
        if len(said) > 1 and all(unit == said[0] for unit in said):
            return " ".join(words[-size:] if text[-1] in ".!?…" else words[:size]).rstrip(",")
    for start in range(3, len(words) - 1):
        again = words[start:]
        # The last word may have been cut off.
        if again[:-1] == words[: len(again) - 1] and words[(len(again) - 1) % start].startswith(again[-1]):
            return " ".join(words[:start])
    return text


def _read(model: WhisperModel, encoded: Any, seconds: float, language: str) -> Written:
    words = Tokenizer(model.hf_tokenizer, True, task="transcribe", language=language)
    most = min(224, int(seconds * 9) + 20)
    found = model.model.generate(
        encoded,
        [model.get_prompt(words, words.encode(_HINTS.get(language, "")), without_timestamps=True)],
        beam_size=3,
        return_scores=True,
        max_length=most,
    )[0]
    tokens = found.sequences_ids[0]
    # The end may lie within a letter.
    text = once(words.decode(tokens).rstrip("\ufffd").strip())
    raw = text.encode()
    # In a short window it sometimes says the same thing again and again.
    looping = bool(raw) and (len(raw) / len(zlib.compress(raw)) > _LOOP or len(tokens) >= most - 8)
    looping = looping or _STUCK.search(text) is not None
    return text, -10.0 if looping else float(found.scores[0])


def write_down(model: WhisperModel, audio: Samples, language: str) -> Written:
    length = len(audio) / RATE
    best: Written = ("", -10.0)
    for seconds in (_window(length), *(longer for longer in _LONGER if longer > _window(length))):
        found = _read(model, _encoded(model, audio, seconds), length, language)
        best = max(best, found, key=lambda one: one[1])
        if found[1] > SURE:
            break
    return best


def pieces(audio: Samples) -> list[Span]:
    """What is said, cut where somebody takes a breath, so that no piece is too long."""
    found: list[Span] = []
    for start, end in speech_in(audio, _PIECE):
        if found and end - found[-1][0] <= _PIECE * RATE:
            found[-1] = (found[-1][0], end)
        else:
            found.append((start, end))
    return found


def recognise(models: Models, audio: Samples, paths: dict[str, str], general: str | None) -> str:
    """Whisper takes Uzbek for Turkish or Hungarian. Where it is not certain, whoever is surest of its words wins."""
    length = len(audio) / RATE
    encoded: dict[str, Any] = {}

    def heard(path: str) -> Any:
        if path not in encoded:
            encoded[path] = _encoded(models[path], audio, _window(length))
        return encoded[path]

    if general is not None:
        found = models[general].model.detect_language(heard(general))[0]
        chances = {token.strip("<|>"): chance for token, chance in found}
        best: str = max(chances, key=lambda language: chances[language])
        if chances[best] >= _CERTAIN and paths.get(best) == general:
            return best
    if len(paths) == 1:
        return next(iter(paths))
    sure = {language: _read(models[path], heard(path), length, language)[1] for language, path in paths.items()}
    return max(sure, key=lambda language: sure[language])


def understand(models: Models, wanted: dict[str, Any], sound: bytes) -> dict[str, object]:
    paths: dict[str, str] = wanted["models"]
    language: str | None = wanted["language"]
    audio = np.frombuffer(sound, np.int16).astype(np.float32) / np.float32(32768)
    if not len(audio):
        # Only asked to be ready.
        for path in {paths[language]} if language else {*paths.values()}:
            models[path]
        return {"text": "", "language": None}
    speech = [audio[start:end] for start, end in pieces(audio[: int(_LONGEST * RATE)])]
    if not speech:
        return {"text": "", "language": None}
    language = language or recognise(models, speech[0], paths, wanted["general"])
    found = [write_down(models[paths[language]], piece, language) for piece in speech]
    fine = [text if sure > SURE and any(letter.isalnum() for letter in text) else "" for text, sure in found]
    # Whoever reads it should see that something between or after the rest was not understood.
    return {"text": " ".join(text or "…" for text in fine) if any(fine) else "", "language": language}


def main() -> None:
    source, sink = sys.stdin.buffer, sys.stdout.buffer
    # Nothing but answers may go there, whatever a library has to say.
    sys.stdout = sys.stderr
    models = Models(int(sys.argv[1]))
    while line := source.readline():
        wanted = json.loads(line)
        sound = source.read(wanted["bytes"])
        try:
            answer = understand(models, wanted, sound)
        except Exception as error:
            answer = {"trouble": f"{type(error).__name__}: {error}"[:300]}
        sink.write(json.dumps(answer, ensure_ascii=False).encode() + b"\n")
        sink.flush()


if __name__ == "__main__":
    main()
