"""Says sentences with a natural voice, in a process of its own that stays for the next one.

It gets a line of JSON, and answers with a line of JSON and the samples of the sound.
"""

import ctypes
import json
import re
import sys
import unicodedata
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort  # type: ignore[import-untyped]
from numpy.typing import NDArray

type Samples = NDArray[np.float32]

# How espeak-ng says why a part of a text ends there. The numbers stand in its `speak_lib.h`.
_UTF8, _IPA = 1, 2
_SENTENCE = 0x80000
_ENDS = {0x80028: ".", 0x82028: "?", 0x8302D: "!", 0x41014: ", ", 0x4001E: ": ", 0x4101E: "; "}
_ALL_OF_IT = 0xFFFFF
#: It marks foreign words with their language: (en)…(ru).
_LANGUAGE = re.compile(r"\([a-z-]+\)")

#: The voice that works with letters knows no marks, so its pauses are made here. (Seconds)
_BREATHS = {",": 0.16, ";": 0.22, ":": 0.22, "–": 0.18, "—": 0.18, ".": 0.38, "?": 0.38, "!": 0.38, "…": 0.45}
_PARTS = re.compile(r"([^,;:.!?…–—]+)([,;:.!?…–—]*)")
#: Between two sentences of the others.
_BETWEEN = 0.2
#: As loud as this on average, and nowhere louder than that. (Of the loudest possible)
_LOUD = 0.13
_HIGHEST = 0.95
#: What a piece is slowed down or sped up in. (Seconds)
_WINDOW = 0.03


class Sounds:
    """Texts as espeak-ng would say them, written in the phonetic alphabet. The voices for Piper learned from that."""

    def __init__(self) -> None:
        self._library = ctypes.CDLL("libespeak-ng.so.1")
        self._library.espeak_TextToPhonemesWithTerminator.restype = ctypes.c_char_p
        if self._library.espeak_Initialize(1, 0, None, 0) <= 0:
            raise RuntimeError("espeak-ng does not start")

    def sentences(self, text: str, language: str) -> Iterator[str]:
        if self._library.espeak_SetVoiceByName(language.encode()) != 0:
            raise RuntimeError(f"espeak-ng does not know {language}")
        rest, why = ctypes.c_char_p(text.encode()), ctypes.c_int(0)
        said = ""
        while rest.value:
            part = self._library.espeak_TextToPhonemesWithTerminator(
                ctypes.byref(rest), _UTF8, _IPA, ctypes.byref(why)
            )
            said += _LANGUAGE.sub("", (part or b"").decode()) + _ENDS.get(why.value & _ALL_OF_IT, "")
            if why.value & _SENTENCE:
                yield said.strip()
                said = ""
        if said.strip():
            yield said.strip()


def numbers_of(sentence: str, signs: dict[str, list[int]]) -> list[int]:
    """Each sound as its number, with a "nothing" between every two, as the voice has learned it."""
    nothing = signs["_"]
    found = [*signs["^"], *nothing]
    for sign in unicodedata.normalize("NFD", sentence):
        if sign in signs:
            found += [*signs[sign], *nothing]
    return [*found, *signs["$"]]


def parts_of(text: str) -> list[tuple[str, float]]:
    """What is said in one go, and how long the pause after it is."""
    found = []
    for words, marks in _PARTS.findall(text):
        if words.strip():
            found.append((words.strip(), max((_BREATHS[mark] for mark in marks), default=0.0)))
    return found


def paced(sound: Samples, speed: float, rate: int) -> Samples:
    """Faster or slower at the same height: pieces that overlap are laid closer together or further apart, each where
    it fits best onto what is there already.
    """
    size = int(_WINDOW * rate) // 2 * 2
    half, reach = size // 2, size // 4
    if abs(speed - 1) < 0.02 or len(sound) < 3 * size:
        return sound
    shape = np.hanning(size + 1)[:-1].astype(np.float32)
    count = int((len(sound) - size - reach) / (half * speed))
    made = np.zeros(count * half + size, np.float32)
    place = 0
    for step in range(count):
        wanted = int(step * half * speed)
        if step:
            # Where the piece before would have gone on by itself.
            goes_on = sound[place + half : place + half + half]
            first = max(0, wanted - reach)
            around = sound[first : wanted + reach + half]
            place = first + int(np.argmax(np.correlate(around, goes_on, "valid")))
        else:
            place = wanted
        made[step * half : step * half + size] += sound[place : place + size] * shape
    return made


