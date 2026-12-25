"""Copies of everything that is stored, and going back to one of them.

A backup is a folder: the whole database, the pictures and the files of the library. Those take no more room,
because they never change and are shared with the original. Backups hold what was deleted later, so they are not
kept for long: a week of daily ones, and the last three of those that Argus makes before an update or before going
back to another backup.
"""

import asyncio
import logging
import re
import shutil
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import cast

from . import choices, journal
from .chat import store as chat
from .common import Connection, now_ms
from .creator.mode import Lock
from .db import SHARED, DamagedCopy, Database, DatabaseTooNew, Reason, link_files, open_copy
from .errors import AppError, ErrorCode
from .schemas import Actor, Backup, BackupOverview, BackupPolicy

log = logging.getLogger(__name__)

USUAL_POLICY = BackupPolicy(daily=True)
DAILY_KEPT = 7
_KEPT: dict[Reason, int] = {"daily": DAILY_KEPT, "update": 3, "restore": 3}
_MOST_MANUAL = 20
_DAY = 24 * 3600 * 1000
#: Seconds until the first look, so that it does not slow down the start, and between two of them.
_FIRST_LOOK = 60.0
_LOOK_EVERY = 1800.0
_ID = re.compile(r"\d{4}-\d{2}-\d{2}-\d{6}-(daily|manual|update|restore)-[0-9a-f]{4}")
_COUNTED = ("conversations", "memories", "sources")
#: What a table was called in older versions.
_FORMER = {"sources": "documents"}


