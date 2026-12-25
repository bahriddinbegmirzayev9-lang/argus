"""Conversations, the messages in them, and search."""

from typing import Annotated

from fastapi import APIRouter, Path, Query

from ..chat import store
from ..common import Connection
from ..errors import AppError, ErrorCode
from ..memory.store import forget_conversation
from ..providers.base import Model, Provider
from ..schemas import (
    Conversation,
    ConversationChange,
    ConversationPage,
    ConversationSummary,
    GroupCount,
    ModelChoice,
    NewMessage,
    SearchResult,
    VersionChoice,
)
from ..services import InServices, Services

router = APIRouter()

type InPath = Annotated[str, Path(pattern=r"^[0-9a-f]{16}$")]


@router.get("/conversations")
async def list_conversations(
    services: InServices,
    archived: bool = False,
    group: Annotated[str | None, Query(max_length=60)] = None,
    after: Annotated[str | None, Query(max_length=60)] = None,
) -> ConversationPage:
    return await services.database.run(
        lambda db: store.conversations(db, archived=archived, group=group, after=after)
    )


@router.get("/groups")
async def list_groups(services: InServices) -> list[GroupCount]:
    return await services.database.run(store.groups)


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: InPath, services: InServices) -> Conversation:
    return await services.database.run(lambda db: store.conversation(db, conversation_id))


@router.patch("/conversations/{conversation_id}")
async def change_conversation(
    conversation_id: InPath, wanted: ConversationChange, services: InServices
) -> ConversationSummary:
    return await services.database.run(lambda db: store.change(db, conversation_id, wanted))


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: InPath, services: InServices, forget: bool = False) -> None:
    """With `forget`, what was learned from it is forgotten too."""
    await services.runs.stop_conversation(conversation_id)

    def work(db: Connection) -> list[str]:
        if forget:
            forget_conversation(db, conversation_id)
        return store.delete(db, conversation_id)

    files = await services.database.run(work)
    await services.files.forget(files)
    await services.database.scrub()
    services.memories.tend()


@router.post("/conversations/{conversation_id}/version")
async def choose_version(conversation_id: InPath, choice: VersionChoice, services: InServices) -> Conversation:
    def work(db: Connection) -> Conversation:
        store.choose_version(db, conversation_id, choice.message_id)
        return store.conversation(db, conversation_id)

    return await services.database.run(work)


async def _choose(services: Services, choice: ModelChoice) -> tuple[Provider, Model, store.AnswerBy]:
    services.runs.refuse_if_full()
    provider, model = await services.registry.find(choice.model)
    return provider, model, store.AnswerBy(provider.id, model.name, model.pick_thinking(choice.thinking))


@router.post("/messages", status_code=201)
async def send_message(new: NewMessage, services: InServices) -> Conversation:
    """Saves the message and starts the answer: the last message of the conversation that comes back."""
    if not new.text.strip() and not new.attachments:
        raise AppError(400, ErrorCode.INVALID, "the message is empty")
    provider, model, by = await _choose(services, new)

    def work(db: Connection) -> tuple[store.Begun, Conversation]:
        files = services.files.info(db, new.attachments)
        if not model.vision and any(file.kind == "image" for file in files):
            raise AppError(409, ErrorCode.NO_VISION, model.id)
        begun = store.ask(
            db,
            conversation_id=new.conversation_id,
            parent_id=new.parent_id,
            text=new.text.strip(),
            attachment_ids=new.attachments,
            by=by,
            uses_memory=new.uses_memory,
        )
        return begun, store.conversation(db, begun.conversation_id)

    begun, conversation = await services.database.run(work)
    services.runs.start(begun, provider, model, by.thinking, spoken=new.spoken)
    return conversation


@router.post("/messages/{message_id}/again", status_code=201)
async def answer_again(message_id: InPath, choice: ModelChoice, services: InServices) -> Conversation:
    """Writes another version of an answer and keeps the earlier ones."""
    provider, model, by = await _choose(services, choice)

    def work(db: Connection) -> tuple[store.Begun, Conversation]:
        begun = store.answer_again(db, message_id, by)
        return begun, store.conversation(db, begun.conversation_id)

    begun, conversation = await services.database.run(work)
    services.runs.start(begun, provider, model, by.thinking)
    return conversation


@router.get("/search")
async def search(q: Annotated[str, Query(max_length=200)], services: InServices) -> list[SearchResult]:
    return await services.database.run(lambda db: store.search(db, q))
