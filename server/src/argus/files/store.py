"""Files attached to messages. Of a document only its text is kept, of a picture a cleaned-up copy."""

import asyncio
import logging
from collections.abc import Sequence
from pathlib import Path, PurePath
from typing import Any

from ..chat.store import ATTACHMENT_COLUMNS, attachment, missing
from ..common import Connection, new_id, now_ms
from ..db import Database
from ..errors import AppError, ErrorCode
from ..providers.base import Image
from ..schemas import Attachment
from .extract import extract

log = logging.getLogger(__name__)

LARGEST = 32 * 1024 * 1024
_UNSENT_FOR = 24 * 3600 * 1000
_SUFFIX = {"image/png": ".png", "image/jpeg": ".jpg"}


def clean_name(name: str) -> str:
    kept = "".join(char for char in PurePath(name.replace("\\", "/")).name if char.isprintable()).strip()
    if len(kept) > 120:
        suffix = PurePath(kept).suffix[:12]
        kept = kept[: 120 - len(suffix)].rstrip() + suffix
    return kept or "file"


class FileStore:
    def __init__(self, folder: Path, database: Database) -> None:
        self.folder = folder
        self._database = database
        #: How many files are read at the same time.
        self.slots = asyncio.Semaphore(2)

    def open(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)

    async def add(self, name: str, data: bytes) -> Attachment:
        async with self.slots:
            found, payload = await extract(data)
        file_id = new_id()
        path = None
        if found["kind"] == "image":
            path = self.folder / (file_id + _SUFFIX[found["media_type"]])
            await asyncio.to_thread(_write, path, payload)
        try:
            return await self._database.run(lambda db: self._insert(db, file_id, clean_name(name), len(data), found))
        except BaseException:
            if path is not None:
                path.unlink(missing_ok=True)
            raise

    def _insert(self, db: Connection, file_id: str, name: str, size: int, found: dict[str, Any]) -> Attachment:
        fields = ("kind", "media_type", "width", "height", "pages", "text", "text_chars")
        db.execute(
            "INSERT INTO attachments (id, name, size, created_at, kind, media_type, width, height, pages, text, "
            "text_chars) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (file_id, name, size, now_ms(), *(found.get(field) for field in fields)),
        )
        return self.info(db, [file_id])[0]

    @staticmethod
    def info(db: Connection, ids: Sequence[str]) -> list[Attachment]:
        """In the order asked for. Raises if one does not exist."""
        marks = ",".join("?" * len(ids))
        rows = db.execute(f"SELECT {ATTACHMENT_COLUMNS} FROM attachments a WHERE a.id IN ({marks})", ids)  # noqa: S608
        found = {row["id"]: attachment(row) for row in rows}
        if len(found) != len(set(ids)):
            raise missing("attachment")
        return [found[file_id] for file_id in ids]

    @staticmethod
    def texts(db: Connection, ids: Sequence[str]) -> dict[str, str]:
        found = {}
        for file_id in ids:
            row = db.execute("SELECT text FROM attachments WHERE id = ?", (file_id,)).fetchone()
            if row is not None and row["text"] is not None:
                found[file_id] = row["text"]
        return found

    def image_path(self, file_id: str) -> tuple[Path, str]:
        for media_type, suffix in _SUFFIX.items():
            path = self.folder / (file_id + suffix)
            if path.is_file():
                return path, media_type
        raise missing("image")

    def image(self, file_id: str) -> Image:
        path, media_type = self.image_path(file_id)
        return Image(media_type, path.read_bytes())

    def total_bytes(self) -> int:
        return sum(path.stat().st_size for path in self.folder.iterdir() if path.is_file())

    async def remove_unsent(self, file_id: str) -> None:
        """Forgets a file that was attached and taken out again before sending."""

        def work(db: Connection) -> None:
            sent = db.execute("SELECT 1 FROM message_attachments WHERE attachment_id = ?", (file_id,)).fetchone()
            if sent:
                raise AppError(409, ErrorCode.BUSY, "the file belongs to a message")
            if db.execute("DELETE FROM attachments WHERE id = ?", (file_id,)).rowcount == 0:
                raise missing("attachment")

        await self._database.run(work)
        await self.tidy()

    async def tidy(self) -> None:
        """Deletes pictures that no longer belong to anything, and files that were never sent."""

        def work(db: Connection) -> set[str]:
            db.execute(
                "DELETE FROM attachments WHERE created_at < ? "
                "AND NOT EXISTS (SELECT 1 FROM message_attachments l WHERE l.attachment_id = attachments.id)",
                (now_ms() - _UNSENT_FOR,),
            )
            return {row["id"] for row in db.execute("SELECT id FROM attachments WHERE kind = 'image'")}

        known = await self._database.run(work)

        def remove() -> None:
            for path in self.folder.iterdir():
                # A picture that is being added right now is not in the database yet.
                young = now_ms() - path.stat().st_mtime * 1000 < 60_000
                if path.stem not in known and (not young or path.suffix not in _SUFFIX.values()):
                    path.unlink(missing_ok=True)

        await asyncio.to_thread(remove)

    async def forget(self, ids: Sequence[str]) -> None:
        """Deletes the pictures of a deleted conversation at once."""

        def remove() -> None:
            for file_id in ids:
                for suffix in _SUFFIX.values():
                    (self.folder / (file_id + suffix)).unlink(missing_ok=True)

        await asyncio.to_thread(remove)


def _write(path: Path, data: bytes) -> None:
    path.touch(mode=0o600)
    path.write_bytes(data)
