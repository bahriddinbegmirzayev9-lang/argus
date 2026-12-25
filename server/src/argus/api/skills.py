"""Skills: writing them, trying them, turning them on and off, and going back to an earlier version."""

from fastapi import APIRouter

from ..agent import steps
from ..common import Connection
from ..schemas import Skill, SkillChoice, SkillDifference, SkillText, SkillTrial, StepPage
from ..services import InServices
from ..skills import store
from .conversations import InPath
from .creator import IN_CREATOR_MODE

router = APIRouter()


@router.get("/skills")
async def list_skills(services: InServices) -> list[Skill]:
    return await services.database.run(store.skills)


@router.post("/skills", status_code=201, dependencies=IN_CREATOR_MODE)
async def add_skill(text: SkillText, services: InServices) -> Skill:
    return await services.database.run(lambda db: store.save(db, text, "creator"))


@router.put("/skills/{skill_id}", dependencies=IN_CREATOR_MODE)
async def change_skill(skill_id: InPath, text: SkillText, services: InServices) -> Skill:
    """A new version. What is in use stays in use until another version is turned on."""
    return await services.database.run(lambda db: store.save(db, text, "creator", skill_id))


@router.post("/skills/{skill_id}/versions/{number}/test", dependencies=IN_CREATOR_MODE)
async def test_skill(skill_id: InPath, number: int, trial: SkillTrial, services: InServices) -> Skill:
    """Runs all tests of a version. For a guide, a model answers their questions."""
    return await services.requests.wait_for(services.trying.test(skill_id, number, trial.model))


@router.post("/skills/{skill_id}/on", dependencies=IN_CREATOR_MODE)
async def turn_skill_on(skill_id: InPath, choice: SkillChoice, services: InServices) -> Skill:
    """Puts a version in use: the newest, or an earlier one to go back to."""
    return await services.database.run(
        lambda db: store.turn_on(db, skill_id, choice.number, choice.made_at, "creator")
    )


@router.post("/skills/{skill_id}/off")
async def turn_skill_off(skill_id: InPath, services: InServices) -> Skill:
    """Possible at any time, also without Creator Mode."""
    return await services.database.run(lambda db: store.turn_off(db, skill_id, "user"))


@router.delete("/skills/{skill_id}/draft", dependencies=IN_CREATOR_MODE)
async def drop_draft(skill_id: InPath, services: InServices) -> Skill | None:
    """Throws away the newest version if it was never in use. null if nothing is left of the skill."""
    return await services.database.run(lambda db: store.drop_draft(db, skill_id, "creator"))


@router.delete("/skills/{skill_id}", status_code=204, dependencies=IN_CREATOR_MODE)
async def delete_skill(skill_id: InPath, services: InServices) -> None:
    await services.database.run(lambda db: store.delete(db, skill_id, "creator"))


@router.get("/skills/{skill_id}/versions/{number}/changes")
async def version_changes(skill_id: InPath, number: int, since: int, services: InServices) -> list[SkillDifference]:
    """What is different from another version, such as the one in use."""

    def work(db: Connection) -> list[SkillDifference]:
        found = store.skill(db, skill_id)
        return store.compare(store.version_of(found, since), store.version_of(found, number))

    return await services.database.run(work)


@router.get("/skills/{skill_id}/uses")
async def skill_uses(skill_id: InPath, services: InServices, before: int | None = None) -> StepPage:
    return await services.database.run(lambda db: steps.page(db, before, effects=False, skill_id=skill_id, limit=20))
