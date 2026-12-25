"""What the assistant does and may do: its steps, its tasks, the permissions, and the folders that are open to it."""

import asyncio
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from ..agent import permissions, places, steps
from ..common import Connection
from ..errors import AppError, ErrorCode
from ..journal import Change
from ..journal import write as note_down
from ..schemas import (
    ActiveRun,
    AgentTask,
    FolderChange,
    FolderChoice,
    NewFolder,
    OpenFolder,
    PermissionOverview,
    Permissions,
    Step,
    StepDecision,
    StepDetails,
    StepPage,
    TaskPage,
    Waiting,
    Words,
)
from ..services import InServices, Services
from .conversations import InPath
from .creator import Token

router = APIRouter()

type Before = Annotated[int | None, Query(ge=1)]
type FolderPath = Annotated[str, Query(min_length=1, max_length=2000)]


# Permissions. Taking one away is always possible. Giving more needs Creator Mode.

_EVERYTHING = FolderChange(access="change", local_only=False)


def _of_folder(before: OpenFolder | None, wanted: FolderChange) -> list[Change]:
    """What is different about a folder from now on, for the journal."""
    was = (before.access, str(before.local_only).lower()) if before else (None, None)
    now = (wanted.access, str(wanted.local_only).lower())
    names = ("access", "local_only")
    return [(name, old, new) for name, old, new in zip(names, was, now, strict=True) if old != new]


async def _overview(services: Services) -> PermissionOverview:
    toolbox = services.toolbox

    def work(db: Connection) -> PermissionOverview:
        given, folders = permissions.read(db), toolbox.places.overview(db)
        home = next((folder for folder in folders if Path(folder.path) == toolbox.places.home), None)
        return PermissionOverview(
            permissions=given,
            tools=[toolbox.acting.info(tool, given) for tool in toolbox.acting.tools],
            folders=folders,
            search="own" if toolbox.search_engine() else "wikipedia",
            full=permissions.how_full(given, home),
        )

    return await services.database.run(work)


@router.get("/permissions")
async def get_permissions(services: InServices) -> PermissionOverview:
    return await _overview(services)


@router.put("/permissions")
async def set_permissions(wanted: Permissions, services: InServices, token: Token = None) -> PermissionOverview:
    def work(db: Connection) -> None:
        looser = permissions.loosens(permissions.read(db), wanted)
        if looser:
            services.mode.require(token)
        if changes := permissions.write(db, wanted):
            note_down(db, "creator" if looser else "user", "permissions_changed", details=changes)

    await services.database.run(work)
    return await _overview(services)


@router.post("/permissions/full")
async def give_full_control(services: InServices, token: Token = None) -> PermissionOverview:
    """Everything that can be given at once, and the user's home folder. What would be asked about still is."""
    services.mode.require(token)

    def work(db: Connection) -> None:
        # What they have allowed for good besides stays.
        full = permissions.FULL.model_copy(update={"always": permissions.read(db).always})
        if changes := permissions.write(db, full):
            note_down(db, "creator", "permissions_changed", details=changes)
        home = services.toolbox.places.home
        before = services.toolbox.places.open_home(db)
        if before is None:
            note_down(db, "creator", "folder_opened", places.shown(home), _of_folder(None, _EVERYTHING))
        elif details := _of_folder(before, _EVERYTHING):
            note_down(db, "creator", "folder_changed", places.shown(home), details)

    await services.database.run(work)
    return await _overview(services)


@router.delete("/permissions/full")
async def take_full_control_back(services: InServices) -> PermissionOverview:
    """The home folder is closed, and the assistant asks before anything sensitive again. Nothing in it is touched."""

    def work(db: Connection) -> None:
        if changes := permissions.write(db, permissions.without_full(permissions.read(db))):
            note_down(db, "user", "permissions_changed", details=changes)
        home = services.toolbox.places.home
        if any(Path(folder.path) == home for folder in services.toolbox.places.overview(db)):
            places.remove_folder(db, str(home))
            note_down(db, "user", "folder_closed", places.shown(home))

    await services.database.run(work)
    return await _overview(services)


@router.get("/folders/choose")
async def look_around(
    services: InServices, path: Annotated[str | None, Query(max_length=2000)] = None
) -> FolderChoice:
    """The folders of this computer, for the user to choose one."""
    return await asyncio.to_thread(services.toolbox.places.look_around, path)


