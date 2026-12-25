"""Has a model look at the pictures of one source, however many there are, and remembers what was not looked at."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field

from ..errors import ErrorCode, ProviderError
from ..providers.base import Image
from .asking import Asking, By
from .folder import Folder
from .order import Order
from .sight import MEMO, Look, Memo, Seen, Sight
from .sources import Shown, picture_file

log = logging.getLogger(__name__)

#: The most pictures that a model looks at in one go. The rest can follow when the user asks for it.
MOST_LOOKS = 300
AT_ONCE = 3
#: Failures that say nothing about the next picture.
_ONLY_THIS_ONE = frozenset(
    {ErrorCode.FILTERED, ErrorCode.TOO_LONG, ErrorCode.REFUSED_REQUEST, ErrorCode.EMPTY_ANSWER}
)


@dataclass(slots=True)
class Looked:
    """What became of the pictures, by their numbers."""

    seen: dict[int, Seen] = field(default_factory=dict)
    #: Those that nobody looked at, because something went wrong.
    missed: list[int] = field(default_factory=list)
    #: Those that were too many.
    left: list[int] = field(default_factory=list)
    #: What went wrong, if it stopped everything.
    trouble: ErrorCode | None = None

    @property
    def unclear(self) -> list[int]:
        """Those that cannot be read, or not all of them."""
        return sorted(number for number, seen in self.seen.items() if seen.unclear or not seen.readable)


class Looking:
    def __init__(self, folder: Folder, asking: Asking) -> None:
        self._folder = folder
        self._asking = asking
        self._sight = Sight(asking)

    async def seer(self, order: Order) -> By | None:
        """The model that looks at the pictures of a source, if there is one that may."""
        return await self._asking.find_seeing(order.wishes.model, private=order.private)

    async def look(
        self,
        order: Order,
        by: By,
        wanted: Sequence[tuple[int, Look]],
        picture_of: Callable[[int], Awaitable[Image | None]],
    ) -> Looked:
        """Several at a time. What was looked at before is not asked again. A picture that is None is empty."""
        looked = Looked()
        memo = Memo(self._folder.of(order.source_id) / MEMO)
        slots = asyncio.Semaphore(1 if by.local else AT_ONCE)
        language = order.wishes.language
        done = asked = 0

        async def one(number: int, what: Look) -> None:
            nonlocal asked
            picture = await picture_of(number) if looked.trouble is None else None
            if looked.trouble is not None:
                looked.missed.append(number)
                return
            if picture is None:
                looked.seen[number] = Seen("")
                return
            if not self._sight.knows(by, [picture], what, language, memo):
                if asked >= MOST_LOOKS:
                    looked.left.append(number)
                    return
                asked += 1
            try:
                looked.seen[number] = await self._sight.look(by, [picture], what, language, memo)
            except ProviderError as error:
                log.warning("A picture could not be looked at: %s", error)
                looked.missed.append(number)
                if error.code not in _ONLY_THIS_ONE:
                    looked.trouble = error.code

        async def in_turn(number: int, what: Look) -> None:
            nonlocal done
            async with slots:
                await one(number, what)
                done += 1
                order.report("looking", done / len(wanted))

        order.report("looking", 0)
        async with asyncio.TaskGroup() as group:
            for number, what in wanted:
                group.create_task(in_turn(number, what))
        return looked

    async def look_once(self, order: Order, by: By, image: Image) -> Seen:
        """A picture that is all there is of a source."""
        order.report("looking", None)
        return await self._sight.look(by, [image], "picture", order.wishes.language)

    async def keep(self, order: Order, shown: Shown, data: bytes) -> None:
        """Puts the file of a picture into the folder of its source."""
        name = picture_file(shown.id, shown.media_type)
        await asyncio.to_thread(self._folder.write, order.source_id, name, data)

    async def kept(self, order: Order, shown: Shown) -> Image:
        path = self._folder.file(order.source_id, picture_file(shown.id, shown.media_type))
        return Image(shown.media_type, await asyncio.to_thread(path.read_bytes))
