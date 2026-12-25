"""The way of a change to the program: a copy, work on it, checks, the creator's yes, and a trial.

The program in use is never touched before that yes. Then the database is backed up, the present version is kept, and
the supervisor puts the new one in its place. It stays only if somebody says afterwards that it works.
"""

import asyncio
import logging
import shutil
import sqlite3
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from .. import journal
from ..agent.places import Folder
from ..chat import store
from ..common import Connection, new_id, now_ms, shorten
from ..config import Settings
from ..credentials import holds_secret
from ..db import Database
from ..difference import difference, merged
from ..errors import AppError, ErrorCode
from ..providers.base import Model
from ..schemas import (
    Action,
    Actor,
    ChangedFile,
    CodeChange,
    CodeCheck,
    CodeOverview,
    CodeTrialOverview,
    CodeVersion,
    FileDifference,
)
from ..supervisor import Files
from . import tree
from .bench import WRITTEN, Bench
from .rights import is_close, is_fixed, part_of, signs_in
from .tree import BUILT, Shelf, State, Version

log = logging.getLogger(__name__)

#: What models call the copy that they work on.
LABEL = "argus"
_MOST_OPEN = 5
_MOST_LISTED = 20
#: Whoever changes a program has to read much of it.
_LEAST_CONTEXT = 60_000
_TRIAL_MS = 180_000
_RESULTS = TypeAdapter(list[CodeCheck])