class Mouth:
    def __init__(self, threads: int) -> None:
        self._threads = threads
        self._models: dict[str, ort.InferenceSession] = {}
        self._signs: dict[str, dict[str, Any]] = {}
        self._sounds: Sounds | None = None

    def _model(self, path: str) -> ort.InferenceSession:
        if path not in self._models:
            options = ort.SessionOptions()
            options.intra_op_num_threads = self._threads
            options.log_severity_level = 3
            self._models[path] = ort.InferenceSession(path, options, providers=["CPUExecutionProvider"])
        return self._models[path]

    def _known(self, path: str) -> dict[str, Any]:
        if path not in self._signs:
            self._signs[path] = json.loads(Path(path).read_text())
        return self._signs[path]

    def piper(self, model: str, signs: str, text: str, speed: float) -> tuple[list[Samples], int]:
        voice, known = self._model(model), self._known(signs)
        self._sounds = self._sounds or Sounds()
        rate, how = int(known["audio"]["sample_rate"]), known["inference"]
        scales = np.array([how["noise_scale"], how["length_scale"] / speed, how["noise_w"]], np.float32)
        said: list[Samples] = []
        for sentence in self._sounds.sentences(text, known["espeak"]["voice"]):
            numbers = np.array([numbers_of(sentence, known["phoneme_id_map"])], np.int64)
            given = {"input": numbers, "input_lengths": np.array([numbers.shape[1]], np.int64), "scales": scales}
            said += [voice.run(None, given)[0].reshape(-1), _silence(_BETWEEN / speed, rate)]
        return said, rate

    def letters(self, model: str, signs: str, text: str, speed: float) -> tuple[list[Samples], int]:
        voice, known, rate = self._model(model), self._known(signs), 16_000
        said: list[Samples] = []
        for words, pause in parts_of(text.lower()):
            numbers = [known[letter] for letter in " ".join(words.split()) if letter in known]
            if not numbers:
                continue
            row = np.zeros((1, 2 * len(numbers) + 1), np.int64)
            row[0, 1::2] = numbers
            sound = voice.run(["waveform"], {"input_ids": row, "attention_mask": np.ones_like(row)})[0].reshape(-1)
            said += [paced(sound, speed, rate), _silence(pause / speed, rate)]
        return said, rate


def _silence(seconds: float, rate: int) -> Samples:
    return np.zeros(int(seconds * rate), np.float32)


def even(said: Sequence[Samples]) -> bytes:
    """All of it, with the same loudness for every voice and sentence, as 16-bit samples."""
    sound = np.concatenate([*said, np.zeros(1, np.float32)])
    top = float(np.abs(sound).max())
    if top < 0.01:
        return bytes(2 * len(sound))
    # Pauses say nothing about how loud somebody speaks.
    spoken = float(np.sqrt(np.mean(np.square(sound[np.abs(sound) > top / 30]))))
    made: bytes = (sound * min(_LOUD / spoken, _HIGHEST / top) * 32767).astype(np.int16).tobytes()
    return made


def main() -> None:
    source, sink = sys.stdin.buffer, sys.stdout.buffer
    # Nothing but answers may go there, whatever a library has to say.
    sys.stdout = sys.stderr
    mouth = Mouth(int(sys.argv[1]))
    while line := source.readline():
        wanted = json.loads(line)
        source.read(wanted["bytes"])
        sound = b""
        try:
            say = mouth.piper if wanted["kind"] == "piper" else mouth.letters
            said, rate = say(wanted["model"], wanted["signs"], wanted["text"], wanted["speed"])
            sound = even(said)
            answer: dict[str, object] = {"rate": rate, "bytes": len(sound)}
        except Exception as error:
            answer = {"trouble": f"{type(error).__name__}: {error}"[:300], "bytes": 0}
        sink.write(json.dumps(answer, ensure_ascii=False).encode() + b"\n" + sound)
        sink.flush()


if __name__ == "__main__":
    main()
