"""Arrangements of the spatial workspace, and the three-dimensional objects that can be shown in it."""

import asyncio
import re
import sqlite3
import struct
from collections.abc import AsyncIterator
from pathlib import Path

from pydantic import TypeAdapter

from .common import Connection, new_id, now_ms
from .db import Database
from .errors import AppError, ErrorCode
from .files.store import LARGEST
from .knowledge.folder import Arrived, Folder
from .schemas import Body, BodyKind, Layout, LayoutText, SpaceItem

LARGEST_BODY = LARGEST
MOST_LAYOUTS = 60
MOST_BODIES = 200

_ITEMS = TypeAdapter(list[SpaceItem])


# Arrangements


def layouts(db: Connection) -> list[Layout]:
    return [_layout(row) for row in db.execute("SELECT * FROM layouts ORDER BY created_at, id")]


def add_layout(db: Connection, text: LayoutText) -> Layout:
    if db.execute("SELECT count(*) FROM layouts").fetchone()[0] >= MOST_LAYOUTS:
        raise AppError(409, ErrorCode.TOO_MANY, str(MOST_LAYOUTS))
    layout_id, now = new_id(), now_ms()
    db.execute(
        "INSERT INTO layouts (id, name, width, height, items, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (layout_id, text.name, text.width, text.height, _ITEMS.dump_json(text.items).decode(), now, now),
    )
    return _read(db, layout_id)


def change_layout(db: Connection, layout_id: str, text: LayoutText) -> Layout:
    db.execute(
        "UPDATE layouts SET name = ?, width = ?, height = ?, items = ?, updated_at = ? WHERE id = ?",
        (text.name, text.width, text.height, _ITEMS.dump_json(text.items).decode(), now_ms(), layout_id),
    )
    return _read(db, layout_id)


def remove_layout(db: Connection, layout_id: str) -> None:
    if not db.execute("DELETE FROM layouts WHERE id = ?", (layout_id,)).rowcount:
        raise AppError(404, ErrorCode.NOT_FOUND, "layout")


def _read(db: Connection, layout_id: str) -> Layout:
    row = db.execute("SELECT * FROM layouts WHERE id = ?", (layout_id,)).fetchone()
    if row is None:
        raise AppError(404, ErrorCode.NOT_FOUND, "layout")
    return _layout(row)


def _layout(row: sqlite3.Row) -> Layout:
    return Layout.model_validate({**dict(row), "items": _ITEMS.validate_json(row["items"])})


# Objects


def kind_of(head: bytes, size: int) -> BodyKind | None:
    """What a file holds. Its name is not enough: anything can be called model.stl."""
    if head[:4] == b"glTF":
        return "glb"
    if len(head) >= 84 and size == 84 + 50 * struct.unpack_from("<I", head, 80)[0]:
        return "stl"
    start = head[:4096].decode("utf-8", "replace")
    if start.lstrip().startswith("solid") and "facet" in start:
        return "stl"
    if re.search(r"^v\s+-?[\d.]+(e-?\d+)?\s+-?[\d.]+", start, re.MULTILINE | re.IGNORECASE):
        return "obj"
    return None


class Bodies:
    """The user's own objects. They are only shown in the page, and no model ever sees them."""

    def __init__(self, folder: Path, database: Database) -> None:
        self._folder = Folder(folder)
        self._database = database

    async def open(self) -> None:
        self._folder.open()
        known = {body.id for body in await self.all()}
        await asyncio.to_thread(self._folder.drop_unknown, known)

    async def all(self) -> list[Body]:
        return await self._database.run(
            lambda db: [
                Body.model_validate(dict(row))
                for row in db.execute("SELECT * FROM bodies ORDER BY created_at DESC, id")
            ]
        )

    async def add(self, name: str, pieces: AsyncIterator[bytes]) -> Body:
        arrived = await self._folder.receive(pieces, most=LARGEST_BODY)
        try:
            return await self._keep(Path(name).name.strip()[:200] or "?", arrived)
        finally:
            arrived.path.unlink(missing_ok=True)

    async def _keep(self, name: str, arrived: Arrived) -> Body:
        kind = kind_of(arrived.head, arrived.size)
        if kind is None:
            raise AppError(415, ErrorCode.FILE_UNSUPPORTED, name)
        body = Body(id=new_id(), name=name, kind=kind, size=arrived.size, created_at=now_ms())

        def note(db: Connection) -> None:
            if db.execute("SELECT count(*) FROM bodies").fetchone()[0] >= MOST_BODIES:
                raise AppError(409, ErrorCode.TOO_MANY, str(MOST_BODIES))
            db.execute(
                "INSERT INTO bodies (id, name, kind, size, created_at) VALUES (?, ?, ?, ?, ?)",
                (body.id, body.name, body.kind, body.size, body.created_at),
            )
            arrived.path.rename(self._folder.of(body.id) / "body")

        await self._database.run(note)
        return body

    async def path(self, body_id: str) -> Path:
        # An unknown one is asked for in the database first: its name must not lead anywhere else.
        await self._database.run(lambda db: _known(db, body_id))
        return self._folder.file(body_id, "body")

    async def remove(self, body_id: str) -> None:
        def forget(db: Connection) -> None:
            _known(db, body_id)
            db.execute("DELETE FROM bodies WHERE id = ?", (body_id,))

        await self._database.run(forget)
        self._folder.drop(body_id)


def _known(db: Connection, body_id: str) -> None:
    if db.execute("SELECT 1 FROM bodies WHERE id = ?", (body_id,)).fetchone() is None:
        raise AppError(404, ErrorCode.NOT_FOUND, "body")
