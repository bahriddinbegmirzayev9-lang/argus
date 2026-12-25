"""Reading and writing memories. Every function runs inside one transaction of `Database.run`."""

import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from ..common import Connection, new_id, now_ms
from ..credentials import holds_secret
from ..errors import AppError, ErrorCode
from ..journal import Change
from ..journal import write as note_down
from ..schemas import (
    Actor,
    Category,
    ConversationLink,
    FormerMemory,
    Importance,
    Memory,
    MemoryChange,
    MemoryConflict,
    MemoryNote,
    MemoryPolicy,
    NewMemory,
)
from ..search import simplify

USUAL_POLICY = MemoryPolicy(learn="ask", use=True, lifetime_days=None)
#: Far more than one person needs. It keeps every question fast.
MOST = 5000
DAY = 24 * 3600 * 1000

_MEMORY = """
SELECT m.*, c.title AS conversation_title, r.text AS replaces_text,
       (SELECT count(*) FROM memory_history h WHERE h.memory_id = m.id) AS former,
       (SELECT CASE h.changed_by WHEN 'conversation' THEN h.text END
        FROM memory_history h WHERE h.memory_id = m.id ORDER BY h.seq DESC LIMIT 1) AS corrected
FROM memories m
LEFT JOIN conversations c ON c.id = m.conversation_id
LEFT JOIN memories r ON r.id = m.replaces
"""


def missing() -> AppError:
    return AppError(404, ErrorCode.NOT_FOUND, "memory")


