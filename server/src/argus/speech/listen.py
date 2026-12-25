"""Has a recording written down by `worker`, and makes sentences with their times out of what comes back."""

import json
import logging
import re
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import sandbox
from ..errors import AppError, ErrorCode
from ..files.media import RATE
from ..knowledge.passages import Said, sentences
from ..letters import uzbek
from ..schemas import OwnLanguage, SpeechPolicy
from .models import Found, in_use, installed

log = logging.getLogger(__name__)

#: What was heard so far, in the folder of the source until all of it has been written down.
NOTES = "heard.jsonl"
#: Speech that is given as one piece is cut into its sentences if it is longer than this. Milliseconds.
_LONG = 9000
#: Models that learned from subtitles write such lines where there is only music or silence.
_MADE_UP = re.compile(
    r"(?:редактор субтитров|корректор|субтитры (?:сделал|создавал|подогнал|делал)|dimatorzok|amara\.org"
    r"|продолжение следует|(?:спасибо|благодарю) за (?:просмотр|внимание)"
    r"|thank(?:s| you) (?:so much |very much )?for watching|subtitles by|please subscribe"
    r"|подпис\w+ на (?:мой |наш )?канал).{0,40}",
    re.I,
)

#: How much of the recording has been heard, or None as long as nothing has been.
type Report = Callable[[float | None], None]


@dataclass(slots=True)
class Heard:
    said: list[Said] = field(default_factory=list)
    #: uz, ru, en, or another code. None if nobody speaks.
    language: str | None = None
    #: From and to in milliseconds: something is said there, but nobody knows what.
    unclear: list[tuple[int, int]] = field(default_factory=list)


class Listener:
    def __init__(self, places: Sequence[Path]) -> None:
        #: Folders in which models are looked for.
        self._places = tuple(places)

    def models(self) -> list[Found]:
        return installed(self._places)

    async def listen(
        self,
        samples: Path,
        notes: Path,
        *,
        about: str,
        spoken: OwnLanguage | None,
        policy: SpeechPolicy,
        report: Report,
    ) -> Heard:
        """Everything that is said. What was written into `notes` before an interruption is not listened to again,
        as long as they are about the same recording.
        """
        models = self.models()
        chosen = in_use(models, policy)
        general = next((one for one in models if one.general), None)
        if spoken is not None:
            chosen = {language: one for language, one in chosen.items() if language == spoken}
        if not chosen:
            raise AppError(422, ErrorCode.NO_SPEECH_MODEL, spoken or "")
        total = _length_of(samples)
        paths = {language: str(one.path) for language, one in chosen.items()}
        written = _Notes(notes, json.dumps([about, total, spoken, sorted(paths.items())]))
        if not written.ended:
            wanted = {
                "samples": str(samples),
                "threads": sandbox.cores(),
                "models": paths,
                "general": str(general.path) if general and spoken is None else None,
                "language": written.language or spoken,
                "first": written.until,
            }
            see = {path for one in (*chosen.values(), *([general] if general else [])) for path in one.needs}
            report(written.until / total or None)

            def take(line: bytes) -> None:
                written.add(line)
                report(min(1.0, written.reached / total) or None)

            await _run([json.dumps(wanted)], [samples, *sorted(see)], take, total)
            if not written.ended:
                raise AppError(500, ErrorCode.INTERNAL, "listening ended too early")
        return understand(written.lines)


def _length_of(samples: Path) -> int:
    return max(1, samples.stat().st_size // 2 * 1000 // RATE)


async def _run(arguments: Sequence[str], see: Iterable[Path], take: Callable[[bytes], None], total_ms: int) -> None:
    command = sandbox.apart(sandbox.python("argus.speech.worker", *arguments), see=[*sandbox.python_paths(), *see])
    # On a slow computer it takes several times as long as the recording. Longer means that something hangs.
    patience = 600 + total_ms / 1000 * 12
    last: deque[bytes] = deque(maxlen=3)
    try:
        ended = await sandbox.run(sandbox.low_priority(command), patience=patience, on_line=take, on_note=last.append)
    except sandbox.TookTooLong:
        raise AppError(500, ErrorCode.INTERNAL, "listening took too long") from None
    if ended.code != 0:
        log.warning("The speech model ended with %d: %s", ended.code, b" ".join(last).decode("utf-8", "replace"))
        raise AppError(500, ErrorCode.INTERNAL, f"the speech model ended with {ended.code}")


class _Notes:
    """The lines of the worker, in a file as well, so that it can go on where it was."""

    def __init__(self, path: Path, key: str) -> None:
        self._path = path
        self.lines: list[dict[str, Any]] = []
        #: Everything up to here is finished, and how far the model is in what comes after it.
        self.until = 0
        self.reached = 0
        self.language: str | None = None
        self.ended = False
        known = path.read_text("utf-8").splitlines() if path.is_file() else []
        if known and known[0] == key:
            for line in known[1:]:
                self._read(line)
            # What came after the last finished piece is heard again.
            while self.lines and "until" not in self.lines[-1] and "language" not in self.lines[-1]:
                self.lines.pop()
        path.touch(mode=0o600)
        path.write_text("\n".join([key, *(json.dumps(line, ensure_ascii=False) for line in self.lines), ""]), "utf-8")

    def _read(self, text: str) -> None:
        try:
            line = json.loads(text)
        except ValueError:  # The last line, if writing it was interrupted.
            return
        self.lines.append(line)
        self.until = int(line.get("until", self.until))
        if "start" in line:
            self.reached = int(line["end"])
        self.reached = max(self.reached, self.until)
        self.language = line.get("language", self.language)
        self.ended = self.ended or ("end" in line and "start" not in line)

    def add(self, line: bytes) -> None:
        text = line.decode("utf-8", "replace").strip()
        if not text:
            return
        self._read(text)
        with self._path.open("a", encoding="utf-8") as file:
            file.write(text + "\n")


def understand(lines: Iterable[dict[str, Any]]) -> Heard:
    """Sentences with their times, without what models make up."""
    heard = Heard()
    for line in lines:
        if "language" in line:
            heard.language = line["language"]
        elif "unclear" in line:
            _join(heard.unclear, line["start"], line["end"])
        elif "said" in line:
            for one in in_sentences(line["start"], line["end"], _tidy(str(line["said"]), heard.language)):
                same = len(heard.said) > 1 and heard.said[-1].text == heard.said[-2].text == one.text
                if same:
                    _join(heard.unclear, one.start_ms, one.end_ms)
                elif not _MADE_UP.fullmatch(one.text.strip(" .!?…")):
                    heard.said.append(one)
    return heard


def _join(spans: list[tuple[int, int]], start: int, end: int) -> None:
    """Adds a span to others, together with the last one if there is hardly anything between them."""
    if spans and start - spans[-1][1] < 1000:
        spans[-1] = (spans[-1][0], max(end, spans[-1][1]))
    else:
        spans.append((start, end))


def _tidy(text: str, language: str | None) -> str:
    text = " ".join(text.split())
    return uzbek(text) if language == "uz" else text


def in_sentences(start: int, end: int, text: str) -> list[Said]:
    """Cuts a long piece into its sentences. Their times are estimated from how much of the text is before them."""
    parts = sentences(text) if end - start > _LONG else [(0, len(text))]
    if len(parts) < 2:
        return [Said(start, end, text)] if text else []
    share = (end - start) / len(text)
    edges = [start, *(start + round(begin * share) for begin, _ in parts[1:]), end]
    return [Said(edges[index], edges[index + 1], text[slice(*part)]) for index, part in enumerate(parts)]
