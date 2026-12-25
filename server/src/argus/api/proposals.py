"""What keeps going wrong, and what the assistant proposes to change about itself."""

from fastapi import APIRouter

from ..common import Connection
from ..creator import proposals
from ..schemas import Proposal, ProposalChoice, ProposalOverview, ProposalRequest, Settled
from ..services import InServices
from .conversations import InPath
from .creator import IN_CREATOR_MODE

router = APIRouter()


@router.get("/proposals")
async def list_proposals(services: InServices) -> ProposalOverview:
    return await services.database.run(proposals.overview)


@router.post("/proposals")
async def propose(wanted: ProposalRequest, services: InServices) -> Proposal:
    """Asks a model what to change about something that was noticed. Nothing is changed yet."""
    work = services.proposals.make(wanted.observation, wanted.model, wanted.language)
    return await services.requests.wait_for(work)


@router.post("/proposals/settle", status_code=204)
async def settle(settled: Settled, services: InServices) -> None:
    """Nothing is to be done about something that was noticed."""
    await services.database.run(lambda db: proposals.settle(db, settled.observation))


@router.post("/proposals/{proposal_id}/accept", dependencies=IN_CREATOR_MODE)
async def accept(proposal_id: InPath, choice: ProposalChoice, services: InServices) -> Proposal:
    def work(db: Connection) -> Proposal:
        return proposals.accept(db, proposal_id, choice.text)

    return await services.database.run(work)


@router.post("/proposals/{proposal_id}/decline", status_code=204)
async def decline(proposal_id: InPath, services: InServices) -> None:
    await services.database.run(lambda db: proposals.decline(db, proposal_id))
