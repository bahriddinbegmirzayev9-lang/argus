"""Changes to the program itself: beginning one, looking at it, checking it, using it, and going back."""

from typing import Annotated

from fastapi import APIRouter, Query

from ..chat import store
from ..common import Connection
from ..schemas import CodeChange, CodeOverview, CodeToInstall, Conversation, FileDifference, NewCodeChange
from ..services import InServices
from .conversations import InPath
from .creator import IN_CREATOR_MODE

router = APIRouter()


@router.get("/code")
async def code_overview(services: InServices) -> CodeOverview:
    return await services.workshop.overview()


@router.post("/code", status_code=201, dependencies=IN_CREATOR_MODE)
async def begin_change(new: NewCodeChange, services: InServices) -> Conversation:
    """Makes a copy of the program, and a conversation in which the assistant begins to change it."""
    services.runs.refuse_if_full()
    provider, model = await services.registry.find(new.model)
    by = store.AnswerBy(provider.id, model.name, model.pick_thinking(None))
    begun = await services.workshop.begin(new.wish, model, by)

    def read(db: Connection) -> Conversation:
        return store.conversation(db, begun.conversation_id)

    conversation = await services.database.run(read)
    services.runs.start(begun, provider, model, by.thinking)
    return conversation


@router.post("/code/keep", status_code=204)
async def keep_version(services: InServices) -> None:
    """The version on trial works. The creator has already agreed to it, so this needs nothing more."""
    await services.workshop.keep()


@router.post("/code/reject", status_code=204)
async def reject_version(services: InServices) -> None:
    """The version on trial does not work. The one before comes back at once."""
    services.workshop.reject()


@router.post("/code/versions/{number}", status_code=202, dependencies=IN_CREATOR_MODE)
async def go_back(number: int, services: InServices) -> None:
    services.runs.refuse_if_running()
    await services.workshop.go_back(number)


@router.get("/code/{change_id}")
async def get_change(change_id: InPath, services: InServices) -> CodeChange:
    return await services.workshop.change(change_id)


@router.get("/code/{change_id}/file")
async def get_difference(
    change_id: InPath, path: Annotated[str, Query(max_length=300)], services: InServices
) -> FileDifference:
    return await services.workshop.file(change_id, path)


@router.post("/code/{change_id}/check")
async def check_change(change_id: InPath, services: InServices) -> CodeChange:
    return await services.requests.wait_for(services.workshop.check(change_id))


@router.post("/code/{change_id}/refresh")
async def refresh_change(change_id: InPath, services: InServices) -> CodeChange:
    """Brings what has changed in the program since into the copy."""
    return await services.workshop.refresh(change_id)


@router.post("/code/{change_id}/install", status_code=202, dependencies=IN_CREATOR_MODE)
async def install_change(change_id: InPath, seen: CodeToInstall, services: InServices) -> None:
    """The server starts again with the change, which is on trial until somebody says that it works."""
    services.runs.refuse_if_running()
    await services.workshop.install(change_id, seen.mark)


@router.delete("/code/{change_id}", status_code=204, dependencies=IN_CREATOR_MODE)
async def drop_change(change_id: InPath, services: InServices) -> None:
    change = await services.workshop.change(change_id)
    if change.conversation_id is not None:
        await services.runs.stop_conversation(change.conversation_id)
    await services.workshop.drop(change_id)
