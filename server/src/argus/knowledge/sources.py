"""The library: what there is to learn from. Every function runs inside one transaction of `Database.run`."""

import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from ..common import Connection, new_id, now_ms
from ..errors import AppError, ErrorCode
from ..journal import Change
from ..journal import write as note_down
from ..schemas import (
    Actor,
    CheckResult,
    Gap,
    NoteCount,
    Passage,
    Picture,
    Place,
    ReadingWishes,
    Source,
    SourceChange,
    SourceKind,
    SourceText,
    StudyWishes,
    Task,
    Work,
)
from ..search import simplify
from . import works
from .passages import Piece

MOST = 5000

_SOURCE = """
SELECT s.*, (SELECT count(*) FROM passages p WHERE p.source_id = s.id) AS passages,
       (SELECT count(*) FROM passages p WHERE p.source_id = s.id AND p.studied) AS studied,
       (SELECT count(*) FROM pictures b WHERE b.source_id = s.id) AS pictures,
       (SELECT count(DISTINCT l.message_id) FROM passages p JOIN message_passages l ON l.passage_id = p.id
        WHERE p.source_id = s.id) AS used_count
FROM sources s
"""
_PLACE = ("page", "heading", "path", "line", "start_ms", "end_ms")
#: What is kept of a recording instead of the original.
SOUND = "sound.ogg"
_SUFFIX = {"image/png": ".png", "image/jpeg": ".jpg"}
#: Files that nobody would want to learn from. A repository without them is still complete.
_NO_LOSS = frozenset({"binary", "generated", "foreign"})


@dataclass(frozen=True, slots=True)
class Shown:
    """A picture on its way into the library. Its file is already in the folder of the source."""

    id: str
    media_type: str
    width: int
    height: int
    page: int | None = None
    at_ms: int | None = None
    #: The piece that says what it shows. It has to be one of those that are saved together with the picture.
    says: Piece | None = None


@dataclass(slots=True)
class Film:
    """What a video shows: a picture of each thing."""

    pictures: list[Shown] = field(default_factory=list)
    #: How many more there would be.
    more: int = 0


@dataclass(slots=True)
class Reading:
    """What was read from a source. Fields that are None leave what is known already."""

    pieces: list[Piece]
    pictures: list[Shown] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    kind: SourceKind | None = None
    name: str | None = None
    author: str | None = None
    address: str | None = None
    version: str | None = None
    media_type: str | None = None
    #: What was fetched, if it is kept: the name of the file.
    original: str | None = None
    size: int | None = None
    language: str | None = None
    pages: int | None = None
    duration_ms: int | None = None
    files: int | None = None
    #: How long the text was before it was cut. None: nothing was cut off.
    text_chars: int | None = None
    #: Something that went wrong, although most of it could be read.
    trouble: ErrorCode | None = None


def missing() -> AppError:
    return AppError(404, ErrorCode.NOT_FOUND, "source")


def place(row: sqlite3.Row) -> dict[str, object]:
    return {name: row[name] for name in _PLACE}


# Reading


def count_notes(db: Connection, by: Literal["source_id", "topic_id"]) -> dict[str, NoteCount]:
    """How many statements there are of each source or topic. Each of them is counted once."""
    rows = db.execute(
        f"SELECT {by} AS id, sum(status = 'draft' AND NOT outdated) AS draft, "  # noqa: S608
        "sum(status = 'approved' AND NOT outdated) AS approved, sum(status = 'paused') AS paused, "
        f"sum(status != 'paused' AND outdated) AS outdated FROM notes WHERE {by} IS NOT NULL GROUP BY {by}"
    )
    return {
        row["id"]: NoteCount(
            draft=row["draft"], approved=row["approved"], paused=row["paused"], outdated=row["outdated"]
        )
        for row in rows
    }