def _memory(row: sqlite3.Row) -> Memory:
    return Memory(
        id=row["id"],
        text=row["text"],
        category=row["category"],
        importance=row["importance"],
        status=row["status"],
        local_only=bool(row["local_only"]),
        cues=None if row["cues"] is None else row["cues"].split(),
        source=row["source"],
        conversation=ConversationLink(id=row["conversation_id"], title=row["conversation_title"])
        if row["conversation_id"]
        else None,
        quote=row["quote"],
        replaces=MemoryNote(id=row["replaces"], text=row["replaces_text"]) if row["replaces"] else None,
        corrected=row["corrected"],
        former=row["former"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        expires_at=row["expires_at"],
        used_at=row["used_at"],
        used_count=row["used_count"],
    )


# Reading


def memories(db: Connection) -> list[Memory]:
    """All of them, newest first, with suggestions before everything else."""
    return [
        _memory(row)
        for row in db.execute(
            f"{_MEMORY} WHERE m.expires_at IS NULL OR m.expires_at > ? "
            "ORDER BY m.status = 'suggested' DESC, m.updated_at DESC, m.seq DESC",
            (now_ms(),),
        )
    ]


def memory(db: Connection, memory_id: str) -> Memory:
    row = db.execute(f"{_MEMORY} WHERE m.id = ?", (memory_id,)).fetchone()
    if row is None:
        raise missing()
    return _memory(row)


def learned_from(db: Connection, question_ids: Sequence[str]) -> dict[str, list[Memory]]:
    """What came from these questions, by question."""
    found: dict[str, list[Memory]] = {}
    for start in range(0, len(question_ids), 500):
        part = question_ids[start : start + 500]
        marks = ",".join("?" * len(part))
        for row in db.execute(
            f"{_MEMORY} WHERE m.message_id IN ({marks}) "
            "AND (m.expires_at IS NULL OR m.expires_at > ?) ORDER BY m.seq",
            (*part, now_ms()),
        ):
            found.setdefault(row["message_id"], []).append(_memory(row))
    return found


def history(db: Connection, memory_id: str) -> list[FormerMemory]:
    memory(db, memory_id)
    return [
        FormerMemory(
            id=row["seq"],
            text=row["text"],
            since=row["since"],
            until=row["until"],
            changed_by=row["changed_by"],
        )
        for row in db.execute("SELECT * FROM memory_history WHERE memory_id = ? ORDER BY seq DESC", (memory_id,))
    ]


def conflicts(db: Connection) -> list[MemoryConflict]:
    """Contradictions between memories that are in use, and that the user has not settled."""
    return [
        MemoryConflict(a=row["a"], b=row["b"], reason=row["reason"], found_at=row["found_at"])
        for row in db.execute(
            "SELECT k.* FROM memory_conflicts k JOIN memories a ON a.id = k.a JOIN memories b ON b.id = k.b "
            "WHERE NOT k.settled AND a.status = 'active' AND b.status = 'active' ORDER BY k.found_at DESC, k.a"
        )
    ]


@dataclass(frozen=True, slots=True)
class Kept:
    """What matters for finding a memory again."""

    id: str
    text: str
    cues: tuple[str, ...]
    category: Category
    importance: Importance
    local_only: bool
    compared: bool
    updated_at: int


def active(db: Connection) -> list[Kept]:
    return [
        Kept(
            id=row["id"],
            text=row["text"],
            cues=tuple((row["cues"] or "").split()),
            category=row["category"],
            importance=row["importance"],
            local_only=bool(row["local_only"]),
            compared=bool(row["compared"]),
            updated_at=row["updated_at"],
        )
        for row in db.execute(
            "SELECT id, text, cues, category, importance, local_only, compared, updated_at FROM memories "
            "WHERE status = 'active' AND (expires_at IS NULL OR expires_at > ?) ORDER BY updated_at DESC, seq DESC",
            (now_ms(),),
        )
    ]


def count(db: Connection) -> int:
    return int(db.execute("SELECT count(*) FROM memories").fetchone()[0])


# Writing


def _check(db: Connection, text: str) -> None:
    if holds_secret(text):
        raise AppError(422, ErrorCode.SECRET, "a memory must not hold a password or key")
    if count(db) >= MOST:
        raise AppError(409, ErrorCode.TOO_MANY, f"{MOST} memories")


def _expired(moment: int | None) -> bool:
    return moment is not None and moment <= now_ms()


def add(
    db: Connection,
    new: NewMemory,
    *,
    source: str = "user",
    actor: Actor = "user",
    status: str = "active",
    cues: Iterable[str] | None = None,
    conversation_id: str | None = None,
    message_id: str | None = None,
    quote: str | None = None,
    replaces: str | None = None,
    write_down: bool = True,
) -> Memory:
    _check(db, new.text)
    if _expired(new.expires_at):
        raise AppError(400, ErrorCode.INVALID, "expires_at")
    memory_id, now = new_id(), now_ms()
    db.execute(
        "INSERT INTO memories (id, text, category, importance, status, local_only, cues, source, conversation_id, "
        "message_id, quote, replaces, created_at, updated_at, expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            memory_id,
            new.text,
            new.category,
            new.importance,
            status,
            int(new.local_only),
            None if cues is None else tidy_cues(cues),
            source,
            conversation_id,
            message_id,
            quote,
            replaces,
            now,
            now,
            new.expires_at,
        ),
    )
    if write_down:
        note_down(db, actor, "memory_learned" if source == "conversation" else "memory_added", memory_id)
    return memory(db, memory_id)


def tidy_cues(cues: Iterable[str]) -> str:
    """Single words, each only once, however they were written."""
    found: dict[str, str] = {}
    for cue in cues:
        for word in cue.replace(",", " ").split():
            if key := simplify(word).strip():
                found.setdefault(key, word)
    return " ".join(list(found.values())[:30])


def set_text(db: Connection, memory_id: str, text: str, by: str) -> bool:
    """Replaces the text and keeps the former one. What was found out about the old text no longer counts."""
    row = db.execute("SELECT text FROM memories WHERE id = ?", (memory_id,)).fetchone()
    if row is None:
        raise missing()
    if row["text"] == text:
        return False
    _check(db, text)
    now = now_ms()
    db.execute(
        "INSERT INTO memory_history "
        "(memory_id, text, since, until, changed_by, conversation_id, message_id, quote) "
        "SELECT id, text, updated_at, ?, ?, conversation_id, message_id, quote FROM memories WHERE id = ?",
        (now, by, memory_id),
    )
    db.execute(
        "UPDATE memories SET text = ?, updated_at = ?, cues = NULL, compared = 0 WHERE id = ?", (text, now, memory_id)
    )
    db.execute("DELETE FROM memory_conflicts WHERE ? IN (a, b)", (memory_id,))
    return True


