"""What this computer has for learning from different kinds of sources. The interface promises only what is here."""

import asyncio
from functools import partial

from .. import choices, sandbox
from ..common import Connection
from ..db import Database
from ..errors import AppError, ErrorCode
from ..files import media
from ..links import youtube
from ..providers.registry import Registry
from ..schemas import Abilities, SpeechPolicy
from ..speech.models import LANGUAGES, USUAL, in_use
from .service import Learning
from .vectors import count


async def look(database: Database, registry: Registry, learning: Learning) -> Abilities:
    found = await asyncio.to_thread(learning.listener.models)
    meaning = learning.meaning

    def ask(db: Connection) -> tuple[SpeechPolicy, tuple[int, int]]:
        return choices.read(db, USUAL), count(db, meaning.model)

    policy, (meant, passages) = await database.run(ask)
    used = in_use(found, policy)
    return Abilities(
        apart=sandbox.available(),
        media=media.available(),
        scans=media.PDFTOPPM is not None,
        videos=youtube.available(),
        speech=[one.model for one in found],
        speech_policy=policy,
        speech_now={language: used[language].model.id if language in used else None for language in LANGUAGES},
        sight=[model.id for state in await registry.states() for model in state.models if model.vision],
        meaning=await meaning.offered(),
        meant=meant,
        passages=passages,
        installation=meaning.installation,
    )


async def choose_speech(database: Database, learning: Learning, wanted: SpeechPolicy) -> None:
    """Only models that are here, and only for languages that they know."""
    there = {one.model.id: one.model.languages for one in await asyncio.to_thread(learning.listener.models)}
    for language in LANGUAGES:
        model = getattr(wanted, language)
        if model is not None and language not in there.get(model, []):
            raise AppError(404, ErrorCode.NOT_FOUND, "model")
    await database.run(partial(choices.write, chosen=wanted))