def _checks(db: Connection) -> dict[str, CheckResult]:
    """The latest time that Argus answered questions about each source."""
    rows = db.execute(
        "SELECT q.source_id, t.finished_at, "
        "(SELECT count(*) FROM quiz_answers a WHERE a.attempt_id = t.id AND a.verdict = 'right') AS right, "
        "(SELECT count(*) FROM quiz_answers a WHERE a.attempt_id = t.id) AS asked "
        "FROM quiz_attempts t JOIN quizzes q ON q.id = t.quiz_id "
        "WHERE t.taker = 'zehn' AND t.finished_at IS NOT NULL AND q.source_id IS NOT NULL ORDER BY t.finished_at"
    )
    return {
        row["source_id"]: CheckResult(right=row["right"], asked=row["asked"], at=row["finished_at"]) for row in rows
    }


NOTHING_LEARNED = NoteCount(draft=0, approved=0, paused=0, outdated=0)


def _source(row: sqlite3.Row, notes: NoteCount, latest: dict[Task, Work], check: CheckResult | None) -> Source:
    return Source(
        **{
            name: row[name]
            for name in (
                "id",
                "kind",
                "name",
                "author",
                "address",
                "version",
                "media_type",
                "size",
                "language",
                "pages",
                "duration_ms",
                "files",
                "text_chars",
                "kept_chars",
                "passages",
                "studied",
                "pictures",
                "subject_id",
                "created_at",
                "read_at",
                "used_count",
            )
        },
        gaps=[Gap.model_validate(gap) for gap in json.loads(row["gaps"])],
        enabled=bool(row["enabled"]),
        local_only=bool(row["local_only"]),
        original=row["original"] not in (None, SOUND),
        sound=row["original"] == SOUND,
        notes=notes,
        reading=latest["read"],
        study=latest.get("study"),
        check=check,
    )


def _sources(db: Connection, rows: Sequence[sqlite3.Row]) -> list[Source]:
    latest = works.latest(db, [row["id"] for row in rows])
    counts, checks = count_notes(db, "source_id"), _checks(db)
    return [
        _source(
            row,
            counts.get(row["id"], NOTHING_LEARNED),
            latest[row["id"]],
            checks.get(row["id"]),
        )
        for row in rows
    ]


def sources(db: Connection) -> list[Source]:
    """All of them, the newest first."""
    return _sources(db, db.execute(f"{_SOURCE} ORDER BY s.created_at DESC, s.seq DESC").fetchall())


def source(db: Connection, source_id: str) -> Source:
    rows = db.execute(f"{_SOURCE} WHERE s.id = ?", (source_id,)).fetchall()
    if not rows:
        raise missing()
    return _sources(db, rows)[0]


def passage(row: sqlite3.Row) -> Passage:
    return Passage(
        id=row["id"],
        text=row["text"],
        origin=row["origin"],
        times=json.loads(row["times"] or "[]"),
        **place(row),  # type: ignore[arg-type]
    )


def read(db: Connection, source_id: str) -> SourceText:
    return SourceText(
        source=source(db, source_id),
        passages=[
            passage(row)
            for row in db.execute("SELECT * FROM passages WHERE source_id = ? ORDER BY position, id", (source_id,))
        ],
        pictures=[
            Picture(
                **{name: row[name] for name in ("id", "media_type", "width", "height", "page", "at_ms", "passage_id")}
            )
            for row in db.execute("SELECT * FROM pictures WHERE source_id = ? ORDER BY position", (source_id,))
        ],
    )


def originals(db: Connection) -> list[tuple[str, str, str]]:
    """Id, name, and the file that is kept, for each source that has one."""
    return [
        (row["id"], row["name"], row["original"])
        for row in db.execute("SELECT id, name, original FROM sources WHERE original IS NOT NULL ORDER BY seq")
    ]


def original(db: Connection, source_id: str) -> str | None:
    """What the file is called that it came from, if it is kept."""
    row = db.execute("SELECT original FROM sources WHERE id = ?", (source_id,)).fetchone()
    if row is None:
        raise missing()
    return str(row["original"]) if row["original"] else None


def files_of(db: Connection, source_id: str) -> set[str]:
    """The names of the files that belong to a source now."""
    names = {original(db, source_id) or "", SOUND}
    for row in db.execute("SELECT id, media_type FROM pictures WHERE source_id = ?", (source_id,)):
        names.add(picture_file(row["id"], row["media_type"]))
    return names - {""}


