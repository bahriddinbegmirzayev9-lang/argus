"""Hears what the user says to it, and says what it answers.

Everything happens on this computer. Neither the sound nor its text is written down here. What becomes of the text is
decided by the page: it is a message like any other, or nothing.
"""

import asyncio
import time
from functools import partial
from pathlib import Path

from .. import choices, journal, sandbox
from ..db import Database
from ..errors import AppError, ErrorCode
from ..schemas import Heard, OwnLanguage, Say, VoiceState
from ..speech.listen import Listener
from ..speech.models import LANGUAGES, USUAL, in_use
from . import voices
from .cyrillic import cyrillic
from .helper import Helper
from .natural import SOURCE, Natural, NaturalVoices, find
from .words import uzbek

_RATE = 16_000
#: The page cuts earlier. (Seconds.)
_LONGEST = 31


class Voice:
    def __init__(self, database: Database, listener: Listener, models: Path) -> None:
        self._database = database
        self._listener = listener
        self._ears = Helper("argus.voice.ears", str(sandbox.cores()))
        self._mouth = Helper("argus.voice.mouth", str(sandbox.cores()))
        self.natural = NaturalVoices(models / "voices", self._note)

    async def look(self) -> VoiceState:
        policy = await self._database.run(lambda db: choices.read(db, USUAL))
        used = in_use(await asyncio.to_thread(self._listener.models), policy)
        return VoiceState(
            apart=sandbox.available(),
            hears={language: used[language].model.label if language in used else None for language in LANGUAGES},
            # The Russian and the English one need its help as well.
            voices=[*self.natural.look(), *voices.SIMPLE] if voices.ESPEAK else [],
        )

    async def _note(self, voice: Natural) -> None:
        details = [("size", None, str(voice.size)), ("origin", None, SOURCE)]
        await self._database.run(
            partial(journal.write, actor="user", action="model_installed", subject=voice.id, details=details)
        )

    async def hear(self, sound: bytes, language: OwnLanguage | None) -> Heard:
        """What was said. Without any sound, it only gets ready."""
        began = time.monotonic()
        if len(sound) % 2 or len(sound) > _LONGEST * _RATE * 2:
            raise AppError(422, ErrorCode.INVALID, "sound")
        if not sandbox.available():
            raise AppError(503, ErrorCode.NO_SANDBOX)
        policy = await self._database.run(lambda db: choices.read(db, USUAL))
        models = await asyncio.to_thread(self._listener.models)
        used = {key: one for key, one in in_use(models, policy).items() if language in (None, key)}
        if not used:
            raise AppError(422, ErrorCode.NO_SPEECH_MODEL, language or "")
        general = next((one for one in models if one.general), None) if language is None else None
        answer = await self._ears.ask(
            {
                "models": {key: str(one.path) for key, one in used.items()},
                "general": str(general.path) if general else None,
                "language": language,
            },
            sound,
            see={path for one in (*used.values(), *([general] if general else [])) for path in one.needs},
            patience=90,
        )
        return Heard(text=answer["text"], language=answer["language"], ms=round((time.monotonic() - began) * 1000))

    async def say(self, wanted: Say) -> bytes:
        """The sound of a sentence or a few, as a WAV file. Without any text, it only gets ready."""
        natural = find(wanted.voice)
        if natural is not None and not self.natural.is_here(natural):
            raise AppError(404, ErrorCode.NO_VOICE)
        voice = natural or next((one for one in voices.SIMPLE if one.id == wanted.voice), None)
        if voice is None or voices.ESPEAK is None:
            raise AppError(404, ErrorCode.NO_VOICE)
        if not sandbox.available():
            raise AppError(503, ErrorCode.NO_SANDBOX)
        text = uzbek(wanted.text) if voice.language == "uz" else wanted.text
        if natural is None:
            return await voices.simple(voice.id, text, wanted.speed) if text else voices.wave_of(b"", _RATE)
        place = self.natural.place(natural)
        said = await self._mouth.ask(
            {
                "kind": natural.kind,
                "model": str(place / natural.model.name),
                "signs": str(place / natural.signs.name),
                "text": cyrillic(text) if natural.kind == "letters" else text,
                "speed": wanted.speed,
            },
            see=[place],
            patience=90,
        )
        return voices.wave_of(said["sound"], said["rate"])

    async def close(self) -> None:
        await self.natural.close()
        await self._ears.end()
        await self._mouth.end()
