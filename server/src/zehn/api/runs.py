"""Following and stopping answers while they are written."""

from collections.abc import AsyncGenerator
from contextlib import aclosing

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from ..chat import store
from ..schemas import ActiveRun, RunEvent
from ..services import InServices
from .conversations import InPath

router = APIRouter()


@router.get("/runs")
async def list_runs(services: InServices) -> list[ActiveRun]:
    return await services.runs.active()


@router.get(
    "/runs/{run_id}/events",
    response_class=StreamingResponse,
    responses={200: {"model": RunEvent, "description": "One JSON object per line. Empty lines mean nothing."}},
)
async def follow_run(run_id: InPath, services: InServices) -> StreamingResponse:
    run = services.runs.get(run_id)
    if run is None:
        raise store.missing("run")
    message = await services.database.run(lambda db: store.message(db, run_id))

    async def lines() -> AsyncGenerator[str]:
        async with aclosing(run.follow(message)) as events:
            async for event in events:
                yield (event.model_dump_json() if event else "") + "\n"

    headers = {"cache-control": "no-store", "x-accel-buffering": "no"}
    return StreamingResponse(lines(), media_type="application/x-ndjson", headers=headers)


@router.post("/runs/{run_id}/stop")
async def stop_run(run_id: InPath, services: InServices) -> bool:
    """False if the answer was already finished."""
    return await services.runs.stop(run_id)


@router.post("/stop")
async def stop_everything(services: InServices, library: bool = True) -> int:
    """Stops every answer, and what goes on in the background. Returns how many answers there were.

    Without `library`, what is being read or studied goes on.
    """
    return await services.stop(library=library)