def picture_name(db: Connection, source_id: str, picture_id: str) -> tuple[str, str]:
    """The file of a picture, and its kind."""
    row = db.execute(
        "SELECT media_type FROM pictures WHERE id = ? AND source_id = ?", (picture_id, source_id)
    ).fetchone()
    if row is None:
        raise AppError(404, ErrorCode.NOT_FOUND, "picture")
    return picture_file(picture_id, row["media_type"]), row["media_type"]


def picture_file(picture_id: str, media_type: str) -> str:
    return picture_id + _SUFFIX.get(media_type, "")


def film(db: Connection, source_id: str) -> Film:
    """The pictures that were taken from a video when it was read."""
    row = db.execute("SELECT gaps FROM sources WHERE id = ?", (source_id,)).fetchone()
    gaps = json.loads(row["gaps"]) if row else []
    return Film(
        pictures=[
            Shown(shown["id"], shown["media_type"], shown["width"], shown["height"], at_ms=shown["at_ms"])
            for shown in db.execute(
                "SELECT * FROM pictures WHERE source_id = ? AND at_ms IS NOT NULL ORDER BY position", (source_id,)
            )
        ],
        more=sum(gap["count"] for gap in gaps if (gap["what"], gap["why"]) == ("picture", "too_many")),
    )


def place_of_passage(db: Connection, passage_id: int | None) -> tuple[str, Place] | None:
    """The source of a passage, and where in it."""
    row = db.execute("SELECT * FROM passages WHERE id = ?", (passage_id,)).fetchone()
    return (row["source_id"], Place(**place(row))) if row else None  # type: ignore[arg-type]


@dataclass(frozen=True, slots=True)
class About:
    #: There are parts that could not be read.
    partly: bool


def readable(db: Connection, *, private: bool) -> dict[str, About]:
    """The sources that answers may use, by their id. `private` includes those for this computer only."""
    found = {}
    for row in db.execute(
        "SELECT id, gaps, kept_chars, text_chars FROM sources WHERE enabled AND (NOT local_only OR ?)", (private,)
    ):
        lost = row["gaps"] != "[]" and any(gap["why"] not in _NO_LOSS for gap in json.loads(row["gaps"]))
        found[row["id"]] = About(partly=lost or row["kept_chars"] < row["text_chars"])
    return found


def unread(db: Connection, *, private: bool) -> list[str]:
    """Names of sources of which nothing is known, because they were not read yet or could not be."""
    rows = db.execute(
        "SELECT name FROM sources WHERE read_at IS NULL AND (NOT local_only OR ?) ORDER BY seq DESC LIMIT 200",
        (private,),
    )
    return [row["name"] for row in rows]


# Adding


def refuse_known(db: Connection, digest: str, *, besides: str | None = None) -> None:
    """The same file, or the same address, is not read twice. The error tells which source it is."""
    row = db.execute("SELECT id FROM sources WHERE digest = ?", (digest,)).fetchone()
    if row is not None and row["id"] != besides:
        raise AppError(409, ErrorCode.SOURCE_KNOWN, row["id"])
    if besides is None and db.execute("SELECT count(*) FROM sources").fetchone()[0] >= MOST:
        raise AppError(409, ErrorCode.TOO_MANY, f"{MOST} sources")


def begin(
    db: Connection,
    kind: SourceKind,
    name: str,
    digest: str,
    wishes: ReadingWishes,
    *,
    source_id: str | None = None,
    size: int = 0,
    media_type: str = "",
    address: str | None = None,
    original: str | None = None,
    actor: Actor = "user",
) -> Source:
    """Something new, which still has to be read."""
    refuse_known(db, digest)
    source_id = source_id or new_id()
    db.execute(
        "INSERT INTO sources (id, kind, name, media_type, size, text_chars, kept_chars, digest, local_only, "
        "created_at, address, original) VALUES (?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?)",
        (source_id, kind, name, media_type, size, digest, int(wishes.local_only), now_ms(), address, original),
    )
    # An explanation comes together with its wishes. Its text does not belong in the list of work.
    only = wishes.model_dump(include=set(ReadingWishes.model_fields))
    works.ask(db, source_id, "read", ReadingWishes.model_validate(only))
    note_down(db, actor, "source_added", name)
    return source(db, source_id)


