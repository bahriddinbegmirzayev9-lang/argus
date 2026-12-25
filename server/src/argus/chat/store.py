"""Reading and writing conversations. Every function runs inside one transaction of `Database.run`."""

import json
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..agent import steps
from ..common import Connection, new_id, now_ms, shorten
from ..errors import AppError, ErrorCode
from ..knowledge.notes import contradictions, open_conflicts
from ..knowledge.sources import place
from ..memory.recall import gist
from ..memory.store import learned_from
from ..providers.base import Thinking, Usage
from ..schemas import (
    Attachment,
    Conversation,
    ConversationChange,
    ConversationPage,
    ConversationSummary,
    GivenNote,
    GivenPage,
    GivenPassage,
    GroupCount,
    Halt,
    MemoryNote,
    Message,
    MessageStatus,
    ModelUsage,
    Recalled,
    RecentFailure,
    SearchHit,
    SearchResult,
    TokenCount,
    UsageOverview,
)
from ..search import any_of, around, fragments, match_expression, met, simplify, stems
from .plain import plain

PAGE = 40
_TITLE_LENGTH = 60

_SUMMARY = """
SELECT c.*, substr(m.content, 1, 400) AS preview,
       EXISTS (SELECT 1 FROM messages r WHERE r.conversation_id = c.id AND r.status = 'running') AS running,
       (SELECT count(*) FROM memories k WHERE k.conversation_id = c.id AND k.status != 'suggested') AS memories
FROM conversations c LEFT JOIN messages m ON m.id = c.leaf_id
"""

#: The messages that lead to one, in no particular order. More conditions can follow.
PATH_TO = """
WITH RECURSIVE path (id, parent_id, depth) AS (
  SELECT id, parent_id, 0 FROM messages WHERE id = ?
  UNION ALL
  SELECT m.id, m.parent_id, path.depth + 1 FROM messages m JOIN path ON m.id = path.parent_id
)
SELECT m.*, path.depth FROM path JOIN messages m ON m.id = path.id WHERE true
"""


def missing(what: str) -> AppError:
    return AppError(404, ErrorCode.NOT_FOUND, what)


# Reading


