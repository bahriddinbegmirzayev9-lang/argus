"""Fetches exact files from the internet, and nothing else.

Models are made by others and run on this computer. So it is written down in this program which files are meant, down
to the last byte. If a site hands out something else, it is thrown away. Nothing is fetched unless the user asks.
"""

import asyncio
import hashlib
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from .errors import AppError, ErrorCode
from .knowledge.folder import Arrived
from .links import fetch

#: Seconds for one file, also over a slow line.
_PATIENCE = 3600


@dataclass(frozen=True, slots=True)
class Exact:
    name: str
    address: str
    size: int
    #: What its content gives, as the site or this program's author has written it down: "sha256:…" or "md5:…".
    mark: str

    def lies_in(self, folder: Path) -> bool:
        path = folder / self.name
        return path.is_file() and path.stat().st_size == self.size


async def bring(file: Exact, folder: Path, told: Callable[[int], None] | None = None) -> None:
    """Puts the file into the folder, if it is not there already. Says how many bytes have arrived."""
    if file.lies_in(folder):
        return
    keep = partial(_keep, file, folder / f"{file.name}.part", told)
    arrived = (await fetch.fetch(file.address, keep, accept="*/*", patience=_PATIENCE)).file
    await asyncio.to_thread(arrived.path.rename, folder / file.name)


async def _keep(file: Exact, place: Path, told: Callable[[int], None] | None, parts: AsyncIterator[bytes]) -> Arrived:
    kind, _, wanted = file.mark.partition(":")
    mark, digest = hashlib.new(kind, usedforsecurity=False), hashlib.sha256()
    size, start = 0, b""
    try:
        await asyncio.to_thread(partial(place.parent.mkdir, parents=True, exist_ok=True, mode=0o700))
        with await asyncio.to_thread(place.open, "wb") as written:
            async for part in parts:
                size += len(part)
                if size > file.size:
                    break
                start = start or part[:64]
                mark.update(part)
                digest.update(part)
                await asyncio.to_thread(written.write, part)
                if told:
                    told(size)
        if size != file.size or mark.hexdigest() != wanted:
            raise AppError(502, ErrorCode.WRONG_FILE, f"{file.name}: {size} of {file.size} bytes")
    except BaseException as error:
        await asyncio.shield(asyncio.to_thread(partial(place.unlink, missing_ok=True)))
        if isinstance(error, OSError):
            raise AppError(507, ErrorCode.DISK_FULL) from error
        raise
    return Arrived(place, size, digest.hexdigest(), start)
