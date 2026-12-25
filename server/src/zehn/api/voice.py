"""Talking with each other. Sound comes in and goes out, and none of it is kept."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import Response

from ..errors import AppError, ErrorCode
from ..schemas import Heard, OwnLanguage, Say, VoiceState
from ..services import InServices
from ..voice.natural import Natural, find

router = APIRouter(prefix="/voice")
_SOUND: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}


@router.get("")
async def get_voice(services: InServices) -> VoiceState:
    return await services.voice.look()


def _natural(name: Annotated[str, Path(max_length=40)]) -> Natural:
    if (voice := find(f"natural/{name}")) is None:
        raise AppError(404, ErrorCode.NOT_FOUND)
    return voice


type OneOfThem = Annotated[Natural, Depends(_natural)]


@router.post("/natural/{name}")
async def install_voice(voice: OneOfThem, services: InServices) -> VoiceState:
    """Begins to fetch a natural voice from the internet. How far that is stands with the voice."""
    services.voice.natural.install(voice)
    return await services.voice.look()


@router.delete("/natural/{name}")
async def remove_voice(voice: OneOfThem, services: InServices) -> VoiceState:
    """Deletes it, or stops fetching it."""
    await services.voice.natural.remove(voice)
    return await services.voice.look()


@router.post("/hear", openapi_extra=_SOUND)
async def hear(
    request: Request, services: InServices, language: Annotated[OwnLanguage | None, Query()] = None
) -> Heard:
    """The body is sound: 16 bits, 16,000 times a second, for 30 seconds at most. Empty, it only gets ready."""
    return await services.voice.hear(await request.body(), language)


@router.post("/say", response_class=Response)
async def say(wanted: Say, services: InServices) -> Response:
    return Response(await services.voice.say(wanted), media_type="audio/wav", headers={"cache-control": "no-store"})