def set_original(
    db: Connection, source_id: str, digest: str, original: str, *, size: int, kind: SourceKind | None = None
) -> None:
    """Another version of the same thing. It takes the place of the former one as soon as it has been read."""
    refuse_known(db, digest, besides=source_id)
    changed = db.execute(
        "UPDATE sources SET digest = ?, original = ?, size = ?, kind = coalesce(?, kind) WHERE id = ?",
        (digest, original, size, kind, source_id),
    )
    if changed.rowcount == 0:
        raise missing()


def note_recording(db: Connection, source_id: str, original: str, size: int, name: str) -> None:
    """What an address led to turned out to be a sound or a video."""
    db.execute(
        "UPDATE sources SET kind = 'audio', original = ?, size = ?, name = ? WHERE id = ?",
        (original, size, name, source_id),
    )


def ask_to_read(db: Connection, source_id: str, wishes: ReadingWishes | None = None) -> Source:
    """Read it again. Without other wishes, in the same way as the last time."""
    known = source(db, source_id)
    if known.reading.state in ("waiting", "running"):
        return known
    works.ask(db, source_id, "read", wishes or works.wishes(db, source_id, "read", ReadingWishes))
    return source(db, source_id)


def ask_to_study(db: Connection, source_id: str, wishes: StudyWishes) -> Source:
    known = source(db, source_id)
    if known.read_at is None:
        raise AppError(409, ErrorCode.INVALID, "it has not been read")
    if known.study and known.study.state in ("waiting", "running"):
        return known
    if wishes.all:
        # Drafts are suggested anew. What the user has decided about stays.
        db.execute("UPDATE passages SET studied = 0 WHERE source_id = ?", (source_id,))
        db.execute("DELETE FROM notes WHERE source_id = ? AND status = 'draft' AND NOT edited", (source_id,))
    works.ask(db, source_id, "study", wishes)
    return source(db, source_id)


_KEPT_FIELDS = (
    "kind",
    "name",
    "author",
    "address",
    "version",
    "media_type",
    "original",
    "size",
    "language",
    "pages",
    "duration_ms",
    "files",
)


def index_text(piece: Piece | Passage) -> str:
    """What is written into the index for searching."""
    text = f"{piece.heading or ''}\n{piece.path or ''}\n{piece.text}"
    # The parts of a name such as "readUserFile" are words too.
    parts = re.findall(r"\b[a-z]+(?:[A-Z][a-z0-9]+)+\b|\b(?:[A-Z][a-z0-9]+){2,}\b", text) if piece.path else []
    return simplify(f"{text}\n{' '.join(re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', part) for part in parts)}")


