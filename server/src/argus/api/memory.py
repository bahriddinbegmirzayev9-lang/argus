"""Memories: what Argus knows about the user."""

import json
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Path
from fastapi.responses import Response

from .. import choices, journal
from ..chat import material
from ..common import Connection
from ..creator.commands import set_policy
from ..memory import store, transfer
from ..memory.recall import gist
from ..memory.store import USUAL_POLICY
from ..schemas import (
    Acceptance,
    ByModel,
    ConflictChoice,
    ConflictSearch,
    FormerMemory,
    ImportChoice,
    ImportPreview,
    ImportText,
    Memory,
    MemoryChange,
    MemoryOverview,
    MemoryPolicy,
    NewMemory,
    Question,
    Trial,
    TrialMemory,
    TrialPassage,
)
from ..search import around
from ..services import InServices
from .conversations import InPath

router = APIRouter()


@router.get("/memories")
async def list_memories(services: InServices) -> MemoryOverview:
    def work(db: Connection) -> MemoryOverview:
        return MemoryOverview(
            memories=store.memories(db),
            conflicts=store.conflicts(db),
            policy=choices.read(db, USUAL_POLICY),
            working=services.memories.working,
        )

    return await services.database.run(work)


@router.post("/memories", status_code=201)
async def add_memory(new: NewMemory, services: InServices) -> Memory:
    memory = await services.database.run(lambda db: store.add(db, new))
    services.memories.tend()
    return memory


@router.delete("/memories")
async def forget_everything(services: InServices) -> int:
    """Deletes all memories and suggestions. Returns how many there were."""
    gone = await services.database.run(store.delete_all)
    await services.database.scrub()
    return gone


@router.put("/memories/policy")
async def change_policy(wanted: MemoryPolicy, services: InServices) -> MemoryPolicy:
    return await services.database.run(lambda db: set_policy(db, wanted, "user"))


@router.post("/memories/compare")
async def compare_memories(choice: ByModel, services: InServices) -> ConflictSearch:
    """Looks for contradictions among all memories. This sends them to the model."""
    return await services.requests.wait_for(services.memories.compare_all(choice.model))


@router.post("/memories/conflicts", status_code=204)
async def settle_conflict(choice: ConflictChoice, services: InServices) -> None:
    def work(db: Connection) -> None:
        if choice.keep == "both":
            store.settle(db, choice.a, choice.b)
        else:
            store.memory(db, choice.a if choice.keep == "a" else choice.b)
            store.delete(db, choice.b if choice.keep == "a" else choice.a)

    await services.database.run(work)
    await services.database.scrub()


@router.get("/memories/export", response_class=Response)
async def export_memories(services: InServices) -> Response:
    def work(db: Connection) -> str:
        found = transfer.export(db)
        journal.write(db, "user", "memories_exported", None, [("count", None, str(len(found["memories"])))])
        return json.dumps(found, ensure_ascii=False, indent=1)

    name = f"argus-memory-{date.today().isoformat()}.json"
    headers = {"content-disposition": f'attachment; filename="{name}"', "cache-control": "no-store"}
    return Response(await services.database.run(work), media_type="application/json", headers=headers)


@router.post("/memories/import/preview")
async def preview_import(file: ImportText, services: InServices) -> ImportPreview:
    """What a file holds. Nothing is saved yet."""
    return await services.database.run(lambda db: transfer.preview(db, file.text))


@router.post("/memories/import", status_code=201)
async def import_memories(chosen: ImportChoice, services: InServices) -> int:
    def work(db: Connection) -> int:
        count = transfer.take_in(db, chosen.memories)
        journal.write(db, "user", "memories_imported", None, [("count", None, str(count))])
        return count

    count = await services.database.run(work)
    services.memories.tend()
    return count


@router.patch("/memories/{memory_id}")
async def change_memory(memory_id: InPath, wanted: MemoryChange, services: InServices) -> Memory:
    memory = await services.database.run(lambda db: store.change(db, memory_id, wanted))
    services.memories.tend()
    return memory


@router.delete("/memories/{memory_id}", status_code=204)
async def delete_memory(memory_id: InPath, services: InServices) -> None:
    await services.database.run(lambda db: store.delete(db, memory_id))
    await services.database.scrub()


@router.delete("/memories/{memory_id}/learned")
async def unlearn_memory(memory_id: InPath, services: InServices) -> Memory | None:
    """Takes back what a conversation taught. If it corrected something, that is returned as it was before."""
    memory = await services.database.run(lambda db: store.unlearn(db, memory_id))
    await services.database.scrub()
    services.memories.tend()
    return memory


@router.post("/memories/{memory_id}/accept")
async def accept_memory(memory_id: InPath, choice: Acceptance, services: InServices) -> Memory:
    memory = await services.database.run(lambda db: store.accept(db, memory_id, choice.text))
    services.memories.tend()
    return memory


@router.get("/memories/{memory_id}/history")
async def memory_history(memory_id: InPath, services: InServices) -> list[FormerMemory]:
    return await services.database.run(lambda db: store.history(db, memory_id))


@router.post("/memories/{memory_id}/history/{former_id}")
async def bring_memory_back(memory_id: InPath, former_id: Annotated[int, Path(ge=1)], services: InServices) -> Memory:
    memory = await services.database.run(lambda db: store.bring_back(db, memory_id, former_id))
    services.memories.tend()
    return memory


@router.post("/conversations/{conversation_id}/remember", status_code=201)
async def remember_conversation(conversation_id: InPath, choice: ByModel, services: InServices) -> Memory:
    """Keeps a short summary of a conversation."""
    return await services.requests.wait_for(services.memories.summarize(conversation_id, choice.model))


@router.post("/recall")
async def try_question(question: Question, services: InServices) -> Trial:
    """What a question would bring to mind. Nothing is sent to a model."""
    _, model = await services.registry.find(question.model)
    asked = gist(question.text)
    near = await services.learning.near(question.text)

    def work(db: Connection) -> Trial:
        always = set(material.always(db, model))
        fitting, held_back = material.pick_memories(db, question.text, model)
        picked = material.pick(db, question.text, model, near)
        found = [
            TrialMemory(id=kept.id, text=kept.text, always=True, found_by=[])
            for kept in store.active(db)
            if kept.importance == "high" and kept.text in always
        ]
        found += [
            TrialMemory(id=item.kept.id, text=item.kept.text, always=False, found_by=list(item.found_by))
            for item in fitting
        ]
        passages = [
            TrialPassage(
                **dict(material.given_passage(item, number)), fragments=around(item.text, item.found_by or asked)
            )
            for number, item in enumerate(picked.passages, 1)
        ]
        return Trial(
            memories=found,
            passages=passages,
            notes=[
                material.given_note(item, number) for number, item in enumerate(picked.learned, len(passages) + 1)
            ],
            withheld=held_back + picked.withheld,
            model=model.label,
            local=model.local,
        )

    return await services.database.run(work)
