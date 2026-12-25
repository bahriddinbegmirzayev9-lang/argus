"""The parts of the server, put together once and handed to every request."""

import asyncio
import fcntl
import os
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import Annotated, Any, cast

from fastapi import Depends, Request

from . import choices
from .agent.toolbox import Toolbox
from .backups import Backups
from .chat import store
from .chat.runs import Runs
from .common import now_ms
from .config import Settings, read_environment
from .creator.commands import Commands
from .creator.mode import Mode
from .creator.proposals import Proposals
from .db import Database
from .desktop import session
from .desktop.air import Air
from .desktop.bridge import Desktop
from .errors import AppError, ErrorCode
from .export import drop_leftovers
from .files.store import FileStore
from .hands import CameraModel
from .knowledge.service import Learning
from .memory.service import Memories
from .providers import deepseek, ollama
from .providers.base import Provider
from .providers.registry import Registry
from .schemas import MousePace
from .skills.trying import Trying
from .spaces import Bodies
from .speech.listen import Listener
from .voice.service import Voice
from .workshop.changes import Workshop


class AlreadyRunning(Exception):
    """Another server uses the same data folder."""


class Requests:
    """Requests that wait for a model themselves, so that "stop everything" can end them too."""

    def __init__(self) -> None:
        self._running: set[asyncio.Task[Any]] = set()
        self._stopped: set[asyncio.Task[Any]] = set()

    async def wait_for[T](self, work: Coroutine[Any, Any, T]) -> T:
        task = asyncio.create_task(work)
        self._running.add(task)
        try:
            return await task
        except asyncio.CancelledError:
            if task in self._stopped:
                raise AppError(409, ErrorCode.STOPPED) from None
            raise
        finally:
            self._running.discard(task)
            self._stopped.discard(task)

    def stop(self) -> None:
        for task in self._running:
            self._stopped.add(task)
            task.cancel()


@dataclass(slots=True)
class Services:
    settings: Settings
    database: Database
    files: FileStore
    runs: Runs
    memories: Memories
    learning: Learning
    toolbox: Toolbox
    trying: Trying
    mode: Mode
    commands: Commands
    proposals: Proposals
    workshop: Workshop
    desktop: Desktop
    #: The user's own hand, seen by the camera, as the mouse.
    air: Air
    hands: CameraModel
    faces: CameraModel
    voice: Voice
    bodies: Bodies
    backups: Backups
    registry: Registry
    requests: Requests = field(default_factory=Requests)
    started_at: int = field(default_factory=now_ms)
    _lock: int | None = None

    @classmethod
    def create(
        cls,
        settings: Settings,
        providers: Sequence[Provider] | None = None,
        restart: Callable[[], None] | None = None,
        desktop: Desktop | None = None,
        air: Air | None = None,
    ) -> "Services":
        database = Database(settings.database)
        files = FileStore(settings.files, database)
        registry = Registry(real_providers(settings) if providers is None else providers)
        memories = Memories(database, registry)
        learning = Learning(database, registry, settings.library, Listener(settings.speech))
        trying = Trying(database, registry, settings.rooms)
        backups = Backups(database)
        workshop = Workshop(database, settings, backups.make_before_update, restart)
        desktop = desktop or Desktop(session.look(settings.surroundings))
        search_engine = partial(_search_engine, settings)
        toolbox = Toolbox(database, learning, settings, search_engine, trying, workshop, desktop)
        runs = Runs(database, files, memories, learning, toolbox.acting, registry.answer_failed, desktop.hand)
        workshop.is_working = runs.is_working
        desktop.is_asking = runs.is_asking
        desktop.stop_answer = runs.stop_soon
        return cls(
            settings=settings,
            database=database,
            files=files,
            runs=runs,
            memories=memories,
            learning=learning,
            toolbox=toolbox,
            trying=trying,
            mode=Mode(database, desktop.hand),
            commands=Commands(database, registry, back_up=lambda: backups.make("creator")),
            proposals=Proposals(database, registry, toolbox.acting.tools),
            workshop=workshop,
            desktop=desktop,
            air=air or Air(desktop.session, opens_twice=desktop.opens_twice),
            hands=CameraModel(settings.models, "hand"),
            faces=CameraModel(settings.models, "face"),
            voice=Voice(database, learning.listener, settings.models),
            bodies=Bodies(settings.bodies, database),
            backups=backups,
            registry=registry,
        )

    async def open(self) -> None:
        self.settings.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._lock = os.open(self.settings.data_dir / "lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise AlreadyRunning(str(self.settings.data_dir)) from None
        drop_leftovers(self.settings.data_dir)
        self.database.open()
        self.files.open()
        await self.database.run(store.recover)
        self.desktop.pace = (await self.database.run(partial(choices.read, usual=MousePace()))).pace
        await self.files.tidy()
        await self.learning.open()
        await self.toolbox.open()
        await self.bodies.open()
        await self.workshop.open()
        self.memories.tend()
        self.backups.open()

    async def stop(self, *, library: bool = True) -> int:
        """Ends everything that a model does now. Returns how many answers were being written."""
        self.requests.stop()
        stopped = await self.runs.stop_all()
        await self.memories.stop()
        if library:
            await self.learning.stop()
        return stopped

    async def restore(self, backup_id: str) -> None:
        """Goes back to a backup."""
        await self.stop()
        await self.learning.close()
        try:
            await self.backups.restore(backup_id)
        finally:
            await self.learning.open()
        self.mode.end()
        self.memories.tend()

    async def close(self) -> None:
        await self.backups.close()
        await self.runs.close()
        await self.voice.close()
        await self.learning.close()
        await self.memories.stop()
        await self.registry.close()
        await asyncio.to_thread(self.air.close)
        await asyncio.to_thread(self.desktop.close)
        self.database.close()
        if self._lock is not None:
            os.close(self._lock)
            self._lock = None


def _search_engine(settings: Settings) -> str | None:
    """The address of the user's own SearXNG, if there is one."""
    return read_environment(settings.env_file).get("ARGUS_SEARCH_URL")


def real_providers(settings: Settings) -> list[Provider]:
    """In order of preference. Both read `.env` again for every request."""

    def access() -> deepseek.Access:
        env = read_environment(settings.env_file)
        return deepseek.Access(env.get("DEEPSEEK_API_KEY"), env.get("DEEPSEEK_BASE_URL", deepseek.DEFAULT_URL))

    def options() -> ollama.Options:
        env = read_environment(settings.env_file)
        context = env.get("OLLAMA_CONTEXT", "")
        return ollama.Options(
            env.get("OLLAMA_BASE_URL", ollama.DEFAULT_URL),
            max(2048, int(context)) if context.isdigit() else ollama.DEFAULT_CONTEXT,
        )

    return [deepseek.DeepSeek(access), ollama.Ollama(options)]


def _services(request: Request) -> Services:
    return cast(Services, request.app.state.services)


type InServices = Annotated[Services, Depends(_services)]


async def _with_extras(services: InServices) -> None:
    if not services.settings.extras:
        raise AppError(404, ErrorCode.NOT_FOUND)


#: For everything that is not there unless the extras are turned on.
WITH_EXTRAS = [Depends(_with_extras)]