class Backups:
    def __init__(self, database: Database) -> None:
        self._database = database
        self._folder = database.path.parent / "backups"
        self._known: dict[str, tuple[int, int, int]] = {}
        self._watch: asyncio.Task[None] | None = None
        #: One at a time.
        self._lock = asyncio.Lock()

    def open(self) -> None:
        if self._folder.is_dir():
            for unfinished in self._folder.glob(".*"):
                shutil.rmtree(unfinished, ignore_errors=True)
        self._watch = asyncio.create_task(self._look(), name="backups")

    async def close(self) -> None:
        if self._watch is not None:
            self._watch.cancel()
            await asyncio.wait({self._watch})

    # Reading

    def _path(self, backup_id: str) -> Path:
        path = self._folder / backup_id
        if not _ID.fullmatch(backup_id) or not path.is_dir():
            raise AppError(404, ErrorCode.NOT_FOUND, "backup")
        return path

    def _list(self) -> list[Backup]:
        if not self._folder.is_dir():
            return []
        found = [self._read(path) for path in self._folder.iterdir() if _ID.fullmatch(path.name)]
        return sorted((backup for backup in found if backup), key=lambda b: (b.made_at, b.id), reverse=True)

    def _read(self, path: Path) -> Backup | None:
        match = _ID.fullmatch(path.name)
        database = path / "zehn.db"
        if match is None or not database.is_file():
            return None
        if path.name not in self._known:
            self._known[path.name] = _counts(database)
        conversations, memories, sources = self._known[path.name]
        state = database.stat()
        shared = [p for folder in SHARED for p in (path / folder).rglob("*") if p.is_file()]
        only_here = [p.stat() for p in shared]
        return Backup(
            id=path.name,
            made_at=round(state.st_mtime * 1000),
            reason=cast(Reason, match[1]),
            bytes=state.st_size + sum(info.st_size for info in only_here if info.st_nlink == 1),
            conversations=conversations,
            memories=memories,
            sources=sources,
        )

    async def overview(self) -> BackupOverview:
        policy = await self._database.run(lambda db: choices.read(db, USUAL_POLICY))
        return BackupOverview(
            backups=await asyncio.to_thread(self._list), policy=policy, kept=DAILY_KEPT, folder=str(self._folder)
        )

    # Making and deleting

    async def make(self, actor: Actor = "user") -> Backup:
        async with self._lock:
            return await asyncio.to_thread(self._make, actor)

    async def make_before_update(self) -> None:
        """Before other code gets to work with the database."""
        async with self._lock:
            await asyncio.to_thread(self._database.back_up, "update")
            await asyncio.to_thread(self._tidy)

    def _make(self, actor: Actor) -> Backup:
        if sum(backup.reason == "manual" for backup in self._list()) >= _MOST_MANUAL:
            raise AppError(409, ErrorCode.TOO_MANY, f"{_MOST_MANUAL} backups")
        path = self._database.back_up("manual")
        self._database.run_now(lambda db: journal.write(db, actor, "backup_made", path.name))
        backup = self._read(path)
        assert backup is not None  # noqa: S101
        return backup

    async def delete(self, backup_id: str) -> None:
        async with self._lock:
            path = self._path(backup_id)
            await asyncio.to_thread(shutil.rmtree, path)
            self._known.pop(backup_id, None)
            await self._database.run(lambda db: journal.write(db, "user", "backup_deleted", backup_id))

    async def set_policy(self, wanted: BackupPolicy) -> BackupPolicy:
        def work(db: Connection) -> BackupPolicy:
            changed = journal.differences(choices.read(db, USUAL_POLICY), wanted)
            if changed:
                choices.write(db, wanted)
                journal.write(db, "user", "backups_changed", None, changed)
            return wanted

        return await self._database.run(work)

    # Every day

    async def _look(self) -> None:
        pause = _FIRST_LOOK
        while True:
            await asyncio.sleep(pause)
            pause = _LOOK_EVERY
            try:
                await self.make_daily()
            except Exception:
                log.exception("The daily backup failed")

    async def make_daily(self) -> bool:
        """Makes a backup if the last one is a day old. Deletes those that are no longer needed either way."""
        async with self._lock:
            policy = await self._database.run(lambda db: choices.read(db, USUAL_POLICY))
            backups = await asyncio.to_thread(self._list)
            # A clock that was set back must not stop the backups.
            recent = [backup for backup in backups if 0 <= now_ms() - backup.made_at < _DAY]
            wanted = policy.daily and not recent and await self._database.run(_holds_something)
            if wanted:
                await asyncio.to_thread(self._database.back_up, "daily")
            await asyncio.to_thread(self._tidy)
            return wanted

    def _tidy(self) -> None:
        backups = self._list()
        for reason, kept in _KEPT.items():
            for backup in [backup for backup in backups if backup.reason == reason][kept:]:
                shutil.rmtree(self._folder / backup.id, ignore_errors=True)
                self._known.pop(backup.id, None)

    # Going back

    async def restore(self, backup_id: str) -> None:
        """Everything becomes as it was then, except for the journal and the creator's passphrase.

        What is there now is kept as a backup of its own. Nothing may be writing answers meanwhile.
        """
        async with self._lock:
            path = self._path(backup_id)

            def carry(db: Connection) -> Callable[[Connection], None]:
                entries = journal.everything(db)
                # Otherwise an old backup would be a way around a passphrase that was set later.
                lock = choices.read(db, Lock())

                def put_back(db: Connection) -> None:
                    journal.carry_over(db, entries)
                    choices.write(db, lock)
                    chat.recover(db)
                    journal.write(db, "creator", "backup_restored", backup_id)

                return put_back

            def work() -> None:
                self._database.replace_with(path / "zehn.db", carry)
                for name in SHARED:
                    link_files(path / name, self._database.path.parent / name)
                self._tidy()

            try:
                await asyncio.to_thread(work)
            except DamagedCopy as error:
                log.warning("%s", error)
                raise AppError(409, ErrorCode.BACKUP_DAMAGED, backup_id) from None
            except DatabaseTooNew as error:
                raise AppError(409, ErrorCode.BACKUP_DAMAGED, str(error)) from None


def _counts(database: Path) -> tuple[int, int, int]:
    """How much a backup holds. An older one may not know all kinds of things yet."""
    found = []
    try:
        with closing(open_copy(database)) as copy:
            tables = {row[0] for row in copy.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            for wanted in _COUNTED:
                table = wanted if wanted in tables else _FORMER.get(wanted)
                query = f"SELECT count(*) FROM {table}"  # noqa: S608
                found.append(int(copy.execute(query).fetchone()[0]) if table in tables else 0)
    except sqlite3.Error:
        return 0, 0, 0
    return found[0], found[1], found[2]


def _holds_something(db: Connection) -> bool:
    tables = (*_COUNTED, "rules")
    return any(db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() for table in tables)  # noqa: S608