def change(db: Connection, memory_id: str, wanted: MemoryChange, actor: Actor = "user") -> Memory:
    before = memory(db, memory_id)
    if before.status == "suggested":
        raise AppError(409, ErrorCode.INVALID, "a suggestion has to be accepted first")
    changed: list[Change] = []
    if wanted.text is not None and set_text(db, memory_id, wanted.text, "user"):
        changed.append(("text", None, None))
    columns: dict[str, Any] = {}
    for name in ("category", "importance", "status", "local_only"):
        value = getattr(wanted, name)
        if value is not None and value != getattr(before, name):
            columns[name] = int(value) if isinstance(value, bool) else value
            changed.append((name, str(getattr(before, name)).lower(), str(value).lower()))
    if "expires_at" in wanted.model_fields_set and wanted.expires_at != before.expires_at:
        if _expired(wanted.expires_at):
            raise AppError(400, ErrorCode.INVALID, "expires_at")
        columns["expires_at"] = wanted.expires_at
        old, new = before.expires_at, wanted.expires_at
        changed.append(("expires_at", None if old is None else str(old), None if new is None else str(new)))
    if wanted.cues is not None and wanted.cues != before.cues:
        columns["cues"] = tidy_cues(wanted.cues)
        changed.append(("cues", None, None))
    if columns:
        sets = ", ".join(f"{name} = ?" for name in columns)
        db.execute(f"UPDATE memories SET {sets} WHERE id = ?", (*columns.values(), memory_id))  # noqa: S608
    if changed:
        note_down(db, actor, "memory_changed", memory_id, changed)
    return memory(db, memory_id)


def bring_back(db: Connection, memory_id: str, former_id: int) -> Memory:
    row = db.execute(
        "SELECT text FROM memory_history WHERE seq = ? AND memory_id = ?", (former_id, memory_id)
    ).fetchone()
    if row is None:
        raise missing()
    if set_text(db, memory_id, row["text"], "user"):
        note_down(db, "user", "memory_changed", memory_id, [("text", None, None)])
    return memory(db, memory_id)


def accept(db: Connection, memory_id: str, text: str | None) -> Memory:
    """Puts a suggestion to use. One that corrects a memory takes that one's place."""
    row = db.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
    if row is None or row["status"] != "suggested":
        raise missing()
    text = text or row["text"]
    if row["replaces"] is None:
        if text != row["text"]:
            _check(db, text)
            # Words that were found for another text may not fit.
            db.execute("UPDATE memories SET text = ?, cues = NULL WHERE id = ?", (text, memory_id))
        db.execute("UPDATE memories SET status = 'active', updated_at = ? WHERE id = ?", (now_ms(), memory_id))
        note_down(db, "user", "memory_added", memory_id)
        return memory(db, memory_id)
    corrected: str = row["replaces"]
    cues = row["cues"] if text == row["text"] else None
    correct(db, corrected, text, cues, row["message_id"], row["conversation_id"], row["quote"], actor="user")
    db.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
    return memory(db, corrected)


def correct(
    db: Connection,
    memory_id: str,
    text: str,
    cues: str | None,
    message_id: str | None,
    conversation_id: str | None,
    quote: str | None,
    *,
    actor: Actor,
) -> None:
    """Gives a memory the text that a conversation led to, and remembers where it came from."""
    set_text(db, memory_id, text, "conversation")
    db.execute(
        "UPDATE memories SET cues = ?, message_id = ?, conversation_id = ?, quote = ?, status = 'active' "
        "WHERE id = ?",
        (cues, message_id, conversation_id, quote, memory_id),
    )
    note_down(db, actor, "memory_corrected", memory_id)


def delete(db: Connection, memory_id: str, actor: Actor = "user") -> None:
    row = db.execute("DELETE FROM memories WHERE id = ? RETURNING status", (memory_id,)).fetchone()
    if row is None:
        raise missing()
    if row["status"] != "suggested":  # A suggestion that is turned down was never a memory.
        note_down(db, actor, "memory_deleted", memory_id)


def unlearn(db: Connection, memory_id: str) -> Memory | None:
    """Takes back what a message taught. A memory that it only corrected says again what it said before."""
    if _step_back(db, memory_id, "message_id"):
        note_down(db, "user", "memory_changed", memory_id, [("text", None, None)])
        return memory(db, memory_id)
    delete(db, memory_id)
    return None


