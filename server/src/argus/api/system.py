"""Models, token use, and the state of the server."""

import logging
import time
from typing import Annotated

from fastapi import APIRouter, Query

from .. import __version__
from ..chat import store
from ..chat.prompt import NAME
from ..config import readable_by_others
from ..errors import ProviderError
from ..providers.registry import ProviderState, usual_model
from ..schemas import (
    BalanceInfo,
    ModelInfo,
    ModelOverview,
    ProviderCheck,
    ProviderInfo,
    ServerStatus,
    UsageOverview,
)
from ..services import InServices

router = APIRouter()
log = logging.getLogger(__name__)


def _provider_info(state: ProviderState) -> ProviderInfo:
    return ProviderInfo(
        id=state.id,
        label=state.label,
        error=state.error,
        detail=state.detail,
        models=[
            ModelInfo(
                id=model.id,
                provider=model.provider,
                label=model.label,
                origin=model.origin,
                context=model.context,
                thinking=list(model.thinking),
                default_thinking=model.default_thinking,
                vision=model.vision,
                tools=model.tools,
                local=model.local,
                size=model.size,
                exceeds_memory=model.exceeds_memory,
            )
            for model in state.models
        ],
    )


@router.get("/models")
async def list_models(services: InServices, refresh: bool = False) -> ModelOverview:
    states = await services.registry.states(refresh=refresh)
    usual = usual_model(states)
    return ModelOverview(providers=[_provider_info(state) for state in states], usual=usual.id if usual else None)


@router.post("/providers/{provider_id}/check")
async def check_provider(provider_id: str, services: InServices) -> ProviderCheck:
    """Asks the provider again, with the key that is in `.env` now."""
    provider = services.registry.provider(provider_id)
    state = await services.registry.state(provider_id, refresh=True)
    if provider is None or state is None:
        raise store.missing("provider")
    balance = None
    if state.error is None:
        try:
            balance = await provider.balance()
        except ProviderError:
            balance = None  # The models can be used, which is what matters here.
        except Exception:
            log.exception("The balance of %s could not be read", provider.label)
    return ProviderCheck(
        provider=_provider_info(state),
        balance=[BalanceInfo(currency=item.currency, total=item.total) for item in balance] if balance else None,
    )


@router.get("/usage")
async def get_usage(services: InServices, days: Annotated[int, Query(ge=1, le=3650)] = 30) -> UsageOverview:
    since = round((time.time() - days * 86400) * 1000)
    return await services.database.run(lambda db: store.usage_since(db, since))


@router.get("/status")
async def get_status(services: InServices) -> ServerStatus:
    settings = services.settings
    database = [settings.database, settings.database.with_name(settings.database.name + "-wal")]
    count = await services.database.run(lambda db: db.execute("SELECT count(*) FROM conversations").fetchone()[0])
    return ServerStatus(
        name=NAME,
        version=__version__,
        started_at=services.started_at,
        database_bytes=sum(path.stat().st_size for path in database if path.is_file()),
        file_bytes=services.files.total_bytes(),
        conversations=count,
        env_exposed=readable_by_others(settings.env_file),
        env_path=str(settings.env_file),
        trial=services.workshop.trial(),
    )
