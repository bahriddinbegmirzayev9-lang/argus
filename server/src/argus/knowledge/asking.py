"""Requests to models on behalf of the library: which model may see what, and what it used."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import NamedTuple

from pydantic import BaseModel

from ..chat import store as chat
from ..common import Connection
from ..db import Database
from ..errors import ErrorCode, ProviderError
from ..providers.base import Message, Model, Provider, Usage
from ..providers.registry import Registry
from ..providers.structured import ask, tell

log = logging.getLogger(__name__)

#: Seconds for one request. Models on this computer are slow.
_PATIENCE = 180.0
_PATIENCE_LOCAL = 900.0


class By(NamedTuple):
    provider: Provider
    model: Model

    @property
    def local(self) -> bool:
        return self.model.local


class Asking:
    def __init__(self, database: Database, registry: Registry) -> None:
        self.database = database
        self._registry = registry
        #: Set while models on this computer may work for the library.
        self._free = asyncio.Event()
        self._free.set()
        self._local: set[asyncio.Task[object]] = set()

    async def find(self, wished: str | None, *, private: bool) -> By:
        """The wished model or the usual one. What is private is only shown to models on this computer."""
        if private:
            local = await self._registry.find_local()
            if local is None:
                raise ProviderError(ErrorCode.NO_MODELS, "a model on this computer is needed")
            if wished is None or wished == local[1].id:
                return By(*local)
            provider, model = await self._registry.find(wished)
            return By(provider, model) if model.local else By(*local)
        return By(*await self._registry.find(wished))

    async def find_seeing(self, wished: str | None, *, private: bool) -> By | None:
        """One that can look at pictures, if there is any."""
        found = await self._registry.find_seeing(wished, local=private)
        return By(*found) if found else None

    # A model on this computer does one thing at a time, and an answer is more urgent

    def step_aside(self) -> None:
        """Interrupts what models on this computer do for the library. It is asked again after `resume`."""
        self._free.clear()
        for task in self._local:
            task.cancel()

    def resume(self) -> None:
        self._free.set()

    async def in_turn[T](self, name: str, work: Callable[[], Awaitable[T]], *, local: bool) -> T:
        """Has a model work for the library. On this computer that waits while an answer is being written."""

        async def carry_out() -> T:
            async with asyncio.timeout(_PATIENCE_LOCAL if local else _PATIENCE):
                return await work()

        try:
            while local:
                await self._free.wait()
                task = asyncio.create_task(carry_out())
                self._local.add(task)
                try:
                    return await task
                except asyncio.CancelledError:
                    current = asyncio.current_task()
                    if self._free.is_set() or (current is not None and current.cancelling()):
                        task.cancel()
                        raise
                    log.info("Work for the library waits until an answer is finished")
                finally:
                    self._local.discard(task)
            return await carry_out()
        except TimeoutError:
            raise ProviderError(ErrorCode.TIMEOUT, name) from None

    async def ask[T: BaseModel](
        self, by: By, messages: Sequence[Message], shape: type[T], *, max_output: int = 2048
    ) -> T:
        """An answer with a fixed shape."""
        began = time.monotonic()
        found, used = await self.in_turn(
            by.model.id, lambda: ask(*by, list(messages), shape, max_output=max_output), local=by.local
        )
        await self._note(by, used, began)
        return found

    async def tell(self, by: By, messages: Sequence[Message], *, max_output: int = 4096) -> tuple[str, bool]:
        """An answer in plain text, and whether it is complete."""
        began = time.monotonic()
        text, ended = await self.in_turn(
            by.model.id, lambda: tell(*by, list(messages), max_output=max_output), local=by.local
        )
        await self._note(by, [ended.usage], began)
        return text, ended.reason != "length"

    async def _note(self, by: By, used: Sequence[Usage], began: float) -> None:
        duration = round((time.monotonic() - began) * 1000)

        def save(db: Connection) -> None:
            for usage in used:
                chat.add_usage(
                    db,
                    conversation_id=None,
                    provider=by.provider.id,
                    model=by.model.name,
                    purpose="learning",
                    usage=usage,
                    duration_ms=duration,
                )

        await self.database.run(save)
