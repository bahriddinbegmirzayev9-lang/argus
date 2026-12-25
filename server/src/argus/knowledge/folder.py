"""The files of the library: originals, pictures and sound, in one folder for each source."""

import asyncio
import hashlib
import logging
import re
import shutil
from collections.abc import AsyncIterator, Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePath

from ..common import new_id
from ..errors import AppError, ErrorCode
from ..files.kinds import HEAD

log = logging.getLogger(__name__)

LARGEST = 8 * 1024**3
#: This much room always stays free on the disk.
_SPARE = 2 * 1024**3
_INCOMING = ".incoming"


@dataclass(frozen=True, slots=True)
class Arrived:
    """A file that was received and still has no place."""

    path: Path
    size: int
    digest: str
    head: bytes

    def discard(self) -> None:
        self.path.unlink(missing_ok=True)


def digest_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Folder:
    def __init__(self, root: Path) -> None:
        self.root = root

    def open(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.rmtree(self.root / _INCOMING, ignore_errors=True)

    def of(self, source_id: str) -> Path:
        """The folder of one source. It is made if there is none."""
        path = self.root / source_id
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        return path

    def file(self, source_id: str, name: str) -> Path:
        path = self.root / source_id / name
        if not path.is_file():
            raise AppError(404, ErrorCode.NOT_FOUND, "file")
        return path

    async def receive(self, pieces: AsyncIterator[bytes], *, most: int = LARGEST) -> Arrived:
        """Writes a file to the disk while it arrives, however large it is."""
        incoming = self.root / _INCOMING
        incoming.mkdir(exist_ok=True, mode=0o700)
        path = incoming / new_id()
        path.touch(mode=0o600)
        room = shutil.disk_usage(incoming).free - _SPARE
        size = 0
        digest = hashlib.sha256()
        head = b""
        try:
            with path.open("wb") as file:

                def take(piece: bytes) -> None:
                    file.write(piece)
                    digest.update(piece)

                async for piece in pieces:
                    size += len(piece)
                    if size > most:
                        raise AppError(413, ErrorCode.FILE_TOO_LARGE)
                    if size > room:
                        raise AppError(507, ErrorCode.DISK_FULL)
                    if len(head) < HEAD:
                        head += piece[: HEAD - len(head)]
                    await asyncio.to_thread(take, piece)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        if size == 0:
            path.unlink(missing_ok=True)
            raise AppError(422, ErrorCode.FILE_EMPTY)
        return Arrived(path, size, digest.hexdigest(), head)

    @contextmanager
    def workplace(self) -> Iterator[Path]:
        """An empty folder for something large that is only needed for a while."""
        path = self.root / _INCOMING / new_id()
        path.mkdir(parents=True, mode=0o700)
        try:
            yield path
        finally:
            shutil.rmtree(path, ignore_errors=True)

    def need_room(self, size: int) -> None:
        if shutil.disk_usage(self.root).free - _SPARE < size:
            raise AppError(507, ErrorCode.DISK_FULL)

    def move(self, path: Path, source_id: str) -> None:
        """Puts a file that was made elsewhere into the folder of a source. It keeps its name."""
        path.chmod(0o600)
        path.replace(self.of(source_id) / path.name)

    def keep(self, arrived: Arrived, source_id: str, name: str) -> str:
        """Gives a file that arrived its place. Returns what it is called there."""
        suffix = PurePath(name).suffix.lower()
        kept = f"original-{new_id()[:6]}" + (suffix if re.fullmatch(r"\.[a-z0-9]{1,8}", suffix) else "")
        arrived.path.rename(self.of(source_id) / kept)
        return kept

    def write(self, source_id: str, name: str, data: bytes) -> Path:
        path = self.of(source_id) / name
        path.touch(mode=0o600)
        path.write_bytes(data)
        return path

    def tidy(self, source_id: str, kept: Collection[str]) -> None:
        """Deletes what a source no longer needs, such as an earlier version of it."""
        folder = self.root / source_id
        if folder.is_dir():
            for path in folder.iterdir():
                if path.name not in kept:
                    path.unlink(missing_ok=True)

    def drop(self, source_id: str) -> None:
        shutil.rmtree(self.root / source_id, ignore_errors=True)

    def drop_unknown(self, known: Collection[str]) -> None:
        for path in self.root.iterdir():
            if path.is_dir() and path.name not in known and path.name != _INCOMING:
                log.info("The library no longer needs %s", path.name)
                shutil.rmtree(path, ignore_errors=True)

    def total_bytes(self) -> int:
        return sum(path.stat().st_size for path in self.root.rglob("*") if path.is_file())
