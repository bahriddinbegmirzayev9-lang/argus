"""The list of what there is to do for sources. It is kept in the database, so nothing is forgotten at a restart."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel

from ..common import Connection, new_id, now_ms
from ..errors import ErrorCode
from ..schemas import OwnLanguage, SourceKind, Stage, Task, Work, WorkState

_OPEN = ("waiting", "running")


@dataclass(frozen=True, slots=True)
class Job:
    """One piece of work that is due."""

    id: str
    source_id: str
    task: Task
    wishes: str
    kind: SourceKind


@dataclass(slots=True)
class Progress:
    """How far a piece of work is. Only in memory, because it changes all the time."""

    stage: Stage
    #: From 0 to 1, or None if nobody can know.
    share: float | None = None


#: By the id of the work. Filled by `service.Learning`.
running: dict[str, Progress] = {}


def _work(row: sqlite3.Row) -> Work:
    now = running.get(row["id"])
    state: WorkState = row["state"]
    since = {"waiting": row["created_at"], "running": row["started_at"]}.get(state, row["finished_at"])
    model = json.loads(row["wishes"]).get("model")
    return Work(
        task=row["task"],
        state=state,
        stage=now.stage if now and state == "running" else None,
        progress=now.share if now and state == "running" else None,
        error=ErrorCode(row["error"]) if row["error"] else None,
        detail=row["detail"],
        model=model,
        since=since or row["created_at"],
    )


def latest(db: Connection, source_ids: Sequence[str]) -> dict[str, dict[Task, Work]]:
    """The last piece of work of each kind for each source."""
    found: dict[str, dict[Task, Work]] = {source_id: {} for source_id in source_ids}
    if len(source_ids) == 1:
        rows = db.execute("SELECT * FROM work WHERE source_id = ? ORDER BY seq", source_ids)
    else:
        rows = db.execute("SELECT * FROM work ORDER BY seq")
    for row in rows:
        if row["source_id"] in found:
            found[row["source_id"]][row["task"]] = _work(row)
    return found


def active(db: Connection) -> list[tuple[str, Work]]:
    return [
        (row["source_id"], _work(row))
        for row in db.execute("SELECT * FROM work WHERE state IN ('waiting', 'running') ORDER BY state, seq")
    ]


def ask(db: Connection, source_id: str, task: Task, wishes: BaseModel) -> str:
    work_id = new_id()
    db.execute(
        "INSERT INTO work (id, source_id, task, state, wishes, created_at) VALUES (?, ?, ?, 'waiting', ?, ?)",
        (work_id, source_id, task, wishes.model_dump_json(), now_ms()),
    )
    return work_id


def wishes[T: BaseModel](db: Connection, source_id: str, task: Task, shape: type[T]) -> T:
    """What was wished for the last time."""
    row = db.execute(
        "SELECT wishes FROM work WHERE source_id = ? AND task = ? ORDER BY seq DESC LIMIT 1", (source_id, task)
    ).fetchone()
    return known_wishes(row["wishes"] if row else "{}", shape)


def known_wishes[T: BaseModel](saved: str, shape: type[T]) -> T:
    known = {name: value for name, value in json.loads(saved).items() if name in shape.model_fields}
    # Sources from before the Learning Center have no wishes. What they lack is the careful choice.
    return shape.model_validate({"local_only": True} | known if "local_only" in shape.model_fields else known)


def last_language(db: Connection) -> OwnLanguage:
    """The language in which something was studied the last time."""
    row = db.execute(
        "SELECT json_extract(wishes, '$.language') AS language FROM work WHERE task = 'study' "
        "ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    return row["language"] if row and row["language"] else "uz"


def next_one(db: Connection, task: Task, kinds: Sequence[SourceKind]) -> Job | None:
    """Takes the oldest piece of work that waits."""
    marks = ",".join("?" * len(kinds))
    row = db.execute(
        "SELECT w.*, s.kind FROM work w JOIN sources s ON s.id = w.source_id "  # noqa: S608
        f"WHERE w.state = 'waiting' AND w.task = ? AND s.kind IN ({marks}) ORDER BY w.seq LIMIT 1",
        (task, *kinds),
    ).fetchone()
    if row is None:
        return None
    db.execute("UPDATE work SET state = 'running', started_at = ? WHERE id = ?", (now_ms(), row["id"]))
    return Job(row["id"], row["source_id"], row["task"], row["wishes"], row["kind"])


def note_model(db: Connection, work_id: str, model: str) -> None:
    """Which model really does it, if the usual one was wished for."""
    db.execute("UPDATE work SET wishes = json_set(wishes, '$.model', ?) WHERE id = ?", (model, work_id))


def keep_outline(db: Connection, work_id: str, outline: object) -> None:
    """What was decided at the beginning, so that it is the same after an interruption."""
    db.execute(
        "UPDATE work SET wishes = json_set(wishes, '$.outline', json(?)) WHERE id = ?",
        (json.dumps(outline, ensure_ascii=False), work_id),
    )


def finish(db: Connection, work_id: str, state: WorkState, error: ErrorCode | None = None, detail: str = "") -> bool:
    """False if it was stopped in the meantime. Work that is done can still name what went wrong with a part of it."""
    changed = db.execute(
        "UPDATE work SET state = ?, error = ?, detail = ?, finished_at = ? WHERE id = ? AND state = 'running'",
        (state, error, detail[:500], now_ms(), work_id),
    )
    return changed.rowcount == 1


def put_back(db: Connection, source_id: str) -> None:
    """What goes on for a source begins again, because something about the source has changed."""
    db.execute(
        "UPDATE work SET state = 'waiting', started_at = NULL WHERE state = 'running' AND source_id = ?", (source_id,)
    )


def stop(db: Connection, source_id: str | None = None) -> None:
    """Ends what waits or goes on, for one source or for all of them."""
    db.execute(
        "UPDATE work SET state = 'stopped', finished_at = ? "
        "WHERE state IN ('waiting', 'running') AND (? IS NULL OR source_id = ?)",
        (now_ms(), source_id, source_id),
    )


def recover(db: Connection) -> None:
    """What was interrupted when the server ended is due again."""
    db.execute("UPDATE work SET state = 'waiting', started_at = NULL WHERE state = 'running'")
