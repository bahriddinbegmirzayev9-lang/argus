"""What was learned from the sources: statements, sorted by subject and topic.

A model only suggests them. They count as known once the user approves them. Every function runs inside one
transaction of `Database.run`.
"""

import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from ..common import Connection, new_id, now_ms
from ..credentials import holds_secret
from ..errors import AppError, ErrorCode
from ..journal import Change
from ..journal import write as note_down
from ..schemas import (
    GivenNote,
    GivenPassage,
    LearnedOverview,
    NewNote,
    Note,
    NoteChange,
    NoteConflict,
    NoteDecision,
    NoteHit,
    NoteKind,
    NoteStatus,
    Subject,
    Topic,
    TopicChange,
)
from ..search import any_of, around, met, simplify, stems, ways, weight
from .finding import ENOUGH, rarity_of
from .sources import NOTHING_LEARNED, count_notes, place

MOST = 50_000
MOST_TOPICS = 1000

_NOTE = """
SELECT n.*, p.page, p.heading, p.path, p.line, p.start_ms, p.end_ms,
       n.local_only OR coalesce(s.local_only, 0) AS private,
       (SELECT count(DISTINCT coalesce(o.source_id, o.id)) FROM note_relations r
        JOIN notes o ON o.id = iif(r.a = n.id, r.b, r.a)
        WHERE (r.a = n.id OR r.b = n.id) AND r.relation = 'agree') AS agree
FROM notes n LEFT JOIN passages p ON p.id = n.passage_id LEFT JOIN sources s ON s.id = n.source_id
"""


def missing(what: str = "note") -> AppError:
    return AppError(404, ErrorCode.NOT_FOUND, what)