class Workshop:
    def __init__(
        self,
        database: Database,
        settings: Settings,
        back_up: Callable[[], Awaitable[object]],
        restart: Callable[[], None] | None,
    ) -> None:
        self._database = database
        self._project = settings.program
        self._back_up = back_up
        self._restart = restart
        self._files = Files(settings.data_dir)
        self._copies = self._files.folder / "copies"
        self._built = self._files.folder / "built"
        self.shelf = Shelf(self._files.folder)
        self.bench = Bench(settings.program)
        #: Whether an answer is being written in a conversation.
        self.is_working: Callable[[str], bool] = lambda conversation_id: False
        self._checking: dict[str, list[CodeCheck]] = {}
        #: Checks use the whole computer for a minute, so there is only one at a time.
        self._turn = asyncio.Lock()

    async def open(self) -> None:
        """Notes what has come of another version since the server ran the last time, and cleans up."""
        self._files.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        outcome = tree.read(self._files.outcome)
        if outcome is not None:
            await self._database.run(lambda db: self._note_trouble(db, outcome))
            self._files.outcome.unlink(missing_ok=True)

        def look(db: Connection) -> tuple[set[str], set[int]]:
            rows = db.execute("SELECT id, base FROM code_changes WHERE status = 'open'").fetchall()
            return {row["id"] for row in rows}, {row["base"] for row in rows}

        open_ones, bases = await self._database.run(look)
        await asyncio.to_thread(self._tidy, open_ones, bases)

    def _tidy(self, open_ones: set[str], bases: set[int]) -> None:
        shutil.rmtree(self._files.folder / "room", ignore_errors=True)
        for folder in (self._copies, self._built):
            for path in folder.iterdir() if folder.is_dir() else ():
                if path.name not in open_ones:
                    shutil.rmtree(path, ignore_errors=True)
        if tree.read(self._files.switch) is None:
            self.shelf.tidy(bases)

    def _note_trouble(self, db: Connection, outcome: dict[str, Any]) -> None:
        """A version that was wanted is not in use."""
        trouble, now = str(outcome.get("trouble")), now_ms()
        change_id = outcome.get("change")
        if change_id is None and trouble == "by_hand":
            row = db.execute("SELECT id FROM code_changes WHERE version = ?", (outcome.get("to"),)).fetchone()
            change_id = row and row["id"]
        if change_id is not None:
            db.execute(
                "UPDATE code_changes SET trouble = ?, said = ?, updated_at = ? WHERE id = ?",
                (trouble, str(outcome.get("said", "")), now, change_id),
            )
        actor: Actor = "user" if trouble in ("not_wanted", "by_hand") else "zehn"
        details = [("version", str(outcome.get("to")), str(outcome.get("from"))), ("trouble", None, trouble)]
        journal.write(db, actor, "code_undone", str(outcome.get("title") or "") or None, details)

    # Working on it

    def folder(self, change_id: str) -> Folder:
        return Folder(self._copies / change_id, LABEL, "change", local_only=False, own=True, fixed=is_fixed)

    def of_conversation(self, db: Connection, conversation_id: str) -> tuple[str, bool] | None:
        """The change that a conversation is about, and whether it is still worked on."""
        row = db.execute(
            "SELECT id, status FROM code_changes WHERE conversation_id = ?", (conversation_id,)
        ).fetchone()
        return (row["id"], row["status"] == "open") if row else None

    async def begin(self, wish: str, model: Model, by: store.AnswerBy) -> store.Begun:
        """Makes a copy for a change, and a conversation in which the assistant works on it."""
        if holds_secret(wish):
            raise AppError(422, ErrorCode.SECRET, "a wish must not hold a password or key")
        if self.bench.missing():
            raise AppError(409, ErrorCode.TOOLS_MISSING, ", ".join(self.bench.missing()))
        if not model.tools or model.context < _LEAST_CONTEXT:
            raise AppError(409, ErrorCode.MODEL_TOO_SMALL, model.id)
        change_id, now = new_id(), now_ms()

        def refuse_if_many(db: Connection) -> None:
            (count,) = db.execute("SELECT count(*) FROM code_changes WHERE status = 'open'").fetchone()
            if count >= _MOST_OPEN:
                raise AppError(409, ErrorCode.TOO_MANY, f"{_MOST_OPEN} changes")

        await self._database.run(refuse_if_many)
        base = await asyncio.to_thread(self._copy, change_id)

        def work(db: Connection) -> store.Begun:
            begun = store.ask(
                db,
                conversation_id=None,
                parent_id=None,
                text=wish,
                attachment_ids=[],
                by=by,
                # What the program should be like has nothing to do with what is known about the user.
                uses_memory=False,
            )
            db.execute(
                "INSERT INTO code_changes (id, wish, status, conversation_id, base, created_at, updated_at) "
                "VALUES (?, ?, 'open', ?, ?, ?, ?)",
                (change_id, wish, begun.conversation_id, base, now, now),
            )
            journal.write(db, "creator", "code_begun", shorten(wish, 200))
            return begun

        return await self._database.run(work)

    def _copy(self, change_id: str) -> int:
        base = self.shelf.now(self._project)
        tree.copy(self._project, self._copies / change_id, tree.sources(base.files))
        return base.number

    # Looking at it

    async def overview(self) -> CodeOverview:
        def read(db: Connection) -> tuple[list[sqlite3.Row], set[int]]:
            rows = db.execute(
                "SELECT * FROM code_changes WHERE status != 'dropped' ORDER BY status = 'open' DESC, "
                "updated_at DESC LIMIT ?",
                (_MOST_LISTED,),
            ).fetchall()
            confirmed = db.execute("SELECT version FROM code_changes WHERE version IS NOT NULL")
            return rows, {row["version"] for row in confirmed}

        rows, confirmed = await self._database.run(read)

        def look() -> CodeOverview:
            versions = self.shelf.versions()
            files = tree.state(self._project)
            return CodeOverview(
                missing=self.bench.missing(),
                can_restart=self._restart is not None,
                trial=self.trial(),
                changes=[self._shown(row) for row in rows],
                versions=[
                    CodeVersion(
                        number=one.number,
                        title=one.title,
                        at=one.at,
                        change_id=one.change_id,
                        stayed=one.change_id is None or one.number in confirmed,
                    )
                    for one in versions
                ],
                current=next((one.number for one in versions if one.files == files), None),
            )

        return await asyncio.to_thread(look)

    def trial(self) -> CodeTrialOverview | None:
        """The version that nobody has confirmed yet."""
        switch = tree.read(self._files.switch)
        if switch is None or switch.get("stage") not in ("changing", "trying") or self._files.keep.exists():
            return None
        until = switch.get("until")
        return CodeTrialOverview(
            number=int(str(switch["to"])),
            title=str(switch.get("title") or ""),
            until=until if isinstance(until, int) else now_ms() + _TRIAL_MS,
        )

    def _is_on_trial(self, change_id: str) -> bool:
        return self.trial() is not None and (tree.read(self._files.switch) or {}).get("change") == change_id

    async def change(self, change_id: str) -> CodeChange:
        row = await self._database.run(lambda db: _row(db, change_id))
        return await asyncio.to_thread(self._shown, row)

    def _shown(self, row: sqlite3.Row) -> CodeChange:
        is_open = row["status"] == "open"
        base = self._base(row) if is_open else {}
        now = tree.state(self._copies / row["id"], built=False) if is_open else {}
        mark = tree.mark_of(now) if is_open else ""
        on_trial = self._is_on_trial(row["id"])
        return CodeChange(
            id=row["id"],
            wish=row["wish"],
            status=row["status"],
            conversation_id=row["conversation_id"],
            working=row["conversation_id"] is not None and self.is_working(row["conversation_id"]),
            files=[self._file(row["id"], name, base, now) for name in _changed(base, now)],
            mark=mark,
            checks=_results(row) if is_open and row["checked"] == mark else None,
            checking=self._checking.get(row["id"]),
            on_trial=on_trial,
            outdated=is_open and not on_trial and base != tree.state(self._project, built=False),
            trouble=row["trouble"],
            said=row["said"],
            version=row["version"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _base(self, row: sqlite3.Row) -> State:
        return tree.sources(self.shelf.version(row["base"]).files)

    def _texts(self, change_id: str, name: str, base: State) -> tuple[str, str]:
        path = self._copies / change_id / name
        return self.shelf.text_of(base.get(name)), path.read_text("utf-8", "replace") if path.is_file() else ""

    def _file(self, change_id: str, name: str, base: State, now: State) -> ChangedFile:
        lines, _ = difference(*self._texts(change_id, name, base), most=1_000_000)
        new = [line.text for line in lines if line.kind == "new"]
        return ChangedFile(
            path=name,
            mark=now.get(name, "")[:16],
            change="made" if name not in base else "changed" if name in now else "deleted",
            part=part_of(name),
            close=is_close(name),
            signs=signs_in(name, new),
            added=len(new),
            removed=sum(line.kind == "gone" for line in lines),
        )

    async def file(self, change_id: str, name: str) -> FileDifference:
        """What is different in one file."""
        row = await self._database.run(lambda db: _open(db, change_id))

        def look() -> FileDifference:
            base = self._base(row)
            if not tree.belongs(name) or (name not in base and not (self._copies / change_id / name).is_file()):
                raise AppError(404, ErrorCode.NOT_FOUND, "file")
            lines, hidden = difference(*self._texts(change_id, name, base), most=3000)
            return FileDifference(lines=lines, hidden=hidden)

        return await asyncio.to_thread(look)

    # Checking it

    async def check(self, change_id: str) -> CodeChange:
        """Runs all checks that the change could fail, and keeps what came of them."""
        row = await self._database.run(lambda db: _open(db, change_id))
        if change_id in self._checking or self._is_on_trial(change_id):
            raise AppError(409, ErrorCode.BUSY, "it is being checked already, or on trial")
        results = self._checking[change_id] = []
        room = self._files.folder / "room"
        try:
            async with self._turn:
                mark, found = await self._check(row, room, results.append)
        finally:
            del self._checking[change_id]
            await asyncio.to_thread(shutil.rmtree, room, ignore_errors=True)

        def save(db: Connection) -> sqlite3.Row:
            # Other files than those that did not stay in use: what was wrong with them no longer counts.
            db.execute(
                "UPDATE code_changes SET trouble = CASE WHEN checked = ?1 THEN trouble END, "
                "said = CASE WHEN checked = ?1 THEN said ELSE '' END, checked = ?1, results = ?2, updated_at = ?3 "
                "WHERE id = ?4",
                (mark, _RESULTS.dump_json(found).decode(), now_ms(), change_id),
            )
            return _row(db, change_id)

        return await asyncio.to_thread(self._shown, await self._database.run(save))

    async def _check(
        self, row: sqlite3.Row, room: Path, told: Callable[[CodeCheck], None]
    ) -> tuple[str, list[CodeCheck]]:
        copy, base = self._copies / row["id"], self._base(row)

        def prepare() -> State:
            shutil.rmtree(room, ignore_errors=True)
            now = tree.state(copy, built=False)
            tree.copy(copy, room, now)
            return now

        before = await asyncio.to_thread(prepare)
        tidied = await self.bench.tidy(room, _changed(base, before))

        def take_over() -> State:
            """What programs have put right goes into the copy, unless somebody has changed that file since."""
            for name in tidied:
                same = (copy / name).is_file() and tree.digest_of(copy / name) == before.get(name)
                if same and not is_fixed(name):
                    shutil.copyfile(room / name, copy / name)
            return tree.state(room, built=False)

        checked = await asyncio.to_thread(take_over)
        found = await self.bench.check(room, _changed(base, checked), told)

        def keep_built() -> None:
            target = self._built / row["id"]
            shutil.rmtree(target, ignore_errors=True)
            if (room / BUILT).is_dir():
                shutil.copytree(room / BUILT, target / BUILT)

        await asyncio.to_thread(keep_built)
        return tree.mark_of(checked), found

    async def refresh(self, change_id: str) -> CodeChange:
        """Brings what has changed in the program since into the copy."""
        row = await self._database.run(lambda db: _open(db, change_id))
        self._refuse_if_busy(row)

        def work() -> int:
            copy, base = self._copies / change_id, self._base(row)
            fresh = self.shelf.now(self._project)
            wanted = tree.sources(fresh.files)
            moved, mine = _changed(base, wanted), _changed(base, tree.state(copy, built=False))
            both = [
                name
                for name in moved
                if name in mine and name not in WRITTEN and wanted.get(name) != _digest(copy / name)
            ]
            texts = {name: self._merged(copy / name, base.get(name), wanted.get(name)) for name in both}
            if clash := [name for name, text in texts.items() if text is None]:
                raise AppError(409, ErrorCode.OVERLAPPING, ", ".join(clash))
            tree.copy(
                self._project, copy, {name: wanted[name] for name in moved if name in wanted and name not in texts}
            )
            for name, text in texts.items():
                (copy / name).write_text(text or "", "utf-8", newline="")
            for name in moved:
                if name not in wanted:
                    (copy / name).unlink(missing_ok=True)
            return fresh.number

        number = await asyncio.to_thread(work)

        def save(db: Connection) -> sqlite3.Row:
            db.execute(
                "UPDATE code_changes SET base = ?, checked = NULL, results = '[]', updated_at = ? WHERE id = ?",
                (number, now_ms(), change_id),
            )
            return _row(db, change_id)

        return await asyncio.to_thread(self._shown, await self._database.run(save))

    def _merged(self, mine: Path, base: str | None, fresh: str | None) -> str | None:
        """One file with what has changed on both sides. None if a person or a model has to decide."""
        if base is None or fresh is None or not mine.is_file():
            return None
        try:
            texts = [self.shelf.bytes_of(base), mine.read_bytes(), self.shelf.bytes_of(fresh)]
            return merged(*(text.decode() for text in texts))
        except UnicodeDecodeError:
            return None

    # Putting it in use, and going back

    def _refuse_if_busy(self, row: sqlite3.Row) -> None:
        if row["id"] in self._checking or (row["conversation_id"] and self.is_working(row["conversation_id"])):
            raise AppError(409, ErrorCode.BUSY, "it is still worked on")
        if self._is_on_trial(row["id"]):
            raise AppError(409, ErrorCode.BUSY, "it is on trial")

    def _refuse_if_changing(self) -> None:
        if self._restart is None:
            raise AppError(409, ErrorCode.NO_RESTART)
        if tree.read(self._files.switch) is not None:
            raise AppError(409, ErrorCode.BUSY, "another version is being put in place")

    async def install(self, change_id: str, mark: str) -> None:
        """Puts a change in use, on trial at first. The server ends with this, and starts again."""
        self._refuse_if_changing()
        row = await self._database.run(lambda db: _open(db, change_id))
        self._refuse_if_busy(row)
        change = await asyncio.to_thread(self._shown, row)
        if change.mark != mark:
            raise AppError(409, ErrorCode.CHANGED)
        if change.outdated:
            raise AppError(409, ErrorCode.OUTDATED)
        if not change.files or change.checks is None:
            raise AppError(409, ErrorCode.UNTESTED)
        if not all(result.passed for result in change.checks):
            raise AppError(409, ErrorCode.TEST_FAILED)
        if any(is_fixed(file.path) for file in change.files):
            raise AppError(403, ErrorCode.READ_ONLY, "a file that holds a protection has changed")
        await self._back_up()

        def prepare() -> tuple[Version, Version]:
            before = self.shelf.now(self._project)
            copy = self._copies / change_id
            places = {name: copy / name for name in tree.state(copy, built=False)}
            if any(file.path.startswith("web/") for file in change.files):
                built = Bench.built(self._built / change_id)
                if not built:
                    raise AppError(409, ErrorCode.UNTESTED)
            else:
                built = {name: self._project / name for name in before.files if name.startswith(f"{BUILT}/")}
            return before, self.shelf.add({**places, **built}, shorten(change.wish, 200), change_id)

        before, after = await asyncio.to_thread(prepare)
        self._switch(before, after, change_id)

    async def go_back(self, number: int) -> None:
        """Puts a former version in use. The present one is kept, so this can be taken back too."""
        self._refuse_if_changing()

        def prepare() -> tuple[Version, Version]:
            if number not in self.shelf.numbers():
                raise AppError(404, ErrorCode.NOT_FOUND, "version")
            return self.shelf.now(self._project), self.shelf.version(number)

        before, after = await asyncio.to_thread(prepare)
        if before.number == number:
            raise AppError(409, ErrorCode.CHANGED, "this version is in use")
        await self._back_up()
        self._switch(before, after, None)

    def _switch(self, before: Version, after: Version, change_id: str | None) -> None:
        wanted = {
            "from": before.number,
            "to": after.number,
            "title": after.title,
            "change": change_id,
            "stage": "wanted",
        }
        tree.write(self._files.switch, wanted)
        if self._restart is not None:
            self._restart()

    async def keep(self) -> None:
        """The version on trial works, so it stays."""
        switch = tree.read(self._files.switch)
        if switch is None or self.trial() is None:
            raise AppError(404, ErrorCode.NOT_FOUND, "trial")
        change_id, now = switch.get("change"), now_ms()

        def work(db: Connection) -> None:
            if change_id is not None:
                db.execute(
                    "UPDATE code_changes SET status = 'installed', version = ?, trouble = NULL, said = '', "
                    "updated_at = ? WHERE id = ?",
                    (switch["to"], now, change_id),
                )
            details = [("version", str(switch["from"]), str(switch["to"]))]
            action: Action = "code_installed" if change_id is not None else "code_undone"
            journal.write(db, "creator", action, str(switch.get("title") or "") or None, details)

        await self._database.run(work)
        self._files.keep.touch()
        if change_id is not None:
            await asyncio.to_thread(shutil.rmtree, self._copies / str(change_id), ignore_errors=True)

    def reject(self) -> None:
        """The version on trial does not work, so the one before comes back at once."""
        if self.trial() is None:
            raise AppError(404, ErrorCode.NOT_FOUND, "trial")
        self._files.back.touch()

    async def drop(self, change_id: str) -> None:
        """Throws the copy away."""

        def work(db: Connection) -> None:
            row = _open(db, change_id)
            if change_id in self._checking or self._is_on_trial(change_id):
                raise AppError(409, ErrorCode.BUSY, "it is being checked, or on trial")
            now = now_ms()
            db.execute("UPDATE code_changes SET status = 'dropped', updated_at = ? WHERE id = ?", (now, change_id))
            journal.write(db, "creator", "code_dropped", shorten(row["wish"], 200))

        await self._database.run(work)
        for folder in (self._copies, self._built):
            await asyncio.to_thread(shutil.rmtree, folder / change_id, ignore_errors=True)


def _results(row: sqlite3.Row) -> list[CodeCheck]:
    return _RESULTS.validate_json(row["results"])


def _changed(before: State, after: State) -> list[str]:
    return sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))


def _digest(path: Path) -> str | None:
    return tree.digest_of(path) if path.is_file() else None


def _row(db: Connection, change_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = db.execute("SELECT * FROM code_changes WHERE id = ?", (change_id,)).fetchone()
    if row is None:
        raise AppError(404, ErrorCode.NOT_FOUND, "change")
    return row


def _open(db: Connection, change_id: str) -> sqlite3.Row:
    row = _row(db, change_id)
    if row["status"] != "open":
        raise AppError(409, ErrorCode.CHANGED, "this change is finished")
    return row