def _summary(row: sqlite3.Row) -> ConversationSummary:
    return ConversationSummary(
        id=row["id"],
        title=row["title"],
        title_by=row["title_by"],
        pinned=bool(row["pinned"]),
        archived=bool(row["archived"]),
        group=row["group_name"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        running=bool(row["running"]),
        uses_memory=bool(row["uses_memory"]),
        memories=row["memories"],
        preview=shorten(plain(row["preview"] or ""), 160),
    )


def attachment(row: sqlite3.Row) -> Attachment:
    kept = row["kept_chars"]
    return Attachment(
        id=row["id"],
        name=row["name"],
        kind=row["kind"],
        media_type=row["media_type"],
        size=row["size"],
        width=row["width"],
        height=row["height"],
        pages=row["pages"],
        text_chars=row["text_chars"],
        text_cut=row["text_chars"] is not None and kept < row["text_chars"],
    )


ATTACHMENT_COLUMNS = """
a.id, a.name, a.kind, a.media_type, a.size, a.width, a.height, a.pages, a.text_chars,
coalesce(length(a.text), 0) AS kept_chars
"""


def _marks(count: int) -> str:
    return ",".join("?" * count)


def _messages(db: Connection, rows: Sequence[sqlite3.Row]) -> list[Message]:
    if not rows:
        return []
    ids = [row["id"] for row in rows]
    files: dict[str, list[Attachment]] = {}
    for start in range(0, len(ids), 500):
        part = ids[start : start + 500]
        for row in db.execute(
            f"SELECT l.message_id, {ATTACHMENT_COLUMNS} FROM message_attachments l "  # noqa: S608
            f"JOIN attachments a ON a.id = l.attachment_id WHERE l.message_id IN ({_marks(len(part))}) "
            "ORDER BY l.position",
            part,
        ):
            files.setdefault(row["message_id"], []).append(attachment(row))
    versions: dict[str | None, list[str]] = {}
    for row in db.execute(
        "SELECT id, parent_id FROM messages WHERE conversation_id = ? ORDER BY seq",
        (rows[0]["conversation_id"],),
    ):
        versions.setdefault(row["parent_id"], []).append(row["id"])
    recalled = _recalled(db, rows)
    learned = learned_from(db, [row["id"] for row in rows if row["role"] == "user"])
    done = steps.of_answers(db, {row["id"]: row["content"] for row in rows if row["role"] == "assistant"})
    return [
        Message(
            id=row["id"],
            parent_id=row["parent_id"],
            role=row["role"],
            content=row["content"],
            reasoning=row["reasoning"],
            status=row["status"],
            error=row["error"],
            finish=row["finish"],
            halted=row["halted"],
            absent=json.loads(row["absent"]),
            provider=row["provider"],
            model=row["model"],
            thinking=row["thinking"],
            tokens=TokenCount(
                input=row["input_tokens"],
                output=row["output_tokens"],
                reasoning=row["reasoning_tokens"],
                cached=row["cached_tokens"],
                context=row["context_tokens"],
            )
            if row["input_tokens"] is not None or row["output_tokens"] is not None
            else None,
            reasoning_ms=row["reasoning_ms"],
            omitted=row["omitted"],
            trimmed=bool(row["trimmed"]),
            created_at=row["created_at"],
            finished_at=row["finished_at"],
            attachments=files.get(row["id"], []),
            versions=versions[row["parent_id"]],
            recalled=recalled.get(row["id"]),
            learned=learned.get(row["id"], []),
            plan=done[row["id"]].plan if row["id"] in done else [],
            steps=done[row["id"]].steps if row["id"] in done else [],
        )
        for row in rows
    ]


def _recalled(db: Connection, rows: Sequence[sqlite3.Row]) -> dict[str, Recalled]:
    """What each answer was given. Of a memory or a source that was deleted since, nothing is left."""
    ids = [row["id"] for row in rows if row["role"] == "assistant"]
    memories: dict[str, list[MemoryNote]] = {}
    passages: dict[str, list[GivenPassage]] = {}
    learned: dict[str, list[GivenNote]] = {}
    pages: dict[str, list[GivenPage]] = {}
    for start in range(0, len(ids), 500):
        part = ids[start : start + 500]
        for row in db.execute(
            "SELECT l.message_id, m.id, m.text FROM message_memories l JOIN memories m ON m.id = l.memory_id "  # noqa: S608
            f"WHERE l.message_id IN ({_marks(len(part))}) ORDER BY l.position",
            part,
        ):
            memories.setdefault(row["message_id"], []).append(MemoryNote(id=row["id"], text=row["text"]))
        for row in db.execute(
            "SELECT l.message_id, l.number, p.*, s.name, s.kind FROM message_passages l "  # noqa: S608
            "JOIN passages p ON p.id = l.passage_id JOIN sources s ON s.id = p.source_id "
            f"WHERE l.message_id IN ({_marks(len(part))}) ORDER BY l.number",
            part,
        ):
            passages.setdefault(row["message_id"], []).append(_passage(row))
        for row in db.execute(
            "SELECT l.message_id, l.number, n.id AS note_id, n.text, n.kind, n.quote, n.passage_id, n.source_id, "  # noqa: S608
            "s.name, p.page, p.heading, p.path, p.line, p.start_ms, p.end_ms FROM message_notes l "
            "JOIN notes n ON n.id = l.note_id LEFT JOIN sources s ON s.id = n.source_id "
            f"LEFT JOIN passages p ON p.id = n.passage_id WHERE l.message_id IN ({_marks(len(part))}) "
            "AND n.status != 'paused' ORDER BY l.number",
            part,
        ):
            learned.setdefault(row["message_id"], []).append(_note(row))
        for row in db.execute(
            f"SELECT * FROM message_pages WHERE message_id IN ({_marks(len(part))}) ORDER BY number",  # noqa: S608
            part,
        ):
            pages.setdefault(row["message_id"], []).append(
                GivenPage(
                    number=row["number"], address=row["address"], title=row["title"], text=row["text"], at=row["at"]
                )
            )
    withheld = {row["id"]: row["withheld"] for row in rows}
    conflicts = open_conflicts(db) if passages or learned else []
    return {
        answer_id: Recalled(
            memories=memories.get(answer_id, []),
            passages=passages.get(answer_id, []),
            notes=learned.get(answer_id, []),
            pages=pages.get(answer_id, []),
            contradictions=contradictions(conflicts, passages.get(answer_id, []), learned.get(answer_id, [])),
            withheld=withheld[answer_id],
        )
        for answer_id in ids
        if any(answer_id in given for given in (memories, passages, learned, pages)) or withheld[answer_id]
    }


def recalled_by(db: Connection, answer_id: str) -> Recalled | None:
    """The same for one answer, which may still be being written."""
    return _recalled(db, db.execute("SELECT * FROM messages WHERE id = ?", (answer_id,)).fetchall()).get(answer_id)


def _passage(row: sqlite3.Row) -> GivenPassage:
    return GivenPassage(
        number=row["number"],
        passage_id=row["id"],
        source_id=row["source_id"],
        source=row["name"],
        kind=row["kind"],
        origin=row["origin"],
        text=row["text"].strip(),
        **place(row),  # type: ignore[arg-type]
    )


def _note(row: sqlite3.Row) -> GivenNote:
    return GivenNote(
        number=row["number"],
        id=row["note_id"],
        text=row["text"],
        kind=row["kind"],
        quote=row["quote"],
        passage_id=row["passage_id"],
        source_id=row["source_id"],
        source=row["name"],
        **place(row),  # type: ignore[arg-type]
    )


def path_to(db: Connection, message_id: str) -> list[Message]:
    """The messages from the first one down to this one."""
    return _messages(db, db.execute(f"{PATH_TO} ORDER BY path.depth DESC", (message_id,)).fetchall())


def message(db: Connection, message_id: str) -> Message:
    rows = db.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchall()
    if not rows:
        raise missing("message")
    return _messages(db, rows)[0]


def conversation_of(db: Connection, message_id: str) -> str:
    row = db.execute("SELECT conversation_id FROM messages WHERE id = ?", (message_id,)).fetchone()
    if row is None:
        raise missing("message")
    return str(row["conversation_id"])


def _change_of(db: Connection, conversation_id: str) -> str | None:
    """The change to the program itself that a conversation is about."""
    row = db.execute("SELECT id FROM code_changes WHERE conversation_id = ?", (conversation_id,)).fetchone()
    return str(row["id"]) if row else None


def conversation(db: Connection, conversation_id: str) -> Conversation:
    row = db.execute(f"{_SUMMARY} WHERE c.id = ?", (conversation_id,)).fetchone()
    if row is None:
        raise missing("conversation")
    found = path_to(db, row["leaf_id"]) if row["leaf_id"] else []
    return Conversation(**dict(_summary(row)), messages=found, change_id=_change_of(db, conversation_id))


def everything_in(db: Connection, conversation_id: str) -> Conversation:
    """A conversation with all versions of its messages, in the order they were written."""
    row = db.execute(f"{_SUMMARY} WHERE c.id = ?", (conversation_id,)).fetchone()
    if row is None:
        raise missing("conversation")
    rows = db.execute("SELECT * FROM messages WHERE conversation_id = ? ORDER BY seq", (conversation_id,)).fetchall()
    return Conversation(
        **dict(_summary(row)), messages=_messages(db, rows), change_id=_change_of(db, conversation_id)
    )


def conversations(
    db: Connection, *, archived: bool, group: str | None, after: str | None, limit: int = PAGE
) -> ConversationPage:
    """Pinned ones first, then the most recently used."""
    where = ["c.archived = ?"]
    values: list[object] = [int(archived)]
    if group is not None:
        where.append("c.group_name = ?")
        values.append(group)
    if after is not None:
        try:
            pinned, updated, seq = map(int, after.split("-"))
        except ValueError:
            raise AppError(400, ErrorCode.INVALID, "after") from None
        where.append("(c.pinned, c.updated_at, c.seq) < (?, ?, ?)")
        values += [pinned, updated, seq]
    rows = db.execute(
        f"{_SUMMARY} WHERE {' AND '.join(where)} ORDER BY c.pinned DESC, c.updated_at DESC, c.seq DESC LIMIT ?",
        (*values, limit + 1),
    ).fetchall()
    last = rows[limit - 1] if len(rows) > limit else None
    return ConversationPage(
        conversations=[_summary(row) for row in rows[:limit]],
        next=f"{last['pinned']}-{last['updated_at']}-{last['seq']}" if last else None,
    )


def title_of(db: Connection, conversation_id: str) -> str:
    row = db.execute("SELECT title FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
    return str(row["title"]) if row else ""


def groups(db: Connection) -> list[GroupCount]:
    rows = db.execute(
        "SELECT group_name, count(*) AS n FROM conversations WHERE group_name IS NOT NULL AND archived = 0 "
        "GROUP BY group_name ORDER BY group_name COLLATE NOCASE"
    )
    return [GroupCount(name=row["group_name"], count=row["n"]) for row in rows]


def search(db: Connection, query: str) -> list[SearchResult]:
    """Conversations whose title or messages contain every word, best matches first."""
    wanted = match_expression(query)
    if wanted is None:
        return []
    hits: dict[str, list[SearchHit]] = {}
    for row in db.execute(
        "SELECT c.id FROM title_search JOIN conversations c ON c.seq = title_search.rowid "
        "WHERE title_search MATCH ? ORDER BY bm25(title_search), c.updated_at DESC LIMIT 20",
        (wanted,),
    ):
        hits[row["id"]] = []
    for row in db.execute(
        "SELECT m.id, m.conversation_id, m.role, m.content, m.created_at "
        "FROM message_search JOIN messages m ON m.seq = message_search.rowid "
        "WHERE message_search MATCH ? ORDER BY bm25(message_search) LIMIT 200",
        (wanted,),
    ):
        found = hits.setdefault(row["conversation_id"], []) if len(hits) < 30 else hits.get(row["conversation_id"])
        if found is not None and len(found) < 3:
            found.append(
                SearchHit(
                    message_id=row["id"],
                    role=row["role"],
                    created_at=row["created_at"],
                    fragments=fragments(plain(row["content"]), query),
                )
            )
    results = []
    for conversation_id, found in hits.items():
        row = db.execute(f"{_SUMMARY} WHERE c.id = ?", (conversation_id,)).fetchone()
        title = fragments(row["title"], query, whole=True)
        results.append(SearchResult(conversation=_summary(row), title=title, hits=found))
    return results


def look_back(db: Connection, question: str, *, besides: str, provider: str | None) -> list[SearchResult]:
    """Other conversations in which something was said about this, best first.

    `provider`: only what was said to the models of this one. What the user has told a model on this computer must
    not reach the cloud through another conversation, and one that is kept out of the memory stays out.
    """
    wanted = any_of(gist(question))
    if wanted is None:
        return []
    asked = len(set(stems(question)))
    found: dict[str, list[sqlite3.Row]] = {}
    for row in db.execute(
        "SELECT m.id, m.conversation_id, m.role, m.content, m.created_at FROM message_search "
        "JOIN messages m ON m.seq = message_search.rowid JOIN conversations c ON c.id = m.conversation_id "
        "WHERE message_search MATCH ? AND c.uses_memory = 1 AND c.id != ? AND (? IS NULL OR NOT EXISTS ("
        "  SELECT 1 FROM messages a WHERE a.conversation_id = c.id AND a.role = 'assistant' AND a.provider != ?"
        ")) ORDER BY bm25(message_search) LIMIT 60",
        (wanted, besides, provider, provider),
    ):
        # One common word in a long message says nothing.
        if len(met(stems(question), frozenset(stems(row["content"])))) * 3 >= min(asked, 6):
            found.setdefault(row["conversation_id"], []).append(row)
    results = []
    for conversation_id, rows in list(found.items())[:6]:
        summary = _summary(db.execute(f"{_SUMMARY} WHERE c.id = ?", (conversation_id,)).fetchone())
        hits = [
            SearchHit(
                message_id=row["id"],
                role=row["role"],
                created_at=row["created_at"],
                fragments=around(plain(row["content"]), stems(question)),
            )
            for row in rows[:3]
        ]
        results.append(SearchResult(conversation=summary, title=[], hits=hits))
    return results


def may_be_read(db: Connection, conversation_id: str, *, provider: str | None) -> bool:
    """Whether another conversation may look into this one (see `look_back`)."""
    row = db.execute(
        "SELECT uses_memory, EXISTS (SELECT 1 FROM messages a WHERE a.conversation_id = c.id "
        "AND a.role = 'assistant' AND a.provider != ?) AS foreign_ FROM conversations c WHERE c.id = ?",
        (provider, conversation_id),
    ).fetchone()
    return row is not None and bool(row["uses_memory"]) and (provider is None or not row["foreign_"])


# Writing


def index_message(db: Connection, seq: int, text: str) -> None:
    db.execute("DELETE FROM message_search WHERE rowid = ?", (seq,))
    if text.strip():
        db.execute("INSERT INTO message_search (rowid, text) VALUES (?, ?)", (seq, simplify(text)))


def index_title(db: Connection, seq: int, title: str) -> None:
    db.execute("DELETE FROM title_search WHERE rowid = ?", (seq,))
    db.execute("INSERT INTO title_search (rowid, text) VALUES (?, ?)", (seq, simplify(title)))


@dataclass(frozen=True, slots=True)
class Begun:
    conversation_id: str
    #: The empty answer that a run will fill.
    answer_id: str


@dataclass(frozen=True, slots=True)
class AnswerBy:
    provider: str
    model: str
    thinking: Thinking


def _refuse_if_running(db: Connection, conversation_id: str) -> None:
    running = db.execute(
        "SELECT 1 FROM messages WHERE conversation_id = ? AND status = 'running'", (conversation_id,)
    ).fetchone()
    if running:
        raise AppError(409, ErrorCode.BUSY, "an answer is still being written")


def _add_answer(db: Connection, conversation_id: str, parent_id: str, by: AnswerBy) -> Begun:
    answer_id, now = new_id(), now_ms()
    db.execute(
        "INSERT INTO messages (id, conversation_id, parent_id, role, status, provider, model, thinking, created_at) "
        "VALUES (?, ?, ?, 'assistant', 'running', ?, ?, ?, ?)",
        (answer_id, conversation_id, parent_id, by.provider, by.model, by.thinking, now),
    )
    db.execute("UPDATE conversations SET leaf_id = ?, updated_at = ? WHERE id = ?", (answer_id, now, conversation_id))
    return Begun(conversation_id, answer_id)


def ask(
    db: Connection,
    *,
    conversation_id: str | None,
    parent_id: str | None,
    text: str,
    attachment_ids: Sequence[str],
    by: AnswerBy,
    uses_memory: bool = True,
) -> Begun:
    """Saves the user's message and an empty answer to it."""
    names = _attachment_names(db, attachment_ids)
    now = now_ms()
    if conversation_id is None:
        if parent_id is not None:
            raise AppError(400, ErrorCode.INVALID, "parent_id")
        conversation_id = new_id()
        title = shorten(text, _TITLE_LENGTH) or shorten(", ".join(names), _TITLE_LENGTH)
        made = db.execute(
            "INSERT INTO conversations (id, title, created_at, updated_at, uses_memory) VALUES (?, ?, ?, ?, ?)",
            (conversation_id, title, now, now, int(uses_memory)),
        )
        index_title(db, made.lastrowid or 0, title)
    else:
        if not db.execute("SELECT 1 FROM conversations WHERE id = ?", (conversation_id,)).fetchone():
            raise missing("conversation")
        _refuse_if_running(db, conversation_id)
        if parent_id is not None:
            parent = db.execute(
                "SELECT role FROM messages WHERE id = ? AND conversation_id = ?", (parent_id, conversation_id)
            ).fetchone()
            if parent is None or parent["role"] != "assistant":
                raise AppError(400, ErrorCode.INVALID, "parent_id")
    message_id = new_id()
    made = db.execute(
        "INSERT INTO messages (id, conversation_id, parent_id, role, content, status, created_at, finished_at) "
        "VALUES (?, ?, ?, 'user', ?, 'complete', ?, ?)",
        (message_id, conversation_id, parent_id, text, now, now),
    )
    db.executemany(
        "INSERT INTO message_attachments (message_id, attachment_id, position) VALUES (?, ?, ?)",
        [(message_id, attachment_id, position) for position, attachment_id in enumerate(attachment_ids)],
    )
    index_message(db, made.lastrowid or 0, " ".join([text, *names]))
    return _add_answer(db, conversation_id, message_id, by)


def _attachment_names(db: Connection, ids: Sequence[str]) -> list[str]:
    if len(set(ids)) != len(ids):
        raise AppError(400, ErrorCode.INVALID, "attachments")
    found = {
        row["id"]: row["name"]
        for row in db.execute(f"SELECT id, name FROM attachments WHERE id IN ({_marks(len(ids))})", ids)  # noqa: S608
    }
    if len(found) != len(ids):
        raise missing("attachment")
    return [found[attachment_id] for attachment_id in ids]


def answer_again(db: Connection, answer_id: str, by: AnswerBy) -> Begun:
    """Adds another version of an answer. One that failed before its first word is replaced."""
    row = db.execute("SELECT * FROM messages WHERE id = ?", (answer_id,)).fetchone()
    if row is None:
        raise missing("message")
    if row["role"] != "assistant":
        raise AppError(400, ErrorCode.INVALID, "only answers can be written again")
    conversation_id = row["conversation_id"]
    _refuse_if_running(db, conversation_id)
    has_replies = db.execute("SELECT 1 FROM messages WHERE parent_id = ?", (answer_id,)).fetchone()
    begun = _add_answer(db, conversation_id, row["parent_id"], by)
    if not row["content"] and not has_replies:
        db.execute("DELETE FROM messages WHERE id = ?", (answer_id,))
    return begun


def choose_version(db: Connection, conversation_id: str, message_id: str) -> None:
    """Shows the version that contains this message, down to its most recent reply."""
    _refuse_if_running(db, conversation_id)
    children: dict[str | None, str] = {}
    known = set()
    for row in db.execute(
        "SELECT id, parent_id FROM messages WHERE conversation_id = ? ORDER BY seq", (conversation_id,)
    ):
        known.add(row["id"])
        children[row["parent_id"]] = row["id"]  # The latest one wins.
    if message_id not in known:
        raise missing("message")
    leaf = message_id
    while leaf in children:
        leaf = children[leaf]
    db.execute("UPDATE conversations SET leaf_id = ? WHERE id = ?", (leaf, conversation_id))


def save_progress(db: Connection, answer_id: str, content: str, reasoning: str) -> None:
    db.execute(
        "UPDATE messages SET content = ?, reasoning = ? WHERE id = ? AND status = 'running'",
        (content, reasoning, answer_id),
    )


@dataclass(frozen=True, slots=True)
class Outcome:
    status: MessageStatus
    content: str
    reasoning: str
    usage: Usage
    finish: str | None = None
    error: ErrorCode | None = None
    reasoning_ms: int | None = None
    omitted: int = 0
    trimmed: bool = False
    halted: Halt | None = None
    #: How much of the context was taken up at the end, in tokens.
    filled: int | None = None
    #: Files that the answer names and that are not there.
    absent: Sequence[str] = ()


def finish_answer(db: Connection, answer_id: str, outcome: Outcome) -> Message:
    now = now_ms()
    row = db.execute(
        "UPDATE messages SET status = ?, content = ?, reasoning = ?, finish = ?, error = ?, input_tokens = ?, "
        "output_tokens = ?, reasoning_tokens = ?, cached_tokens = ?, context_tokens = ?, reasoning_ms = ?, "
        "omitted = ?, trimmed = ?, halted = ?, absent = ?, finished_at = ? WHERE id = ? "
        "RETURNING seq, conversation_id",
        (
            outcome.status,
            outcome.content,
            outcome.reasoning,
            outcome.finish,
            outcome.error,
            outcome.usage.input,
            outcome.usage.output,
            outcome.usage.reasoning,
            outcome.usage.cached,
            outcome.filled,
            outcome.reasoning_ms,
            outcome.omitted,
            int(outcome.trimmed),
            outcome.halted,
            json.dumps(list(outcome.absent), ensure_ascii=False),
            now,
            answer_id,
        ),
    ).fetchone()
    if row is None:
        raise missing("message")
    steps.close(db, answer_id)
    index_message(db, row["seq"], outcome.content)
    db.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, row["conversation_id"]))
    return message(db, answer_id)


