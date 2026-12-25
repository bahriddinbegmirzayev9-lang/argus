"""Which models can be used right now, and which one to use when the user has not chosen."""

import asyncio
import logging
import time
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

from ..errors import ErrorCode, ProviderError
from .base import Embedder, Model, Provider
from .names import renamed

log = logging.getLogger(__name__)

_KEEP_GOOD = 300.0
_KEEP_FAILED = 5.0
#: After an answer failed like this, the list of models may no longer be right.
_DOUBTFUL = frozenset({ErrorCode.NO_KEY, ErrorCode.BAD_KEY, ErrorCode.UNREACHABLE, ErrorCode.MODEL_MISSING})


@dataclass(frozen=True, slots=True)
class ProviderState:
    id: str
    label: str
    models: tuple[Model, ...] = ()
    error: ErrorCode | None = None
    detail: str = ""


@dataclass(frozen=True, slots=True)
class _Known:
    at: float
    setup: Hashable
    state: ProviderState


class Registry:
    def __init__(self, providers: Sequence[Provider]) -> None:
        #: In order of preference.
        self._providers = {provider.id: provider for provider in providers}
        self._known: dict[str, _Known] = {}
        self._reported: dict[str, ErrorCode] = {}
        self._locks = {provider.id: asyncio.Lock() for provider in providers}

    async def close(self) -> None:
        for provider in self._providers.values():
            await provider.close()

    def provider(self, provider_id: str) -> Provider | None:
        return self._providers.get(provider_id)

    def embedder(self) -> Embedder | None:
        """Who can turn texts into vectors on this computer."""
        return next((provider for provider in self._providers.values() if isinstance(provider, Embedder)), None)

    def answer_failed(self, provider_id: str, code: ErrorCode) -> None:
        """Takes note of a failed answer, so that a provider is not called connected when it is not."""
        if code in _DOUBTFUL:
            self._known.pop(provider_id, None)

    async def states(self, *, refresh: bool = False) -> list[ProviderState]:
        return list(await asyncio.gather(*(self._state(p, refresh) for p in self._providers.values())))

    async def state(self, provider_id: str, *, refresh: bool = False) -> ProviderState | None:
        provider = self._providers.get(provider_id)
        return await self._state(provider, refresh) if provider else None

    async def find(self, model_id: str | None) -> tuple[Provider, Model]:
        """The model with this id, or the usual one if none is given."""
        if model_id is None:
            states = await self.states()
            model = usual_model(states)
            if model is None:
                # With nothing to offer, the first real failure says more than "no models".
                failed = next((s for s in states if s.error not in (None, ErrorCode.UNREACHABLE)), None)
                raise ProviderError((failed and failed.error) or ErrorCode.NO_MODELS, failed.detail if failed else "")
            return self._providers[model.provider], model
        provider = self._providers.get(model_id.partition("/")[0])
        if provider is None:
            raise ProviderError(ErrorCode.MODEL_MISSING, model_id)
        for refresh in (False, True):  # A model may have been installed a moment ago.
            state = await self._state(provider, refresh)
            for model in state.models:
                if model.id == model_id:
                    return provider, model
        if state.error is not None:
            raise ProviderError(state.error, state.detail)
        raise ProviderError(ErrorCode.MODEL_MISSING, model_id)

    async def find_local(self) -> tuple[Provider, Model] | None:
        """The usual model among those on this computer."""
        model = usual_model(await self.states(), local=True)
        return (self._providers[model.provider], model) if model else None

    async def find_seeing(self, model_id: str | None, *, local: bool) -> tuple[Provider, Model] | None:
        """A model that can look at pictures: this one if it can, or else the first that can."""
        able = [
            model
            for state in await self.states()
            for model in state.models
            if model.vision and (model.local or not local) and not model.exceeds_memory
        ]
        model = next((model for model in able if model.id == model_id), able[0] if able else None)
        return (self._providers[model.provider], model) if model else None

    async def _state(self, provider: Provider, refresh: bool) -> ProviderState:
        asked = time.monotonic()
        async with self._locks[provider.id]:
            setup = provider.setup()
            known = self._known.get(provider.id)
            if known is not None and known.setup == setup:
                keep = _KEEP_FAILED if known.state.error else _KEEP_GOOD
                # A second caller that waited for the first one can use its answer, even when refreshing.
                if known.at >= asked or (not refresh and time.monotonic() - known.at < keep):
                    return known.state
            try:
                state = ProviderState(provider.id, provider.label, tuple(renamed(await provider.models())))
                if self._reported.pop(provider.id, None):
                    log.info("%s can be used now", provider.label)
            except ProviderError as error:
                if self._reported.get(provider.id) != error.code:
                    self._reported[provider.id] = error.code
                    log.info("%s cannot be used: %s", provider.label, error)
                state = ProviderState(provider.id, provider.label, error=error.code, detail=error.detail)
            except Exception:
                # An answer in a shape nobody expected must not take the other providers with it.
                log.exception("%s could not be read", provider.label)
                state = ProviderState(provider.id, provider.label, error=ErrorCode.PROVIDER_FAILED)
            self._known[provider.id] = _Known(time.monotonic(), setup, state)
            return state


def usual_model(states: Sequence[ProviderState], *, local: bool = False) -> Model | None:
    offered = [model for state in states for model in state.models if model.local or not local]
    return next((model for model in offered if not model.exceeds_memory), offered[0] if offered else None)
