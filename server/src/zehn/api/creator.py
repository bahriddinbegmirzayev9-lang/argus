"""Creator Mode: the assistant's character and rules, commands in plain words, and the journal."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query

from .. import journal
from ..common import Connection
from ..creator import character as creator
from ..creator.mode import locked
from ..creator.undo import undo
from ..schemas import (
    Character,
    Command,
    CommandPlan,
    CreatorState,
    JournalEntry,
    JournalPage,
    ModeOn,
    ModeRequest,
    NewRule,
    PassphraseChange,
    PlanChoice,
    Rule,
    RuleChange,
    RuleOrder,
)
from ..services import InServices
from .conversations import InPath

router = APIRouter()

type Token = Annotated[str | None, Header(alias="x-zehn-creator", max_length=100)]


async def _in_creator_mode(services: InServices, token: Token = None) -> None:
    services.mode.require(token)


#: Everything that changes the assistant itself.
IN_CREATOR_MODE = [Depends(_in_creator_mode)]


@router.get("/creator")
async def creator_state(services: InServices, token: Token = None) -> CreatorState:
    def work(db: Connection) -> CreatorState:
        return CreatorState(
            until=services.mode.until(token),
            locked=locked(db),
            character=creator.character(db),
            rules=creator.rules(db),
        )

    return await services.database.run(work)


@router.post("/creator/on")
async def turn_on(request: ModeRequest, services: InServices) -> ModeOn:
    token = await services.mode.turn_on(request.passphrase)
    return ModeOn(token=token, until=services.mode.until(token) or 0)


@router.post("/creator/off", status_code=204)
async def turn_off(services: InServices, token: Token = None) -> None:
    await services.mode.turn_off(token)


@router.put("/creator/passphrase", status_code=204, dependencies=IN_CREATOR_MODE)
async def change_passphrase(wanted: PassphraseChange, services: InServices) -> None:
    await services.mode.set_passphrase(wanted.passphrase)


@router.put("/creator/character", dependencies=IN_CREATOR_MODE)
async def change_character(wanted: Character, services: InServices) -> Character:
    return await services.database.run(lambda db: creator.set_character(db, wanted, "creator"))


@router.post("/creator/rules", status_code=201, dependencies=IN_CREATOR_MODE)
async def add_rule(new: NewRule, services: InServices) -> Rule:
    return await services.database.run(lambda db: creator.add_rule(db, new.text, "creator"))


@router.put("/creator/rules/order", dependencies=IN_CREATOR_MODE)
async def order_rules(wanted: RuleOrder, services: InServices) -> list[Rule]:
    return await services.database.run(lambda db: creator.order_rules(db, wanted.ids, "creator"))


@router.patch("/creator/rules/{rule_id}", dependencies=IN_CREATOR_MODE)
async def change_rule(rule_id: InPath, wanted: RuleChange, services: InServices) -> Rule:
    return await services.database.run(lambda db: creator.change_rule(db, rule_id, wanted, "creator"))


@router.delete("/creator/rules/{rule_id}", status_code=204, dependencies=IN_CREATOR_MODE)
async def delete_rule(rule_id: InPath, services: InServices) -> None:
    await services.database.run(lambda db: creator.delete_rule(db, rule_id, "creator"))


@router.post("/creator/plan", dependencies=IN_CREATOR_MODE)
async def plan_command(command: Command, services: InServices) -> CommandPlan:
    """What a command in plain words would change. Nothing is changed yet."""
    return await services.requests.wait_for(services.commands.plan(command.text, command.model))


@router.post("/creator/plan/{plan_id}", dependencies=IN_CREATOR_MODE)
async def carry_out_plan(plan_id: InPath, choice: PlanChoice, services: InServices) -> int:
    """Makes the chosen changes of a plan. Returns how many."""
    done = await services.commands.carry_out(plan_id, choice.changes)
    services.memories.tend()
    return done


@router.get("/journal")
async def read_journal(services: InServices, after: Annotated[int | None, Query(ge=0)] = None) -> JournalPage:
    return await services.database.run(lambda db: journal.page(db, after))


@router.post("/journal/{entry_id}/undo", dependencies=IN_CREATOR_MODE)
async def undo_change(entry_id: InPath, services: InServices) -> JournalEntry:
    return await services.database.run(lambda db: undo(db, entry_id))
