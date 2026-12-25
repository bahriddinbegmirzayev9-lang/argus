"""The natural voices: learned from people who read aloud. They are fetched when the user asks for them.

The Russian and the English one were made for Piper, the Uzbek one comes out of a project of Meta for a thousand
languages. All of them run on this computer, apart from everything else.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..errors import AppError, ErrorCode
from ..exactly import Exact, bring
from ..schemas import Installation, OwnLanguage, VoiceInfo

log = logging.getLogger(__name__)

SOURCE = "huggingface.co"
_PIPER = "https://huggingface.co/rhasspy/piper-voices/resolve/97f2183611472245675bc257b5849a85ad0e853e"
_UZBEK = (
    "https://huggingface.co/davron112/mms-tts-uzbek-girl-cyrl-onnx/resolve/f81775a7279f9f5b8ec9904156abe75730af2182"
)


@dataclass(frozen=True, slots=True)
class Natural:
    id: str
    language: OwnLanguage
    name: str | None
    sounds: Literal["woman", "man"]
    license: str
    #: How its text is prepared: with the sounds that espeak-ng gives, or with Cyrillic letters.
    kind: Literal["piper", "letters"]
    model: Exact
    #: Which numbers the model has for sounds or letters.
    signs: Exact

    @property
    def folder(self) -> str:
        return self.id.replace("/", "-")

    @property
    def size(self) -> int:
        return self.model.size + self.signs.size


NATURAL = (
    Natural(
        id="natural/uz-girl",
        language="uz",
        name=None,
        sounds="woman",
        license="CC-BY-NC-4.0",
        kind="letters",
        model=Exact(
            "model.onnx",
            f"{_UZBEK}/onnx/model.onnx",
            114_291_987,
            "sha256:b26e607c4be29c6adf59eeb59a368be210a0352c53b7204af531cdb8d55ecd69",
        ),
        signs=Exact(
            "vocab.json",
            f"{_UZBEK}/vocab.json",
            526,
            "sha256:90a9d8dff52f09a5e004ceb0e2d7d89b74f1828470a7b0fbbc5fd98d196aed30",
        ),
    ),
    Natural(
        id="natural/ru-irina",
        language="ru",
        name="Irina",
        sounds="woman",
        license="MIT",
        kind="piper",
        model=Exact(
            "model.onnx",
            f"{_PIPER}/ru/ru_RU/irina/medium/ru_RU-irina-medium.onnx",
            63_221_984,
            "sha256:4b728cb782e535c3042df35a7f29c08a720e72ceb3ad681d5bc786db4011fadd",
        ),
        signs=Exact(
            "model.onnx.json",
            f"{_PIPER}/ru/ru_RU/irina/medium/ru_RU-irina-medium.onnx.json",
            6_142,
            "sha256:f525573fbc96f2f8c07cb4a1299496bd1aee3b807c81a27f408a6a282310491f",
        ),
    ),
    Natural(
        id="natural/en-lessac",
        language="en",
        name="Lessac",
        sounds="woman",
        license="MIT",
        kind="piper",
        model=Exact(
            "model.onnx",
            f"{_PIPER}/en/en_US/lessac/medium/en_US-lessac-medium.onnx",
            63_201_294,
            "sha256:5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f",
        ),
        signs=Exact(
            "model.onnx.json",
            f"{_PIPER}/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json",
            4_885,
            "sha256:efe19c417bed055f2d69908248c6ba650fa135bc868b0e6abb3da181dab690a0",
        ),
    ),
)


def find(voice_id: str) -> Natural | None:
    return next((voice for voice in NATURAL if voice.id == voice_id), None)


class NaturalVoices:
    """Which of them are here, and fetching them."""

    def __init__(self, folder: Path, installed: Callable[[Natural], Awaitable[None]]) -> None:
        self._folder = folder
        self._installed = installed
        self._fetching: dict[str, asyncio.Task[None]] = {}
        self._progress: dict[str, Installation] = {}

    def place(self, voice: Natural) -> Path:
        return self._folder / voice.folder

    def is_here(self, voice: Natural) -> bool:
        return voice.model.lies_in(self.place(voice)) and voice.signs.lies_in(self.place(voice))

    def look(self) -> list[VoiceInfo]:
        return [
            VoiceInfo(
                id=voice.id,
                language=voice.language,
                name=voice.name,
                sounds=voice.sounds,
                natural=True,
                installed=self.is_here(voice),
                size=voice.size,
                source=SOURCE,
                license=voice.license,
                installation=self._progress.get(voice.id),
            )
            for voice in NATURAL
        ]

    def install(self, voice: Natural) -> None:
        """Begins to fetch it. Only the user may ask for this."""
        running = self._fetching.get(voice.id)
        if self.is_here(voice) or (running is not None and not running.done()):
            return
        self._progress[voice.id] = Installation(model=voice.id, progress=0, error=None)
        self._fetching[voice.id] = asyncio.create_task(self._fetch(voice), name=f"voice-{voice.folder}")

    async def _fetch(self, voice: Natural) -> None:
        def at(progress: float | None, error: ErrorCode | None = None) -> None:
            self._progress[voice.id] = Installation(model=voice.id, progress=progress, error=error)

        try:
            await bring(voice.signs, self.place(voice))
            await bring(voice.model, self.place(voice), lambda size: at(size / voice.model.size))
        except AppError as error:
            log.warning("The voice %s could not be fetched: %s", voice.id, error)
            at(None, error.code)
        except Exception:
            log.exception("The voice %s could not be fetched", voice.id)
            at(None, ErrorCode.INTERNAL)
        else:
            await self._installed(voice)
            self._progress.pop(voice.id, None)

    async def remove(self, voice: Natural) -> None:
        """Deletes it, or ends fetching it."""
        running = self._fetching.pop(voice.id, None)
        if running is not None and not running.done():
            running.cancel()
            await asyncio.wait({running})
        self._progress.pop(voice.id, None)
        for file in (voice.model, voice.signs):
            (self.place(voice) / file.name).unlink(missing_ok=True)
        if self.place(voice).is_dir():
            self.place(voice).rmdir()

    async def close(self) -> None:
        running = [task for task in self._fetching.values() if not task.done()]
        for task in running:
            task.cancel()
        if running:
            await asyncio.wait(running)