@router.post("/folders", status_code=201)
async def open_folder(new: NewFolder, services: InServices, token: Token = None) -> PermissionOverview:
    services.mode.require(token)

    def work(db: Connection) -> None:
        folder = services.toolbox.places.add(db, new)
        note_down(db, "creator", "folder_opened", places.shown(folder.path), _of_folder(None, new))

    await services.database.run(work)
    return await _overview(services)


@router.patch("/folders")
async def change_folder(
    path: FolderPath, wanted: FolderChange, services: InServices, token: Token = None
) -> PermissionOverview:
    def work(db: Connection) -> None:
        before = places.folder_at(db, path)
        looser = places.gives_more(before, wanted)
        if looser:
            services.mode.require(token)
        places.change_folder(db, path, wanted.access, local_only=wanted.local_only)
        if details := _of_folder(before, wanted):
            shown = places.shown(Path(path))
            note_down(db, "creator" if looser else "user", "folder_changed", shown, details)

    await services.database.run(work)
    return await _overview(services)


@router.delete("/folders")
async def close_folder(path: FolderPath, services: InServices) -> PermissionOverview:
    """Nothing in it is touched. The assistant just cannot reach it any more."""

    def work(db: Connection) -> None:
        places.folder_at(db, path)
        places.remove_folder(db, path)
        note_down(db, "user", "folder_closed", places.shown(Path(path)))

    await services.database.run(work)
    return await _overview(services)


# While an answer is being written


@router.get("/waiting")
async def list_waiting(services: InServices) -> list[Waiting]:
    return await services.runs.waiting()


@router.post("/steps/{step_id}/decide", status_code=204)
async def decide(step_id: InPath, decision: StepDecision, services: InServices) -> None:
    services.runs.decide(step_id, decision)


@router.post("/runs/{run_id}/pause")
async def pause(run_id: InPath, services: InServices) -> bool:
    """After the step that goes on. False if the answer was already finished."""
    return services.runs.pause(run_id)


@router.post("/runs/{run_id}/resume")
async def resume(run_id: InPath, services: InServices) -> bool:
    return services.runs.resume(run_id)


@router.post("/runs/{run_id}/tell", status_code=201)
async def tell(run_id: InPath, words: Words, services: InServices) -> Step:
    """Something that the assistant is to know while it works."""
    return await services.runs.tell(run_id, words.text)


# What was done


@router.get("/steps")
async def list_steps(services: InServices, before: Before = None, everything: bool = False) -> StepPage:
    """Newest first. Only what left something behind or went out of this computer, unless `everything` is wanted."""
    return await services.database.run(lambda db: steps.page(db, before, effects=not everything))


@router.get("/steps/{step_id}")
async def get_step(step_id: InPath, services: InServices) -> StepDetails:
    return await services.database.run(lambda db: steps.details(db, step_id))


@router.post("/steps/{step_id}/undo")
async def take_back(step_id: InPath, services: InServices) -> Step:
    """Puts the files as they were before."""
    step = await services.toolbox.acting.take_back(step_id)
    services.runs.show_again(step)
    return step


@router.get("/steps/{step_id}/file")
async def get_file(
    step_id: InPath, services: InServices, number: Annotated[int, Query(ge=0, le=1000)] = 0
) -> FileResponse:
    """A file that a step has made or changed, as it is now."""
    path = await services.toolbox.acting.file_of(step_id, number)
    return FileResponse(
        path,
        filename=path.name,
        # Whatever it is, a browser must not open it as a page of this site.
        media_type="application/octet-stream",
        headers={"cache-control": "no-store"},
    )


@router.get("/tasks")
async def list_tasks(services: InServices, before: Before = None) -> TaskPage:
    """Answers for which more was done than writing. Newest first."""
    page = await services.database.run(lambda db: steps.tasks(db, before))
    active = {run.id: run for run in await services.runs.active()}
    return page.model_copy(update={"tasks": [_as_it_is_now(task, active.get(task.id)) for task in page.tasks]})


def _as_it_is_now(task: AgentTask, run: ActiveRun | None) -> AgentTask:
    return task if run is None else task.model_copy(update={"phase": run.phase, "current": run.step})


@router.post("/tasks/{message_id}/undo")
async def take_all_back(message_id: InPath, services: InServices) -> list[Step]:
    """Every step of an answer that can still be taken back, the latest first. Ends at the first that cannot."""
    found = await services.database.run(lambda db: steps.undoable(db, message_id))
    if not found:
        raise AppError(404, ErrorCode.NOT_FOUND, "nothing to take back")
    done = []
    for step_id in found:
        step = await services.toolbox.acting.take_back(step_id)
        services.runs.show_again(step)
        done.append(step)
    return done