def recover(db: Connection) -> int:
    """Closes answers that were cut off when the server last stopped. Their text so far is kept."""
    rows = db.execute("SELECT seq, content FROM messages WHERE status = 'running'").fetchall()
    for row in rows:
        db.execute(
            "UPDATE messages SET status = 'failed', error = ?, finished_at = ? WHERE seq = ?",
            (ErrorCode.INTERRUPTED, now_ms(), row["seq"]),
        )
        index_message(db, row["seq"], row["content"])
    steps.recover(db)
    return len(rows)


def change(db: Connection, conversation_id: str, wanted: ConversationChange) -> ConversationSummary:
    row = db.execute("SELECT seq FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
    if row is None:
        raise missing("conversation")
    if wanted.title is not None:
        db.execute(
            "UPDATE conversations SET title = ?, title_by = 'user' WHERE id = ?",
            (wanted.title, conversation_id),
        )
        index_title(db, row["seq"], wanted.title)
    if wanted.pinned is not None:
        db.execute("UPDATE conversations SET pinned = ? WHERE id = ?", (int(wanted.pinned), conversation_id))
    if wanted.archived is not None:
        db.execute("UPDATE conversations SET archived = ? WHERE id = ?", (int(wanted.archived), conversation_id))
    if wanted.uses_memory is not None:
        db.execute(
            "UPDATE conversations SET uses_memory = ? WHERE id = ?", (int(wanted.uses_memory), conversation_id)
        )
    if "group" in wanted.model_fields_set:
        db.execute("UPDATE conversations SET group_name = ? WHERE id = ?", (wanted.group, conversation_id))
    return _summary(db.execute(f"{_SUMMARY} WHERE c.id = ?", (conversation_id,)).fetchone())


def set_model_title(db: Connection, conversation_id: str, title: str) -> bool:
    """Replaces an automatic title. A title the user chose is never touched."""
    row = db.execute(
        "UPDATE conversations SET title = ?, title_by = 'model' WHERE id = ? AND title_by = 'auto' RETURNING seq",
        (title, conversation_id),
    ).fetchone()
    if row is None:
        return False
    index_title(db, row["seq"], title)
    return True


def delete(db: Connection, conversation_id: str) -> list[str]:
    """Deletes a conversation with everything in it. Returns the files that belonged to nothing else.

    What the user agreed to remember from it stays, without the words it came from. Suggestions go with it.
    """
    db.execute("DELETE FROM memories WHERE conversation_id = ? AND status = 'suggested'", (conversation_id,))
    db.execute("UPDATE memories SET quote = NULL WHERE conversation_id = ?", (conversation_id,))
    files = [
        row["attachment_id"]
        for row in db.execute(
            "SELECT DISTINCT l.attachment_id FROM message_attachments l JOIN messages m ON m.id = l.message_id "
            "WHERE m.conversation_id = ?",
            (conversation_id,),
        )
    ]
    if db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,)).rowcount == 0:
        raise missing("conversation")
    return [
        file_id
        for file_id in files
        if db.execute(
            "DELETE FROM attachments WHERE id = ? "
            "AND NOT EXISTS (SELECT 1 FROM message_attachments l WHERE l.attachment_id = attachments.id)",
            (file_id,),
        ).rowcount
    ]


