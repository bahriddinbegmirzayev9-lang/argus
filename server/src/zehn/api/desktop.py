"""The desktop of this computer for its page: what there is, what the assistant would see, and opening things by hand.

Nothing here is kept. A picture goes to the page that has asked for it and nowhere else.
"""

import base64
from collections.abc import AsyncGenerator
from contextlib import aclosing
from functools import partial
from typing import Annotated

from fastapi import APIRouter, Path, Response
from fastapi.responses import StreamingResponse

from .. import choices
from ..agent import permissions
from ..desktop.air import Move
from ..desktop.bridge import Desktop, Open, describe
from ..desktop.guard import care_for
from ..desktop.programs import installed
from ..errors import AppError, ErrorCode
from ..schemas import (
    DesktopLook,
    DesktopProgram,
    DesktopState,
    DesktopView,
    DesktopWindow,
    HandMouse,
    HandMoves,
    LiveState,
    LiveWish,
    MousePace,
    WindowDeed,
)
from ..services import InServices, Services
from .conversations import InPath

router = APIRouter()

#: What this program calls, and the package that has it in Debian and its relatives.
_NEEDED = {"gio": "libglib2.0-bin", "bwrap": "bubblewrap"}

type WindowId = Annotated[int, Path(ge=1, le=2**32)]


async def _is_full(services: Services) -> bool:
    given = await services.database.run(permissions.read)
    return given.autonomy == "full"


def _window(one: Open) -> DesktopWindow:
    window = one.window
    return DesktopWindow(
        id=window.id,
        title=window.title,
        program=one.program,
        active=window.active,
        hidden=window.hidden,
        care=one.care,
        x=window.x,
        y=window.y,
        width=window.width,
        height=window.height,
    )


@router.get("/desktop")
async def desktop_state(services: InServices) -> DesktopState:
    desktop = services.desktop
    width, height = await desktop.size() if desktop.works else (0, 0)
    windows = await desktop.windows(full=await _is_full(services)) if desktop.works else []
    return DesktopState(
        kind=desktop.session.kind,
        desktop=desktop.session.desktop,
        locked=await desktop.is_locked(),
        width=width,
        height=height,
        names=await desktop.names() if desktop.works else "missing",
        missing=[package for program, package in _NEEDED.items() if not installed(program)],
        windows=[_window(one) for one in windows],
        used_by=desktop.holder,
        pace=desktop.pace,
    )


@router.put("/desktop/pace", status_code=204)
async def set_pace(chosen: MousePace, services: InServices) -> None:
    """How fast the assistant moves the mouse."""
    await services.database.run(partial(choices.write, chosen=chosen))
    services.desktop.pace = chosen.pace


@router.post("/desktop/names", status_code=204)
async def turn_names_on(services: InServices) -> None:
    """Lets programs tell what their buttons are called, as for a screen reader."""
    await services.desktop.turn_names_on()


@router.get("/desktop/programs")
async def list_programs(services: InServices) -> list[DesktopProgram]:
    found, full = await services.desktop.all_programs(), await _is_full(services)
    return [
        DesktopProgram(
            id=program.id,
            name=program.name,
            about=program.about,
            care=care_for(program.path.stem.casefold(), "", program.kinds, full=full),
        )
        for program in found
    ]


@router.post("/desktop/programs/{program_id}/open", status_code=204)
async def open_program(program_id: Annotated[str, Path(max_length=300)], services: InServices) -> None:
    """The user opens it themselves."""
    desktop = services.desktop
    _must_work(desktop)
    program = next((one for one in await desktop.all_programs() if one.id == program_id), None)
    if program is None:
        raise AppError(404, ErrorCode.NOT_FOUND, "program")
    if await desktop.start(program) is None:
        raise AppError(504, ErrorCode.NOT_THERE, "no window has come up")


@router.post("/desktop/windows/{window_id}", status_code=204)
async def use_window(window_id: WindowId, wanted: WindowDeed, services: InServices) -> None:
    desktop = services.desktop
    one = next((one for one in await desktop.windows() if one.window.id == window_id), None)
    if one is None:
        raise AppError(404, ErrorCode.NOT_FOUND, "window")
    if not await desktop.use(one.window, wanted.do):
        raise AppError(504, ErrorCode.NOT_THERE, "the desktop has not done it")


@router.post("/desktop/hand")
async def follow_hand(wanted: HandMoves, services: InServices) -> HandMouse:
    """The user's own hand moves the mouse. The page tells what it does, many times a second."""
    moves = [Move(move.does, move.x, move.y, move.closing) for move in wanted.moves]
    return HandMouse(on=services.air.follow(moves, wanted.language))


@router.delete("/desktop/hand", status_code=204)
async def let_hand_go(services: InServices) -> None:
    services.air.let_go()


@router.post(
    "/desktop/live",
    response_class=StreamingResponse,
    responses={200: {"model": LiveState, "description": "One JSON object per line. Empty lines mean nothing."}},
)
async def watch_screen(wanted: LiveWish, services: InServices) -> StreamingResponse:
    """The user lets the assistant watch their screen, for as long as the page keeps this open."""
    desktop = services.desktop
    _must_work(desktop)
    # The assistant cannot allow itself to do that.
    desktop.hand.require()

    async def may_see() -> bool:
        return (await services.database.run(permissions.read)).screen

    if not await may_see():
        raise AppError(403, ErrorCode.PROTECTED, "looking at the screen is switched off")

    async def lines() -> AsyncGenerator[str]:
        async with aclosing(desktop.live.watch(wanted.language, may_see)) as states:
            async for state in states:
                yield (state.model_dump_json() if state else "") + "\n"

    headers = {"cache-control": "no-store", "x-accel-buffering": "no"}
    return StreamingResponse(lines(), media_type="application/x-ndjson", headers=headers)


@router.post("/desktop/look")
async def look(wanted: DesktopLook, services: InServices) -> DesktopView:
    """Exactly what a model would be given that may look at the screen now."""
    desktop, full = services.desktop, await _is_full(services)
    before = await desktop.look(full=full)
    number = 0
    if wanted.window is not None:
        numbers = {one.window.id: number for number, one in enumerate(before.windows, 1)}
        if (found := numbers.get(wanted.window)) is None:
            raise AppError(403, ErrorCode.PROTECTED, "this window is only for the user")
        number = found
    sight = await desktop.look(number, before, picture=True, full=full)
    shot = sight.shot
    return DesktopView(
        text=describe(sight),
        picture=None
        if shot is None
        else f"data:{shot.image.media_type};base64,{base64.b64encode(shot.image.data).decode('ascii')}",
    )


@router.get("/steps/{step_id}/picture")
async def picture_of_step(step_id: InPath, services: InServices) -> Response:
    """What would be sent, or the place that would be clicked, while the user decides about it."""
    image = services.toolbox.shown.get(step_id)
    return Response(image.data, media_type=image.media_type, headers={"cache-control": "no-store"})


def _must_work(desktop: Desktop) -> None:
    if not desktop.works:
        raise AppError(503, ErrorCode.NO_DESKTOP)
