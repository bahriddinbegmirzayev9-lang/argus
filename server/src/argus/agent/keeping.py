"""Changes files so that every change can be taken back.

Before a file is changed or deleted, what was in it is kept under its checksum. Files are written beside their place
and then moved there in one go, so that nobody ever finds half of one.
"""

import hashlib
import logging
import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..common import Connection, new_id, now_ms
from ..errors import AppError, ErrorCode
from ..schemas import FileChangeKind

log = logging.getLogger(__name__)

#: How long the former state of a file is kept.
KEPT_DAYS = 60
_LARGEST = 2 * 1024**3
_PIECE = 1 << 20


@dataclass(frozen=True, slots=True)
class FileChange:
    kind: FileChangeKind
    path: Path
    target: Path | None = None
    before: str | None = None
    after: str | None = None
    size: int = 0


def digest_of(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def current(path: Path) -> str | None:
    """The checksum of what is there now. None if there is no file."""
    try:
        return digest_of(path) if path.is_file() else None
    except OSError:
        return None


def _changed(path: Path) -> AppError:
    return AppError(409, ErrorCode.CHANGED, f"{path.name} has changed in the meantime")


class Keeper:
    def __init__(self, root: Path) -> None:
        self.root = root

    def open(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def _kept(self, digest: str) -> Path:
        return self.root / digest

    def has(self, digest: str | None) -> bool:
        return digest is None or self._kept(digest).is_file()

    def _keep(self, path: Path) -> str:
        """Keeps a copy of a file, and says under which name."""
        size = path.stat().st_size
        if size > _LARGEST:
            raise AppError(413, ErrorCode.FILE_TOO_LARGE, f"{path.name} is too large to keep a copy of it")
        if shutil.disk_usage(self.root).free < size + _LARGEST:
            raise AppError(507, ErrorCode.DISK_FULL)
        copy = self.root / f".{new_id()}"
        try:
            shutil.copy2(path, copy)
            digest = digest_of(copy)
            copy.replace(self._kept(digest))
        finally:
            copy.unlink(missing_ok=True)
        return digest

    @staticmethod
    def _put(path: Path, data: bytes, mode: int | None) -> None:
        beside = path.with_name(f".{new_id()}.part")
        try:
            with beside.open("xb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            if mode is not None:
                beside.chmod(mode)
            beside.replace(path)
        finally:
            beside.unlink(missing_ok=True)

    # What the assistant does. `expected` is the state that was shown to whoever allowed it.

    def write(self, path: Path, data: bytes, expected: str | None) -> FileChange:
        """Makes a file, or puts something else into it."""
        if current(path) != expected:
            raise _changed(path)
        after = hashlib.sha256(data).hexdigest()
        if expected is None:
            if path.exists():
                raise AppError(409, ErrorCode.ALREADY_THERE, path.name)
            path.parent.mkdir(parents=True, exist_ok=True)
            self._put(path, data, None)
            return FileChange("made", path, after=after, size=len(data))
        mode = path.stat().st_mode & 0o777
        before = self._keep(path)
        self._put(path, data, mode)
        return FileChange("changed", path, before=before, after=after, size=len(data))

    def move(self, path: Path, target: Path, expected: str | None) -> FileChange:
        if expected is None or current(path) != expected:
            raise _changed(path)
        if target.exists():
            raise AppError(409, ErrorCode.ALREADY_THERE, target.name)
        size = path.stat().st_size
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(path, target)
        return FileChange("moved", path, target, before=expected, after=expected, size=size)

    def delete(self, path: Path, expected: str | None) -> FileChange:
        if expected is None or current(path) != expected:
            raise _changed(path)
        size = path.stat().st_size
        before = self._keep(path)
        path.unlink()
        return FileChange("deleted", path, before=before, size=size)

    @staticmethod
    def is_done(change: FileChange) -> bool:
        """Whether the disk really looks as it should after a change."""
        match change.kind:
            case "made" | "changed":
                return current(change.path) == change.after
            case "moved":
                return (
                    not change.path.exists() and change.target is not None and current(change.target) == change.after
                )
            case "deleted":
                return not change.path.exists()

    # Taking it back

    def take_back(self, changes: Sequence[FileChange]) -> None:
        """All of them or none: first it is looked whether everything still is as it was left."""
        for change in changes:
            if problem := self._obstacle(change):
                raise AppError(409, problem, (change.target or change.path).name)
        for change in reversed(changes):
            match change.kind:
                case "made":
                    self._keep(change.path)  # Somebody may want it after all.
                    change.path.unlink()
                case "changed" | "deleted":
                    kept = self._kept(change.before or "")
                    change.path.parent.mkdir(parents=True, exist_ok=True)
                    self._put(change.path, kept.read_bytes(), kept.stat().st_mode & 0o777)
                case "moved":
                    if change.target is not None:
                        change.path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(change.target, change.path)

    def _obstacle(self, change: FileChange) -> ErrorCode | None:
        match change.kind:
            case "made" | "changed":
                if current(change.path) != change.after:
                    return ErrorCode.CHANGED
            case "moved":
                if change.target is None or current(change.target) != change.after:
                    return ErrorCode.CHANGED
                if change.path.exists():
                    return ErrorCode.ALREADY_THERE
            case "deleted":
                if change.path.exists():
                    return ErrorCode.ALREADY_THERE
        if change.kind in ("changed", "deleted") and not self.has(change.before):
            return ErrorCode.NOT_FOUND
        return None

    def tidy(self, wanted: set[str]) -> None:
        """Deletes former states that nothing refers to any more."""
        for path in self.root.iterdir():
            if path.name not in wanted:
                path.unlink(missing_ok=True)


# In the database


def note(db: Connection, step_id: str, changes: Sequence[FileChange]) -> None:
    now = now_ms()
    db.executemany(
        "INSERT INTO file_changes (id, step_id, at, kind, path, target, before, after, size) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                new_id(),
                step_id,
                now,
                change.kind,
                str(change.path),
                str(change.target) if change.target else None,
                change.before,
                change.after,
                change.size,
            )
            for change in changes
        ],
    )


def changes_of(db: Connection, step_id: str) -> list[FileChange]:
    """What a step did to files, unless it was taken back already."""
    return [
        FileChange(
            row["kind"],
            Path(row["path"]),
            Path(row["target"]) if row["target"] else None,
            row["before"],
            row["after"],
            row["size"],
        )
        for row in db.execute(
            "SELECT * FROM file_changes WHERE step_id = ? AND undone_at IS NULL ORDER BY seq", (step_id,)
        )
    ]


def note_taken_back(db: Connection, step_id: str) -> None:
    db.execute("UPDATE file_changes SET undone_at = ? WHERE step_id = ? AND undone_at IS NULL", (now_ms(), step_id))


type Undo = Literal["possible", "done"]


def can_be_undone(db: Connection, step_ids: Sequence[str]) -> dict[str, Undo]:
    """Which steps can be taken back, or were. After a while the former files are gone."""
    found: dict[str, Undo] = {}
    oldest = now_ms() - KEPT_DAYS * 86_400_000
    for start in range(0, len(step_ids), 500):
        part = step_ids[start : start + 500]
        for row in db.execute(
            "SELECT step_id, min(at) AS at, max(undone_at) AS undone FROM file_changes "  # noqa: S608
            f"WHERE step_id IN ({','.join('?' * len(part))}) GROUP BY step_id",
            part,
        ):
            if row["undone"] is not None:
                found[row["step_id"]] = "done"
            elif row["at"] >= oldest:
                found[row["step_id"]] = "possible"
    return found


def is_own(db: Connection, path: Path, digest: str | None) -> bool:
    """Whether the assistant made this file, and nobody else has changed it since."""
    rows = db.execute(
        "SELECT kind, after FROM file_changes WHERE (path = ? AND kind != 'moved' OR target = ?) "
        "AND undone_at IS NULL ORDER BY seq",
        (str(path), str(path)),
    ).fetchall()
    return bool(rows) and digest is not None and rows[-1]["after"] == digest and rows[0]["kind"] == "made"


def still_wanted(db: Connection) -> set[str]:
    """Former states of files, and new files that were taken back."""
    rows = db.execute(
        "SELECT kind, before, after FROM file_changes WHERE at >= ?", (now_ms() - KEPT_DAYS * 86_400_000,)
    )
    return {kept for row in rows if (kept := row["after"] if row["kind"] == "made" else row["before"]) is not None}
