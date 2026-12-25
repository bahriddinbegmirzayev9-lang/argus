"""All tools, and what they work with, put together once."""

import shutil
from collections.abc import Callable
from functools import partial
from typing import Any

from .. import sandbox
from ..config import Settings
from ..db import Database
from ..desktop.bridge import Desktop
from ..knowledge.service import Learning
from ..skills.trying import Trying
from ..workshop.changes import Workshop
from ..workshop.working import check_tool
from .acting import Acting
from .code import Runner, code_tools
from .desk import Shown, desk_tools
from .files import file_tools
from .keeping import Keeper, still_wanted
from .knowing import knowing_tools
from .places import Places
from .shell import shell_tool
from .skilled import skill_tools
from .thinking import CALCULATE, CLOCK, PLAN
from .tools import Tool
from .web import web_tools

#: They belong to the Learning Center, skills and Creator Mode.
_EXTRA = {"search_library", "add_source", "use_skill", "propose_skill", "check_code"}


class Toolbox:
    def __init__(
        self,
        database: Database,
        learning: Learning,
        settings: Settings,
        search_engine: Callable[[], str | None],
        trying: Trying,
        workshop: Workshop,
        desktop: Desktop,
    ) -> None:
        self._database = database
        #: Pictures that belong to questions which the user is asked now.
        self.shown = Shown()
        self._rooms = settings.rooms
        self.search_engine = search_engine
        self.places = Places(settings.work, settings.protected, settings.roots or None)
        self.keeper = Keeper(settings.kept)
        receive = partial(learning.folder.receive)
        runner = Runner(database, self.keeper, settings.rooms)
        tools: list[Tool[Any]] = [
            PLAN,
            CALCULATE,
            CLOCK,
            *knowing_tools(database, learning),
            *web_tools(database, receive, search_engine),
            *file_tools(database, self.places, self.keeper),
            *code_tools(runner, self.places),
            *skill_tools(database, self.places, runner, trying),
            *desk_tools(desktop, self.places, self.shown),
            shell_tool(runner, self.places, desktop, settings.protected),
            check_tool(workshop),
        ]
        self.acting = Acting(
            database,
            self.places,
            self.keeper,
            [tool for tool in tools if settings.extras or tool.name not in _EXTRA],
            workshop,
            desktop,
            sandbox=sandbox.available(),
        )

    async def open(self) -> None:
        self.places.open()
        self.keeper.open()
        # What programs left behind when the server was stopped.
        shutil.rmtree(self._rooms, ignore_errors=True)
        self.keeper.tidy(await self._database.run(still_wanted))
