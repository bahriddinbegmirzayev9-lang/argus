"""The record of every change to the assistant, and of who made it.

It can only grow: the database itself refuses to change or delete an entry. Of a memory it says only that
there was one, never what it said, because what the user deletes has to be gone.
"""

import json
import sqlite3
from collections.abc import Iterable, Sequence

from pydantic import BaseModel

from .common import Connection, new_id, now_ms
from .errors import AppError, ErrorCode
from .schemas import Action, Actor, FieldChange, JournalEntry, JournalPage

PAGE = 60
type Change = tuple[str, str | None, str | None]

#: What can be taken back. `creator.undo` knows how.
UNDOABLE = frozenset[Action](
    {
        "rule_added",
        "rule_changed",
        "rule_on",
        "rule_off",
        "rule_deleted",
        "character_changed",
        "memory_policy_changed",
    }
)

#: What entries from before the Learning Center are called now. The rows themselves cannot be changed.
_FORMER: dict[str, Action] = {
    "document_added": "source_added",
    "document_changed": "source_changed",
    "document_deleted": "source_deleted",
}

_ENTRY = """
SELECT j.*, EXISTS (SELECT 1 FROM journal later WHERE later.undoes = j.id) AS undone FROM journal j
"""


def write(
    db: Connection,
    actor: Actor,
    action: Action,
    subject: str | None = None,
    details: Iterable[Change] = (),
    *,
    command: str | None = None,
    undoes: str | None = None,
) -> str:
    entry_id = new_id()
    db.execute(
        "INSERT INTO journal (id, at, actor, action, subject, details, command, undoes) VALUES (?,?,?,?,?,?,?,?)",
        (
            entry_id,
            now_ms(),
            actor,
            action,
            subject,
            json.dumps([list(change) for change in details], ensure_ascii=False),
            command,
            undoes,
        ),
    )
    return entry_id


def differences(before: BaseModel, after: BaseModel) -> list[Change]:
    """The fields in which two settings of the same kind differ."""
    old, new = before.model_dump(), after.model_dump()
    return [(name, _text(old[name]), _text(new[name])) for name in new if old[name] != new[name]]


def _text(value: object) -> str | None:
    return value if value is None or isinstance(value, str) else json.dumps(value)


def _entry(row: sqlite3.Row) -> JournalEntry:
    undone = bool(row["undone"])
    return JournalEntry(
        id=row["id"],
        at=row["at"],
        actor=row["actor"],
        action=_FORMER.get(row["action"]) or row["action"],
        subject=row["subject"],
        details=[FieldChange(field=f, before=b, after=a) for f, b, a in json.loads(row["details"])],
        command=row["command"],
        undoable=row["action"] in UNDOABLE and not undone,
        undone=undone,
    )


def entry(db: Connection, entry_id: str) -> JournalEntry:
    row = db.execute(f"{_ENTRY} WHERE j.id = ?", (entry_id,)).fetchone()
    if row is None:
        raise AppError(404, ErrorCode.NOT_FOUND, "entry")
    return _entry(row)


def page(db: Connection, after: int | None, limit: int = PAGE) -> JournalPage:
    """The latest entries first."""
    rows = db.execute(
        f"{_ENTRY} WHERE ? IS NULL OR j.seq < ? ORDER BY j.seq DESC LIMIT ?", (after, after, limit + 1)
    ).fetchall()
    more = len(rows) > limit
    return JournalPage(
        entries=[_entry(row) for row in rows[:limit]], next=str(rows[limit - 1]["seq"]) if more else None
    )


def everything(db: Connection) -> list[tuple[object, ...]]:
    """All rows as they are, to carry them over when an older database takes this one's place."""
    return [tuple(row) for row in db.execute("SELECT * FROM journal ORDER BY seq")]


def carry_over(db: Connection, rows: Sequence[tuple[object, ...]]) -> None:
    """Adds the entries that are missing. Those that both have are the same."""
    marks = ",".join("?" * 9)
    db.executemany(f"INSERT OR IGNORE INTO journal VALUES ({marks})", rows)  # noqa: S608