def set_examined(db: Connection, question_ids: Iterable[str]) -> None:
    db.executemany("UPDATE messages SET examined = 1 WHERE id = ?", [(question_id,) for question_id in question_ids])


# Token use


def add_usage(
    db: Connection,
    *,
    conversation_id: str | None,
    provider: str,
    model: str,
    purpose: str,
    usage: Usage,
    duration_ms: int,
    first_token_ms: int | None = None,
    error: str | None = None,
) -> None:
    # The conversation may have been deleted while the request was running.
    known = db.execute("SELECT id FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
    db.execute(
        "INSERT INTO usage (at, conversation_id, provider, model, purpose, input_tokens, output_tokens, "
        "reasoning_tokens, cached_tokens, duration_ms, first_token_ms, error) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            now_ms(),
            known and known["id"],
            provider,
            model,
            purpose,
            usage.input,
            usage.output,
            usage.reasoning,
            usage.cached,
            duration_ms,
            first_token_ms,
            error,
        ),
    )


def usage_since(db: Connection, since: int) -> UsageOverview:
    rows: Iterable[sqlite3.Row] = db.execute(
        "SELECT provider, model, count(*) AS requests, sum(error IS NOT NULL AND error != 'stopped') AS failed, "
        "coalesce(sum(input_tokens), 0) AS input, coalesce(sum(output_tokens), 0) AS output, "
        "coalesce(sum(reasoning_tokens), 0) AS reasoning, coalesce(sum(cached_tokens), 0) AS cached, "
        "sum(input_tokens IS NULL) AS uncounted "
        "FROM usage WHERE at >= ? GROUP BY provider, model ORDER BY requests DESC, model",
        (since,),
    )
    models = [ModelUsage(**dict(row)) for row in rows]
    failures = db.execute(
        "SELECT at, provider, model, error AS code, conversation_id FROM usage "
        "WHERE at >= ? AND error IS NOT NULL AND error != 'stopped' ORDER BY at DESC, seq DESC LIMIT 10",
        (since,),
    )
    return UsageOverview(
        since=since, models=models, failures=[RecentFailure.model_validate(dict(row)) for row in failures]
    )