def _note(row: sqlite3.Row) -> Note:
    return Note(
        id=row["id"],
        topic_id=row["topic_id"],
        source_id=row["source_id"],
        passage_id=row["passage_id"],
        kind=row["kind"],
        text=row["text"],
        quote=row["quote"],
        status=row["status"],
        outdated=bool(row["outdated"]),
        edited=bool(row["edited"]),
        local_only=bool(row["private"]),
        agree=row["agree"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        **place(row),  # type: ignore[arg-type]
    )


# Reading


def note(db: Connection, note_id: str) -> Note:
    row = db.execute(f"{_NOTE} WHERE n.id = ?", (note_id,)).fetchone()
    if row is None:
        raise missing()
    return _note(row)


def notes(
    db: Connection, *, source_id: str | None = None, topic_id: str | None = None, waiting: bool = False
) -> list[Note]:
    """In the order of the source. What waits for a decision comes first; with `waiting`, only that."""
    return [
        _note(row)
        for row in db.execute(
            f"{_NOTE} WHERE (? IS NULL OR n.source_id = ?) AND (? IS NULL OR n.topic_id = ?) "
            "AND (NOT ? OR n.status = 'draft' OR n.outdated AND n.status != 'paused') "
            "ORDER BY n.status = 'draft' DESC, n.source_id, p.position, n.seq",
            (source_id, source_id, topic_id, topic_id, waiting),
        )
    ]


def overview(db: Connection) -> LearnedOverview:
    counts = count_notes(db, "topic_id")
    origins: dict[str, list[str]] = defaultdict(list)
    for row in db.execute("SELECT DISTINCT topic_id, source_id FROM notes WHERE source_id IS NOT NULL"):
        origins[row["topic_id"]].append(row["source_id"])
    topics: dict[str, list[Topic]] = defaultdict(list)
    for row in db.execute("SELECT * FROM topics ORDER BY created_at, rowid"):
        topics[row["subject_id"]].append(
            Topic(
                id=row["id"],
                subject_id=row["subject_id"],
                name=row["name"],
                notes=counts.get(row["id"], NOTHING_LEARNED),
                source_ids=origins[row["id"]],
            )
        )
    subjects = [
        Subject(id=row["id"], name=row["name"], topics=topics[row["id"]])
        for row in db.execute("SELECT * FROM subjects ORDER BY created_at, rowid")
    ]
    return LearnedOverview(subjects=subjects, conflicts=conflicts(db), uncompared=uncompared(db))


# Subjects and topics


def _named(rows: Iterable[sqlite3.Row], name: str) -> str | None:
    """Spelling does not make another topic."""
    wanted = simplify(name).split()
    return next((row["id"] for row in rows if simplify(row["name"]).split() == wanted), None)


def subject_named(db: Connection, name: str) -> str:
    """The subject with this name. It is made if there is none."""
    known = _named(db.execute("SELECT id, name FROM subjects"), name)
    if known:
        return known
    subject_id = new_id()
    _refuse_too_many(db)
    db.execute("INSERT INTO subjects (id, name, created_at) VALUES (?, ?, ?)", (subject_id, name, now_ms()))
    return subject_id


def topic_named(db: Connection, subject_id: str, name: str) -> str:
    known = _named(db.execute("SELECT id, name FROM topics WHERE subject_id = ?", (subject_id,)), name)
    if known:
        return known
    if not db.execute("SELECT 1 FROM subjects WHERE id = ?", (subject_id,)).fetchone():
        raise missing("subject")
    _refuse_too_many(db)
    topic_id = new_id()
    db.execute(
        "INSERT INTO topics (id, subject_id, name, created_at) VALUES (?, ?, ?, ?)",
        (topic_id, subject_id, name, now_ms()),
    )
    return topic_id


def _refuse_too_many(db: Connection) -> None:
    if db.execute("SELECT count(*) FROM topics").fetchone()[0] >= MOST_TOPICS:
        raise AppError(409, ErrorCode.TOO_MANY, f"{MOST_TOPICS} topics")


def add_subject(db: Connection, name: str) -> None:
    if _named(db.execute("SELECT id, name FROM subjects"), name) is None:
        subject_named(db, name)
        note_down(db, "user", "topic_added", name)


def add_topic(db: Connection, subject_id: str, name: str) -> None:
    if _named(db.execute("SELECT id, name FROM topics WHERE subject_id = ?", (subject_id,)), name) is None:
        topic_named(db, subject_id, name)
        note_down(db, "user", "topic_added", name)


def rename_subject(db: Connection, subject_id: str, name: str) -> None:
    row = db.execute("SELECT name FROM subjects WHERE id = ?", (subject_id,)).fetchone()
    if row is None:
        raise missing("subject")
    db.execute("UPDATE subjects SET name = ? WHERE id = ?", (name, subject_id))
    note_down(db, "user", "topic_changed", name, [("name", row["name"], name)])


def delete_subject(db: Connection, subject_id: str) -> None:
    """With its topics and all that was learned about them. The sources stay."""
    row = db.execute("DELETE FROM subjects WHERE id = ? RETURNING name", (subject_id,)).fetchone()
    if row is None:
        raise missing("subject")
    note_down(db, "user", "topic_deleted", row["name"])


def change_topic(db: Connection, topic_id: str, wanted: TopicChange) -> None:
    row = db.execute("SELECT * FROM topics WHERE id = ?", (topic_id,)).fetchone()
    if row is None:
        raise missing("topic")
    if wanted.into is not None:
        other = db.execute("SELECT name FROM topics WHERE id = ?", (wanted.into,)).fetchone()
        if other is None or wanted.into == topic_id:
            raise missing("topic")
        db.execute("UPDATE notes SET topic_id = ? WHERE topic_id = ?", (wanted.into, topic_id))
        db.execute("UPDATE quizzes SET topic_id = ? WHERE topic_id = ?", (wanted.into, topic_id))
        db.execute("DELETE FROM topics WHERE id = ?", (topic_id,))
        note_down(db, "user", "topic_changed", row["name"], [("into", row["name"], other["name"])])
        return
    if wanted.subject_id is not None and wanted.subject_id != row["subject_id"]:
        if not db.execute("SELECT 1 FROM subjects WHERE id = ?", (wanted.subject_id,)).fetchone():
            raise missing("subject")
        db.execute("UPDATE topics SET subject_id = ? WHERE id = ?", (wanted.subject_id, topic_id))
        note_down(db, "user", "topic_changed", row["name"])
    if wanted.name is not None and wanted.name != row["name"]:
        db.execute("UPDATE topics SET name = ? WHERE id = ?", (wanted.name, topic_id))
        note_down(db, "user", "topic_changed", wanted.name, [("name", row["name"], wanted.name)])


def delete_topic(db: Connection, topic_id: str) -> None:
    row = db.execute("DELETE FROM topics WHERE id = ? RETURNING name", (topic_id,)).fetchone()
    if row is None:
        raise missing("topic")
    note_down(db, "user", "topic_deleted", row["name"])


def only_private(db: Connection) -> set[str]:
    """The topics and subjects whose names come only from what may not leave this computer."""
    rows = db.execute(
        "SELECT n.topic_id AS id FROM notes n LEFT JOIN sources s ON s.id = n.source_id GROUP BY n.topic_id "
        "HAVING min(n.local_only OR coalesce(s.local_only, 0)) "
        "UNION ALL "
        "SELECT subject_id FROM sources WHERE subject_id IS NOT NULL GROUP BY subject_id HAVING min(local_only)"
    )
    return {row["id"] for row in rows}


def topics_of(db: Connection, source_id: str) -> set[str]:
    return {row["topic_id"] for row in db.execute("SELECT topic_id FROM notes WHERE source_id = ?", (source_id,))}


def drop_empty(db: Connection, topic_ids: Iterable[str]) -> None:
    """A topic about which nothing is known any more says nothing. The same goes for its subject."""
    for topic_id in topic_ids:
        gone = db.execute(
            "DELETE FROM topics WHERE id = ? AND NOT EXISTS (SELECT 1 FROM notes n WHERE n.topic_id = topics.id) "
            "AND NOT EXISTS (SELECT 1 FROM quizzes q WHERE q.topic_id = topics.id) RETURNING subject_id",
            (topic_id,),
        ).fetchone()
        if gone is not None:
            db.execute(
                "DELETE FROM subjects WHERE id = ? "
                "AND NOT EXISTS (SELECT 1 FROM topics t WHERE t.subject_id = subjects.id) "
                "AND NOT EXISTS (SELECT 1 FROM sources s WHERE s.subject_id = subjects.id)",
                (gone["subject_id"],),
            )


# Writing


def _index(db: Connection, note_id: str) -> None:
    row = db.execute(
        "SELECT n.seq, n.text, n.quote, n.kind, t.name FROM notes n JOIN topics t ON t.id = n.topic_id "
        "WHERE n.id = ?",
        (note_id,),
    ).fetchone()
    db.execute("DELETE FROM note_search WHERE rowid = ?", (row["seq"],))
    db.execute(
        "INSERT INTO note_search (rowid, text) VALUES (?, ?)",
        (row["seq"], simplify(f"{row['name']}\n{row['text']}\n{row['quote'] or ''}")),
    )


def add(
    db: Connection,
    topic_id: str,
    kind: NoteKind,
    text: str,
    *,
    source_id: str | None,
    passage_id: int | None,
    quote: str | None,
    status: NoteStatus,
    local_only: bool = False,
) -> str:
    if db.execute("SELECT count(*) FROM notes").fetchone()[0] >= MOST:
        raise AppError(409, ErrorCode.TOO_MANY, f"{MOST} notes")
    note_id, now = new_id(), now_ms()
    db.execute(
        "INSERT INTO notes (id, topic_id, source_id, passage_id, kind, text, quote, status, local_only, created_at, "
        "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (note_id, topic_id, source_id, passage_id, kind, text, quote, status, int(local_only), now, now),
    )
    _index(db, note_id)
    return note_id


def add_own(db: Connection, new: NewNote) -> Note:
    """What the user says counts at once."""
    if holds_secret(f"{new.text} {new.quote or ''}"):
        raise AppError(422, ErrorCode.SECRET)
    wrong = note(db, new.corrects) if new.corrects else None
    if new.topic_id is not None:
        if not db.execute("SELECT 1 FROM topics WHERE id = ?", (new.topic_id,)).fetchone():
            raise missing("topic")
        topic_id = new.topic_id
    elif new.topic is not None:
        topic_id = topic_named(db, new.subject_id or subject_named(db, new.topic), new.topic)
    elif wrong is not None:
        topic_id = wrong.topic_id
    else:
        raise AppError(422, ErrorCode.INVALID, "a topic is missing")
    note_id = add(
        db,
        topic_id,
        new.kind,
        new.text,
        source_id=None,
        passage_id=None,
        quote=new.quote or (wrong.text if wrong else None),
        status="approved",
        local_only=new.local_only or bool(wrong and wrong.local_only),
    )
    if wrong is not None:
        db.execute("UPDATE notes SET status = 'paused', updated_at = ? WHERE id = ?", (now_ms(), wrong.id))
        a, b = sorted((wrong.id, note_id))
        db.execute(
            "INSERT OR REPLACE INTO note_relations (a, b, relation, reason, found_at, settled) "
            "VALUES (?, ?, 'conflict', '', ?, 1)",
            (a, b, now_ms()),
        )
    note_down(db, "user", "note_added", _topic_name(db, topic_id))
    return note(db, note_id)


def _topic_name(db: Connection, topic_id: str) -> str:
    row = db.execute("SELECT name FROM topics WHERE id = ?", (topic_id,)).fetchone()
    return str(row["name"]) if row else ""


def approve(db: Connection, ids: Sequence[str]) -> int:
    """Only the user does this. No model can."""
    approved = 0
    topics: dict[str, int] = defaultdict(int)
    for note_id in ids:
        row = db.execute(
            "UPDATE notes SET status = 'approved', updated_at = ? WHERE id = ? AND status != 'approved' "
            "RETURNING topic_id",
            (now_ms(), note_id),
        ).fetchone()
        if row is not None:
            approved += 1
            topics[row["topic_id"]] += 1
    for topic_id, count in topics.items():
        note_down(db, "user", "notes_approved", _topic_name(db, topic_id), [("count", None, str(count))])
    return approved


def change(db: Connection, note_id: str, wanted: NoteChange) -> Note:
    before = note(db, note_id)
    changed: list[Change] = []
    if wanted.text is not None and wanted.text != before.text:
        if holds_secret(wanted.text):
            raise AppError(422, ErrorCode.SECRET)
        # The journal says that it was changed, but not what it said: what is deleted later has to be gone.
        db.execute("UPDATE notes SET text = ?, edited = 1, compared = 0 WHERE id = ?", (wanted.text, note_id))
        db.execute("DELETE FROM note_relations WHERE a = ? OR b = ?", (note_id, note_id))
        changed.append(("text", None, None))
    for name in ("kind", "status", "topic_id"):
        value, old = getattr(wanted, name), getattr(before, name)
        if value is None or value == old:
            continue
        if name == "topic_id" and not _topic_name(db, value):
            raise missing("topic")
        db.execute(f"UPDATE notes SET {name} = ? WHERE id = ?", (value, note_id))  # noqa: S608
        changed.append(
            ("topic", _topic_name(db, old), _topic_name(db, value)) if name == "topic_id" else (name, old, value)
        )
    if changed:
        db.execute("UPDATE notes SET updated_at = ? WHERE id = ?", (now_ms(), note_id))
        _index(db, note_id)
        note_down(db, "user", "note_changed", _topic_name(db, before.topic_id), changed)
    return note(db, note_id)


def delete(db: Connection, ids: Sequence[str]) -> int:
    topics: dict[str, int] = defaultdict(int)
    for note_id in ids:
        row = db.execute("DELETE FROM notes WHERE id = ? RETURNING topic_id", (note_id,)).fetchone()
        if row is not None:
            topics[row["topic_id"]] += 1
    for topic_id, count in topics.items():
        note_down(db, "user", "notes_deleted", _topic_name(db, topic_id), [("count", None, str(count))])
    drop_empty(db, topics)
    return sum(topics.values())


def finder(db: Connection, source_id: str) -> Callable[[str], int | None]:
    """Finds the passage of a source in which some words stand, however they are broken into lines."""
    passages = [
        (row["id"], f" {exact(row['text'])} ")
        for row in db.execute("SELECT id, text FROM passages WHERE source_id = ? ORDER BY position", (source_id,))
    ]

    def look(quote: str) -> int | None:
        words = exact(quote)
        return next((passage_id for passage_id, text in passages if f" {words} " in text), None) if words else None

    return look


def reattach(db: Connection, source_id: str) -> None:
    """After a source was read again: finds the words that each note rests on, or marks it as outdated.

    A proposal that nobody has dealt with yet goes with the words that it rests on.
    """
    rows = db.execute(
        "SELECT id, topic_id, quote, status = 'draft' AND NOT edited AS proposal FROM notes "
        "WHERE source_id = ? AND passage_id IS NULL AND quote IS NOT NULL",
        (source_id,),
    ).fetchall()
    if not rows:
        return
    look = finder(db, source_id)
    left = set()
    for row in rows:
        found = look(row["quote"])
        if found is None and row["proposal"]:
            db.execute("DELETE FROM notes WHERE id = ?", (row["id"],))
            left.add(row["topic_id"])
        else:
            db.execute(
                "UPDATE notes SET passage_id = ?, outdated = ? WHERE id = ?", (found, int(found is None), row["id"])
            )
    drop_empty(db, left)


def bare(text: str) -> str:
    """Only the letters and digits, as `simplify` writes them."""
    return "".join(char for char in simplify(text) if char.isalnum())


_BROKEN_WORD = re.compile(r"(?<=[^\W\d_])-[ \t]*\n\s*(?=[^\W\d_])")
_RAISED = re.compile("[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+")
_LOWERED = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
#: Signs that mean the same, however they are typed.
_SIGNS = str.maketrans(
    {
        **dict.fromkeys("·×∙⋅", "*"),
        **dict.fromkeys("÷∕⁄", "/"),
        **dict.fromkeys("−–—‐‑", "-"),
        "≤": "<=",
        "≥": ">=",
        "≠": "!=",
    }
)
#: Marks of a sentence. A point between two digits is not one, and neither is the "!" in "n!" or "a != b".
_MARKS = re.compile(r"""(?<!\d)[.,:]|[.,:](?!\d)|(?<=[^\W\d_]{2})!(?!=)|[;?…"'`«»“”„‘’]""")
_PARTS = re.compile(r"\w+|[^\w\s]")


def exact(text: str) -> str:
    """What a text says, letter by letter. Line breaks, case, quotation marks and full stops do not matter, but the
    signs of a formula do: "U = I · R" is not "U = I / R"."""
    whole = _BROKEN_WORD.sub("", text)
    whole = _RAISED.sub(lambda found: "^" + found[0].translate(_LOWERED), whole)
    simple = _MARKS.sub(" ", simplify(whole.translate(_SIGNS))).replace(".", ",")
    return " ".join(_PARTS.findall(simple))


# What agrees, and what does not


_OPEN = (
    "r.relation = 'conflict' AND NOT r.settled AND a.status != 'paused' AND b.status != 'paused' "
    "AND NOT a.outdated AND NOT b.outdated"
)


def conflicts(db: Connection) -> list[NoteConflict]:
    """Contradictions about which the user has not decided yet."""
    rows = db.execute(
        "SELECT r.* FROM note_relations r JOIN notes a ON a.id = r.a JOIN notes b ON b.id = r.b "  # noqa: S608
        f"WHERE {_OPEN} ORDER BY r.found_at DESC, r.a"
    ).fetchall()
    return [
        NoteConflict(a=note(db, row["a"]), b=note(db, row["b"]), reason=row["reason"], found_at=row["found_at"])
        for row in rows
    ]


def uncompared(db: Connection) -> int:
    """How many statements nobody has compared with the other sources. One source alone cannot contradict anything."""
    several = db.execute("SELECT count(DISTINCT source_id) + coalesce(max(source_id IS NULL), 0) > 1 FROM notes")
    if not several.fetchone()[0]:
        return 0
    query = "SELECT count(*) FROM notes WHERE status != 'paused' AND NOT outdated AND compared = 0"
    return int(db.execute(query).fetchone()[0])


def settle(db: Connection, decision: NoteDecision) -> None:
    a, b = sorted((decision.a, decision.b))
    row = db.execute("SELECT 1 FROM note_relations WHERE a = ? AND b = ?", (a, b)).fetchone()
    if row is None:
        raise missing("conflict")
    wrong = {"a": decision.b, "b": decision.a}.get(decision.keep)
    if wrong is not None:
        db.execute("UPDATE notes SET status = 'paused', updated_at = ? WHERE id = ?", (now_ms(), wrong))
    db.execute("UPDATE note_relations SET settled = 1 WHERE a = ? AND b = ?", (a, b))
    topic = _topic_name(db, note(db, decision.a).topic_id)
    note_down(db, "user", "conflict_settled", topic, [("keep", None, decision.keep)])


def search(db: Connection, query: str, limit: int = 30) -> list[NoteHit]:
    """Notes that contain every word, best matches first."""
    found: dict[str, NoteHit] = {}
    for expression, starts in ways(query):
        for row in db.execute(
            f"{_NOTE} JOIN note_search i ON i.rowid = n.seq WHERE note_search MATCH ? "
            "ORDER BY bm25(note_search) LIMIT ?",
            (expression, limit),
        ):
            hit = NoteHit(note=_note(row), fragments=around(row["text"], starts, whole=True))
            found.setdefault(hit.note.id, hit)
    return list(found.values())[:limit]


# For answers


@dataclass(frozen=True, slots=True)
class FoundNote:
    note: Note
    source: str | None
    strength: float


def find(
    db: Connection, question: Sequence[str], limit: int = 12, *, status: NoteStatus = "approved"
) -> list[FoundNote]:
    """What was learned and approved about a question, best first.

    A draft is nothing that Argus knows. It only shows where in a source the question is dealt with.
    """
    expression = any_of(question)
    everything = db.execute("SELECT count(*) FROM notes").fetchone()[0]
    if expression is None or not everything:
        return []
    rarity = rarity_of(db, "note_search", everything, question)
    whole = sum(rarity(stem) for stem in question)
    found: list[FoundNote] = []
    for row in db.execute(
        "SELECT n.id, n.text, n.quote, t.name AS topic, s.name AS source FROM note_search i "
        "JOIN notes n ON n.seq = i.rowid JOIN topics t ON t.id = n.topic_id "
        "LEFT JOIN sources s ON s.id = n.source_id "
        "WHERE note_search MATCH ? AND n.status = ? AND NOT n.outdated AND coalesce(s.enabled, 1) "
        "ORDER BY bm25(note_search) LIMIT 80",
        (expression, status),
    ).fetchall():
        hits = met(question, frozenset(stems(f"{row['topic']}\n{row['text']}\n{row['quote'] or ''}")))
        strength = sum(like * rarity(stem) * weight(stem) for stem, like in hits.items()) / whole
        if strength >= ENOUGH:
            found.append(FoundNote(note(db, row["id"]), row["source"], strength))
    return sorted(found, key=lambda item: -item.strength)[:limit]


def found_note(db: Connection, note_id: str) -> FoundNote | None:
    row = db.execute(
        "SELECT s.name FROM notes n LEFT JOIN sources s ON s.id = n.source_id "
        "WHERE n.id = ? AND coalesce(s.enabled, 1)",
        (note_id,),
    ).fetchone()
    return FoundNote(note(db, note_id), row["name"], 0.0) if row else None


class Side(NamedTuple):
    """One of the two statements in a conflict."""

    note_id: str
    passage_id: int | None


def open_conflicts(db: Connection) -> list[tuple[Side, Side]]:
    """Contradictions about which the user has not decided yet. There are never many of them."""
    rows = db.execute(
        "SELECT a.id AS a, a.passage_id AS a_passage, b.id AS b, b.passage_id AS b_passage "  # noqa: S608
        f"FROM note_relations r JOIN notes a ON a.id = r.a JOIN notes b ON b.id = r.b WHERE {_OPEN}"
    )
    return [(Side(row["a"], row["a_passage"]), Side(row["b"], row["b_passage"])) for row in rows]


def contradictions(
    conflicts: Iterable[tuple[Side, Side]], passages: Iterable[GivenPassage], learned: Iterable[GivenNote]
) -> list[tuple[int, int]]:
    """The numbers of what an answer was given that cannot both be right."""
    by_passage = {item.passage_id: item.number for item in passages}
    by_note = {item.id: item.number for item in learned}

    def number(side: Side) -> int | None:
        if side.passage_id is not None and side.passage_id in by_passage:
            return by_passage[side.passage_id]
        return by_note.get(side.note_id)

    found: set[tuple[int, int]] = set()
    for one, other in conflicts:
        a, b = number(one), number(other)
        if a is not None and b is not None and a != b:
            found.add((min(a, b), max(a, b)))
    return sorted(found)


def mark_used(db: Connection, answer_id: str, numbered: Mapping[str, int], *, found: bool = False) -> None:
    db.executemany(
        "INSERT INTO message_notes (message_id, note_id, number, found) VALUES (?, ?, ?, ?)",
        [(answer_id, note_id, number, found) for note_id, number in numbered.items()],
    )