def fill(db: Connection, source_id: str, found: Reading) -> None:
    """Saves what was read. A passage that is still the same keeps its id, and so everything that refers to it."""
    row = db.execute("SELECT read_at, name FROM sources WHERE id = ?", (source_id,)).fetchone()
    if row is None:
        raise missing()
    again = row["read_at"] is not None
    former: dict[str, list[int]] = defaultdict(list)
    for known in db.execute("SELECT id, text FROM passages WHERE source_id = ? ORDER BY position", (source_id,)):
        former[known["text"]].append(known["id"])
    ids: list[int] = []
    added = 0
    for position, piece in enumerate(found.pieces):
        values = (
            position,
            piece.page,
            piece.heading,
            piece.path,
            piece.line,
            piece.start_ms,
            piece.end_ms,
            json.dumps(piece.times) if piece.times else None,
            piece.origin,
        )
        same = former.get(piece.text)
        if same:
            passage_id = same.pop(0)
            db.execute(
                "UPDATE passages SET position = ?, page = ?, heading = ?, path = ?, line = ?, start_ms = ?, "
                "end_ms = ?, times = ?, origin = ? WHERE id = ?",
                (*values, passage_id),
            )
            db.execute("DELETE FROM passage_search WHERE rowid = ?", (passage_id,))
        else:
            made = db.execute(
                "INSERT INTO passages (position, page, heading, path, line, start_ms, end_ms, times, origin, "
                "source_id, text) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, source_id, piece.text),
            )
            passage_id = int(made.lastrowid or 0)
            added += 1
        db.execute("INSERT INTO passage_search (rowid, text) VALUES (?, ?)", (passage_id, index_text(piece)))
        ids.append(passage_id)
    by_piece = {id(piece): passage_id for piece, passage_id in zip(found.pieces, ids, strict=True)}
    gone = [(passage_id,) for left in former.values() for passage_id in left]
    db.executemany("DELETE FROM passages WHERE id = ?", gone)
    db.execute("DELETE FROM pictures WHERE source_id = ?", (source_id,))
    db.executemany(
        "INSERT INTO pictures (id, source_id, position, media_type, width, height, page, at_ms, passage_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                shown.id,
                source_id,
                position,
                shown.media_type,
                shown.width,
                shown.height,
                shown.page,
                shown.at_ms,
                by_piece.get(id(shown.says)),
            )
            for position, shown in enumerate(found.pictures)
        ],
    )
    kept = sum(len(piece.text) for piece in found.pieces)
    changes = {name: getattr(found, name) for name in _KEPT_FIELDS if getattr(found, name) is not None}
    if again:
        changes.pop("name", None)  # The user may have given it another one.
    changes |= {
        "text_chars": found.text_chars or kept,
        "kept_chars": kept,
        "gaps": json.dumps([gap.model_dump() for gap in found.gaps], ensure_ascii=False),
        "read_at": now_ms(),
    }
    names = ", ".join(f"{name} = ?" for name in changes)
    db.execute(f"UPDATE sources SET {names} WHERE id = ?", (*changes.values(), source_id))  # noqa: S608
    if again and (gone or added):
        note_down(db, "zehn", "source_updated", found.name or row["name"])


# Changing


def change(db: Connection, source_id: str, wanted: SourceChange) -> Source:
    before = source(db, source_id)
    changed: list[Change] = []
    for name in ("name", "enabled", "local_only"):
        value, old = getattr(wanted, name), getattr(before, name)
        if value is not None and value != old:
            db.execute(f"UPDATE sources SET {name} = ? WHERE id = ?", (value, source_id))  # noqa: S608
            changed.append((name, str(old), str(value)) if name == "name" else (name, *_words(old, value)))
    if "subject_id" in wanted.model_fields_set and wanted.subject_id != before.subject_id:
        if wanted.subject_id is not None and not _subject_name(db, wanted.subject_id):
            raise AppError(404, ErrorCode.NOT_FOUND, "subject")
        db.execute("UPDATE sources SET subject_id = ? WHERE id = ?", (wanted.subject_id, source_id))
        names = _subject_name(db, before.subject_id), _subject_name(db, wanted.subject_id)
        changed.append(("subject", *names))
    if changed:
        note_down(db, "user", "source_changed", before.name, changed)
    return source(db, source_id)


def _subject_name(db: Connection, subject_id: str | None) -> str | None:
    row = db.execute("SELECT name FROM subjects WHERE id = ?", (subject_id,)).fetchone()
    return row["name"] if row else None


def _words(old: bool, new: bool) -> tuple[str, str]:
    return str(old).lower(), str(new).lower()


def delete(db: Connection, source_id: str) -> None:
    """With everything that was learned from it."""
    row = db.execute("DELETE FROM sources WHERE id = ? RETURNING name", (source_id,)).fetchone()
    if row is None:
        raise missing()
    note_down(db, "user", "source_deleted", row["name"])


def mark_used(db: Connection, answer_id: str, numbered: Sequence[tuple[int, int]], *, found: bool = False) -> None:
    """Pairs of passage and the number it has in the conversation. `found`: the assistant has looked them up."""
    db.executemany(
        "INSERT INTO message_passages (message_id, passage_id, number, found) VALUES (?, ?, ?, ?)",
        [(answer_id, passage_id, number, found) for passage_id, number in numbered],
    )
