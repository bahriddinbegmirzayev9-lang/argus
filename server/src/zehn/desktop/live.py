"""What the assistant sees while the user lets it watch their screen.

It watches for as long as the page stays open that has asked for it, and a sign on the screen says so all the time.
What has changed is kept in memory as a few pictures, for some minutes. They go to a model only together with
something that the user says, and never to the disk.
"""

import asyncio
import logging
import time
from collections import deque
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..errors import AppError
from ..schemas import LiveEnd, LiveState
from .pictures import Shot, has_changed
from .sign import Sign

if TYPE_CHECKING:
    from .bridge import Desktop, Glance, Open

log = logging.getLogger(__name__)

_EVERY = 0.4
#: How many moments are kept, for how many seconds, and how many of them a model is given with a question.
_MOST, _KEPT, _GIVEN = 6, 180.0, 2
#: A picture is taken once nothing is drawn any more. Where something always is, as in a video, every few seconds.
_CALM, _OFTEN, _SELDOM = 0.35, 1.0, 3.0
#: How often it is looked up whether it may go on, and how often the page is told that it does.
_CHECKED, _BEAT = 2.0, 10.0
#: It ends if the user says nothing to the assistant for so long.
_REST = 30 * 60.0
_OFF = LiveState(on=False, ended=None, program=None, title=None, hidden=False)
_NEVER = float("-inf")


@dataclass(frozen=True, slots=True)
class Moment:
    """Something that the user had in front of them."""

    at: float
    open: "Open"
    shot: Shot

    @property
    def ago(self) -> int:
        return round(time.monotonic() - self.at)


class Live:
    def __init__(self, desktop: "Desktop", *, signs: bool) -> None:
        self._desktop = desktop
        self._signs = signs
        #: The page that has asked for it. Another one takes it over.
        self._who: object | None = None
        self._why: LiveEnd | None = None
        self._moments = deque[Moment](maxlen=_MOST)
        #: When the last picture was taken, up to when a model knows them, and when the user has said something.
        self._taken = self._told = self._used = _NEVER
        #: Where the mouse was seen last above a window: which one, where, and when.
        self._pointed: tuple[int, tuple[int, int], float] | None = None
        self.state = _OFF

    @property
    def is_on(self) -> bool:
        return self._who is not None and self._why is None

    async def watch(self, language: str, may_see: Callable[[], Awaitable[bool]]) -> AsyncGenerator[LiveState | None]:
        """Tells what lies in front of the user whenever that is something else. None: nothing new."""
        me = self._who = object()
        self._why = None
        self._moments.clear()
        self._taken = self._told = _NEVER
        self._used = time.monotonic()
        loop = asyncio.get_running_loop()

        def stop() -> None:
            loop.call_soon_threadsafe(self._end, "sign")

        sign = Sign(self._desktop.session.display, language, stop, "eye") if self._signs else None
        told = beat = checked = _NEVER
        try:
            while self._who is me and self._why is None:
                now = time.monotonic()
                if now - checked >= _CHECKED:
                    checked = now
                    if (why := await self._why_not(may_see)) is not None:
                        self._end(why)
                        break
                before = self.state
                await self._see()
                if self.state != before or now - beat >= _BEAT:
                    beat = now
                    yield self.state if self.state != before or told == _NEVER else None
                    told = now
                await asyncio.sleep(_EVERY)
            yield _OFF.model_copy(update={"ended": self._why if self._who is me else "taken"})
        finally:
            if self._who is me:
                self._who, self.state = None, _OFF
                self._moments.clear()
                self._pointed = None
            if sign is not None:
                await asyncio.to_thread(sign.end)

    def _end(self, why: LiveEnd) -> None:
        self._why = why

    async def _why_not(self, may_see: Callable[[], Awaitable[bool]]) -> LiveEnd | None:
        if time.monotonic() - self._used > _REST:
            return "rest"
        if not await may_see():
            return "permission"
        return "locked" if await self._desktop.is_locked() else None

    async def _see(self) -> None:
        try:
            glance = await self._desktop.glance(self._taken)
        except AppError:
            self._end("lost")
            return
        front = glance.front
        covered = glance.top is not None and glance.top is not front and not glance.top.is_own
        self.state = LiveState(
            on=True,
            ended=None,
            program=front.program if front else None,
            title=front.window.title if front else None,
            hidden=covered,
        )
        if front is None:
            return
        if glance.top is front and front.window.holds(*glance.pointer):
            self._pointed = front.window.id, glance.pointer, time.monotonic()
        if self._desktop.holder is None:  # Otherwise it sees its own steps anyway.
            await self._keep(front, glance)

    async def _keep(self, front: "Open", glance: "Glance") -> None:
        now, last = time.monotonic(), self._moments[-1] if self._moments else None
        is_other = last is None or (last.open.window.id, last.open.window.title) != (
            front.window.id,
            front.window.title,
        )
        if not is_other and glance.changed <= self._taken:
            return
        if now - self._taken < (_OFTEN if is_other or now - glance.changed >= _CALM else _SELDOM):
            return
        try:
            shot = await self._desktop.picture(front.window)
        except AppError:
            return  # It has just been closed.
        self._taken = now
        if shot is not None and (is_other or last is None or await asyncio.to_thread(has_changed, last.shot, shot)):
            self._moments.append(Moment(now, front, shot))

    # For whoever answers the user

    def used(self) -> None:
        """The user has said something."""
        self._used = time.monotonic()

    def earlier(self, window: int, shot: Shot | None) -> list[Moment]:
        """What the user had in front of them before this, as far as no model knows it. The oldest first."""
        now = time.monotonic()
        new = [one for one in self._moments if one.at > self._told and now - one.at < _KEPT]
        self._told = now
        while new and new[-1].open.window.id == window and not has_changed(new[-1].shot, shot):
            new.pop()
        return new[-_GIVEN:]

    def pointed(self, window: int) -> tuple[int, int] | None:
        """Where on the screen the user's mouse was last above a window, if that is not long ago."""
        if self._pointed is None or self._pointed[0] != window or time.monotonic() - self._pointed[2] > _KEPT:
            return None
        return self._pointed[1]