def _step_back(db: Connection, memory_id: str, origin: Literal["message_id", "conversation_id"]) -> bool:
    """Brings back the last text that has another origin than the present one. False if there is none."""
    row = db.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
    if row is None:
        raise missing()
    earlier = db.execute("SELECT * FROM memory_history WHERE memory_id = ? ORDER BY seq DESC", (memory_id,))
    former = next((one for one in earlier.fetchall() if one[origin] != row[origin]), None)
    if former is None:
        return False
    db.execute(
        "UPDATE memories SET text = ?, updated_at = ?, conversation_id = ?, message_id = ?, quote = ?, "
        "cues = NULL, compared = 0 WHERE id = ?",
        (*(former[name] for name in ("text", "since", "conversation_id", "message_id", "quote")), memory_id),
    )
    db.execute("DELETE FROM memory_history WHERE memory_id = ? AND seq >= ?", (memory_id, former["seq"]))
    db.execute("DELETE FROM memory_conflicts WHERE ? IN (a, b)", (memory_id,))
    return True


def delete_all(db: Connection) -> int:
    """Forgets everything."""
    gone = db.execute("DELETE FROM memories").rowcount
    if gone:
        note_down(db, "user", "memories_deleted", None, [("count", None, str(gone))])
    return gone


def forget_conversation(db: Connection, conversation_id: str) -> int:
    """Forgets what came from a conversation, also where it has been changed since."""
    learned = db.execute("SELECT id FROM memories WHERE conversation_id = ?", (conversation_id,)).fetchall()
    for row in learned:
        if not _step_back(db, row["id"], "conversation_id"):
            db.execute("DELETE FROM memories WHERE id = ?", (row["id"],))
    db.execute("DELETE FROM memory_history WHERE conversation_id = ?", (conversation_id,))
    if learned:
        note_down(db, "user", "memories_deleted", None, [("count", None, str(len(learned)))])
    return len(learned)


def drop_expired(db: Connection) -> int:
    return db.execute("DELETE FROM memories WHERE expires_at <= ?", (now_ms(),)).rowcount


def set_cues(db: Connection, memory_id: str, text: str, cues: Iterable[str]) -> None:
    """Only if the text is still the one that the words were found for."""
    db.execute(
        "UPDATE memories SET cues = ? WHERE id = ? AND text = ? AND cues IS NULL", (tidy_cues(cues), memory_id, text)
    )


def set_conflicts(db: Connection, compared: Iterable[Kept], pairs: Iterable[tuple[str, str, str]]) -> int:
    """Saves the contradictions that were found. Those the user has settled stay settled."""
    for kept in compared:
        db.execute("UPDATE memories SET compared = 1 WHERE id = ? AND text = ?", (kept.id, kept.text))
    added = 0
    for one, other, reason in pairs:
        a, b = sorted((one, other))
        added += db.execute(
            "INSERT INTO memory_conflicts (a, b, reason, found_at) SELECT ?, ?, ?, ? "
            "WHERE (SELECT count(*) FROM memories WHERE id IN (?, ?)) = 2 ON CONFLICT DO NOTHING",
            (a, b, reason, now_ms(), a, b),
        ).rowcount
    return added


def settle(db: Connection, one: str, other: str) -> None:
    a, b = sorted((one, other))
    if not db.execute("UPDATE memory_conflicts SET settled = 1 WHERE a = ? AND b = ?", (a, b)).rowcount:
        raise missing()


def mark_used(db: Connection, answer_id: str, memory_ids: Sequence[str], *, found: bool = False) -> None:
    """`found`: the assistant has looked them up itself."""
    now = now_ms()
    start = db.execute("SELECT count(*) FROM message_memories WHERE message_id = ?", (answer_id,)).fetchone()[0]
    db.executemany(
        "INSERT INTO message_memories (message_id, memory_id, position, found) VALUES (?, ?, ?, ?)",
        [(answer_id, memory_id, position, found) for position, memory_id in enumerate(memory_ids, start)],
    )
    db.executemany(
        "UPDATE memories SET used_at = ?, used_count = used_count + 1 WHERE id = ?",
        [(now, memory_id) for memory_id in memory_ids],
    )
