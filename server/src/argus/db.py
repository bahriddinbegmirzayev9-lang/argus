"""SQLite storage with migrations.

Work is a function that receives a connection. It runs as one transaction in a worker thread, so either
all of it is saved or none of it, and the server stays responsive meanwhile.
"""

import asyncio
import logging
import os
import shutil
import sqlite3
import threading
from collections.abc import Callable
from datetime import datetime
from importlib import resources
from pathlib import Path
from typing import Literal

from .common import Connection, new_id
from .search import simplify

log = logging.getLogger(__name__)

type Reason = Literal["daily", "manual", "update", "restore"]

#: Folders beside the database whose files belong to it: pictures from conversations, and the library.
SHARED = ("files", "library", "bodies")


class DatabaseTooNew(Exception):
    """The database was written by a newer version of Argus."""


class DamagedCopy(Exception):
    """A backup that cannot be read."""


def migrations() -> list[tuple[int, str]]:
    folder = resources.files("argus") / "migrations"
    scripts = [(int(f.name[:4]), f.read_text("utf-8")) for f in folder.iterdir() if f.name.endswith(".sql")]
    return sorted(scripts)


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._connection: Connection | None = None

    def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Conversations are private, so other users of this computer cannot read the file.
        self.path.touch(mode=0o600)
        connection = sqlite3.connect(self.path, autocommit=True, check_same_thread=False, timeout=5)
        connection.row_factory = sqlite3.Row
        for option in (
            "journal_mode = WAL",
            "synchronous = NORMAL",
            "foreign_keys = ON",
            "trusted_schema = OFF",
            # Deleted conversations are overwritten, not just forgotten.
            "secure_delete = ON",
        ):
            connection.execute(f"PRAGMA {option}")
        # Used by migrations that write a search index again.
        connection.create_function("simplify", 1, simplify, deterministic=True)
        self._connection = connection
        try:
            self._migrate(connection)
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    async def run[T](self, work: Callable[[Connection], T]) -> T:
        return await asyncio.to_thread(self.run_now, work)

    def run_now[T](self, work: Callable[[Connection], T]) -> T:
        with self._lock:
            if self._connection is None:
                raise RuntimeError("The database is closed.")
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                result = work(self._connection)
            except BaseException:
                self._connection.execute("ROLLBACK")
                raise
            self._connection.execute("COMMIT")
            return result

    async def scrub(self) -> None:
        """Empties the write-ahead log, which may still hold what was just deleted."""

        def work() -> None:
            with self._lock:
                if self._connection is not None:
                    self._connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")

        await asyncio.to_thread(work)

    def back_up(self, reason: Reason) -> Path:
        """Copies the database, and the files that belong to it, into a new folder. Blocks until it is done."""
        with self._lock:
            if self._connection is None:
                raise RuntimeError("The database is closed.")
            return self._back_up(self._connection, reason)

    def replace_with(self, copy: Path, carry: Callable[[Connection], Callable[[Connection], None]]) -> Path:
        """Puts a copy in place of everything that is stored now. Blocks until it is done.

        `carry` reads what has to survive this, and returns what writes it down again. The result is a new backup
        with everything as it was before.
        """
        source = _opened_copy(copy)
        try:
            with self._lock:
                connection = self._connection
                if connection is None:
                    raise RuntimeError("The database is closed.")
                before = self._back_up(connection, "restore")
                put_back = carry(connection)
                try:
                    source.backup(connection)
                    self._migrate(connection, copy_first=False)
                    connection.execute("BEGIN IMMEDIATE")
                    put_back(connection)
                    connection.execute("COMMIT")
                except BaseException:
                    if connection.in_transaction:
                        connection.execute("ROLLBACK")
                    former = _opened_copy(before / "zehn.db")
                    try:
                        former.backup(connection)
                    finally:
                        former.close()
                    raise
                return before
        finally:
            source.close()

    def _migrate(self, connection: Connection, *, copy_first: bool = True) -> None:
        version: int = connection.execute("PRAGMA user_version").fetchone()[0]
        scripts = migrations()
        latest = scripts[-1][0]
        if version > latest:
            raise DatabaseTooNew(f"{self.path} has version {version}, but this Argus only knows {latest}.")
        if copy_first and 0 < version < latest:
            folder = self._back_up(connection, "update")
            log.info("Database copied to %s before updating it", folder.name)
        for number, script in scripts:
            if number <= version:
                continue
            try:
                connection.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;")
            except sqlite3.Error:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise
            log.info("Database updated to version %d", number)

    def _back_up(self, connection: Connection, reason: Reason) -> Path:
        backups = self.path.parent / "backups"
        backups.mkdir(exist_ok=True, mode=0o700)
        name = f"{datetime.now():%Y-%m-%d-%H%M%S}-{reason}-{new_id()[:4]}"
        # Under another name until it is complete, so that half a backup is never taken for one.
        unfinished = backups / f".{name}"
        unfinished.mkdir(mode=0o700)
        try:
            target = unfinished / "zehn.db"
            target.touch(mode=0o600)
            copy = sqlite3.connect(target, autocommit=True)
            try:
                connection.backup(copy)
                # One file that needs no others beside it.
                copy.execute("PRAGMA journal_mode = DELETE")
            finally:
                copy.close()
            for folder in SHARED:
                link_files(self.path.parent / folder, unfinished / folder)
            finished = backups / name
            unfinished.rename(finished)
        except BaseException:
            shutil.rmtree(unfinished, ignore_errors=True)
            raise
        return finished


def _link(source: Path, target: Path) -> None:
    """These files never change, so a backup can share them with the original and takes no more room."""
    try:
        os.link(source, target)
    except FileNotFoundError:
        pass  # Deleted a moment ago.
    except OSError:
        shutil.copy2(source, target)


def link_files(source: Path, target: Path) -> None:
    """Brings the files of one folder into another, as far as they are missing there."""
    if not source.is_dir():
        return
    target.mkdir(exist_ok=True, mode=0o700)
    for entry in source.iterdir():
        if entry.name.startswith("."):
            continue  # Something that is not finished.
        if entry.is_dir():
            link_files(entry, target / entry.name)
        elif not (target / entry.name).exists():
            _link(entry, target / entry.name)


def open_copy(path: Path) -> Connection:
    """A backup, opened for reading."""
    return sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)


def _opened_copy(path: Path) -> Connection:
    """A backup, checked and opened for reading."""
    if not path.is_file():
        raise DamagedCopy(f"{path} is missing")
    try:
        copy = open_copy(path)
    except sqlite3.Error as error:
        raise DamagedCopy(str(error)) from None
    try:
        version: int = copy.execute("PRAGMA user_version").fetchone()[0]
        healthy = copy.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        if not healthy or version < 1:
            raise DamagedCopy(f"{path} is damaged")
        if version > migrations()[-1][0]:
            raise DatabaseTooNew(f"{path} has version {version}")
    except sqlite3.Error as error:
        copy.close()
        raise DamagedCopy(str(error)) from None
    except BaseException:
        copy.close()
        raise
    return copy
