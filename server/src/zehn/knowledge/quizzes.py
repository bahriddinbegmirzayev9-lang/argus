"""Quizzes and what was answered to them. Every function runs inside one transaction of `Database.run`."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from ..common import Connection, new_id, now_ms
from ..errors import AppError, ErrorCode
from ..schemas import (
    CheckResult,
    OwnLanguage,
    Quiz,
    QuizAnswer,
    QuizAttempt,
    QuizItem,
    QuizKind,
    QuizSummary,
    Verdict,
)
from . import notes
from .sources import place_of_passage

MOST = 1000

_QUIZ = """
SELECT q.*, (SELECT count(*) FROM quiz_items i WHERE i.quiz_id = q.id) AS items FROM quizzes q
"""


@dataclass(frozen=True, slots=True)
class NewItem:
    kind: QuizKind
    question: str
    answer: str
    passage_id: int
    #: The words of the source that contain the answer.
    quote: str
    options: tuple[str, ...] = ()
    criteria: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Item:
    """A question with everything that is hidden from whoever answers it."""

    id: str
    quiz_id: str
    language: OwnLanguage
    kind: QuizKind
    question: str
    answer: str
    options: tuple[str, ...]
    criteria: tuple[str, ...]
    quote: str
    passage_id: int | None


def missing(what: str = "quiz") -> AppError:
    return AppError(404, ErrorCode.NOT_FOUND, what)


# Reading


def _results(db: Connection, quiz_id: str) -> dict[str, CheckResult]:
    """The latest finished attempt of each taker."""
    rows = db.execute(
        "SELECT t.taker, t.finished_at, (SELECT count(*) FROM quiz_answers a WHERE a.attempt_id = t.id) AS asked, "
        "(SELECT count(*) FROM quiz_answers a WHERE a.attempt_id = t.id AND a.verdict = 'right') AS right "
        "FROM quiz_attempts t WHERE t.quiz_id = ? AND t.finished_at IS NOT NULL ORDER BY t.finished_at",
        (quiz_id,),
    )
    return {row["taker"]: CheckResult(right=row["right"], asked=row["asked"], at=row["finished_at"]) for row in rows}


def _summary(db: Connection, row: sqlite3.Row) -> QuizSummary:
    results = _results(db, row["id"])
    return QuizSummary(
        id=row["id"],
        name=row["name"],
        source_id=row["source_id"],
        topic_id=row["topic_id"],
        language=row["language"],
        model=row["model"],
        items=row["items"],
        created_at=row["created_at"],
        user=results.get("user"),
        zehn=results.get("zehn"),
    )


def quizzes(db: Connection, *, source_id: str | None = None, topic_id: str | None = None) -> list[QuizSummary]:
    """The newest first."""
    rows = db.execute(
        f"{_QUIZ} WHERE (? IS NULL OR q.source_id = ?) AND (? IS NULL OR q.topic_id = ?) ORDER BY q.seq DESC",
        (source_id, source_id, topic_id, topic_id),
    ).fetchall()
    return [_summary(db, row) for row in rows]


def _attempts(db: Connection, quiz_id: str) -> list[QuizAttempt]:
    """The latest of each taker."""
    latest: dict[str, sqlite3.Row] = {}
    for row in db.execute("SELECT * FROM quiz_attempts WHERE quiz_id = ? ORDER BY started_at, rowid", (quiz_id,)):
        latest[row["taker"]] = row
    return [
        QuizAttempt(
            id=row["id"],
            taker=row["taker"],
            model=row["model"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            answers=[
                _answer(one)
                for one in db.execute(
                    "SELECT a.* FROM quiz_answers a JOIN quiz_items i ON i.id = a.item_id WHERE a.attempt_id = ? "
                    "ORDER BY i.position",
                    (row["id"],),
                )
            ],
        )
        for row in latest.values()
    ]


def _answer(row: sqlite3.Row) -> QuizAnswer:
    return QuizAnswer(
        item_id=row["item_id"],
        answer=row["answer"],
        verdict=row["verdict"],
        remark=row["remark"],
        met=json.loads(row["met"]),
        found=None if row["found"] is None else bool(row["found"]),
    )


def _shown(db: Connection, row: sqlite3.Row, *, open_: bool) -> QuizItem:
    """`open_` shows what is hidden until the question has been answered."""
    found = place_of_passage(db, row["passage_id"]) if open_ else None
    return QuizItem(
        id=row["id"],
        kind=row["kind"],
        question=row["question"],
        options=json.loads(row["options"]),
        answer=row["answer"] if open_ else None,
        criteria=json.loads(row["criteria"]) if open_ else None,
        quote=row["quote"] if open_ else None,
        source_id=found[0] if found else None,
        place=found[1] if found else None,
        passage_id=row["passage_id"] if open_ else None,
    )


def quiz(db: Connection, quiz_id: str) -> Quiz:
    row = db.execute(f"{_QUIZ} WHERE q.id = ?", (quiz_id,)).fetchone()
    if row is None:
        raise missing()
    attempts = _attempts(db, quiz_id)
    answered = {one.item_id for attempt in attempts if attempt.taker == "user" for one in attempt.answers}
    return Quiz(
        **dict(_summary(db, row)),
        questions=[
            _shown(db, item, open_=item["id"] in answered)
            for item in db.execute("SELECT * FROM quiz_items WHERE quiz_id = ? ORDER BY position", (quiz_id,))
        ],
        attempts=attempts,
    )


def _item(row: sqlite3.Row) -> Item:
    return Item(
        id=row["id"],
        quiz_id=row["quiz_id"],
        language=row["language"],
        kind=row["kind"],
        question=row["question"],
        answer=row["answer"],
        options=tuple(json.loads(row["options"])),
        criteria=tuple(json.loads(row["criteria"])),
        quote=row["quote"],
        passage_id=row["passage_id"],
    )


_ITEM = "SELECT i.*, q.language FROM quiz_items i JOIN quizzes q ON q.id = i.quiz_id"


def items(db: Connection, quiz_id: str) -> list[Item]:
    return [_item(row) for row in db.execute(f"{_ITEM} WHERE i.quiz_id = ? ORDER BY i.position", (quiz_id,))]


def item(db: Connection, quiz_id: str, item_id: str) -> Item:
    row = db.execute(f"{_ITEM} WHERE i.quiz_id = ? AND i.id = ?", (quiz_id, item_id)).fetchone()
    if row is None:
        raise missing("question")
    return _item(row)


def is_private(db: Connection, quiz_id: str) -> bool:
    """Whether a question is about something that only models on this computer may read."""
    row = db.execute(
        "SELECT q.local_only OR coalesce(s.local_only, 0) OR EXISTS "
        "(SELECT 1 FROM quiz_items i JOIN passages p ON p.id = i.passage_id "
        " JOIN sources o ON o.id = p.source_id WHERE i.quiz_id = q.id AND o.local_only) "
        "FROM quizzes q LEFT JOIN sources s ON s.id = q.source_id WHERE q.id = ?",
        (quiz_id,),
    ).fetchone()
    if row is None:
        raise missing()
    return bool(row[0])


def questions_about(db: Connection, source_id: str | None, topic_id: str | None) -> list[str]:
    """What was asked about the same before, the oldest first."""
    rows = db.execute(
        "SELECT i.question FROM quiz_items i JOIN quizzes q ON q.id = i.quiz_id "
        "WHERE q.source_id IS ? AND q.topic_id IS ? ORDER BY q.seq, i.position",
        (source_id, topic_id),
    )
    return [row["question"] for row in rows]


def reattach(db: Connection, source_id: str) -> None:
    """After a source was read again: finds the words that each question rests on, if they are still there."""
    rows = db.execute(
        "SELECT i.id, i.quote FROM quiz_items i JOIN quizzes q ON q.id = i.quiz_id "
        "WHERE q.source_id = ? AND i.passage_id IS NULL",
        (source_id,),
    ).fetchall()
    if rows:
        look = notes.finder(db, source_id)
        for row in rows:
            db.execute("UPDATE quiz_items SET passage_id = ? WHERE id = ?", (look(row["quote"]), row["id"]))


def everything(db: Connection) -> list[dict[str, object]]:
    """For the export: all questions with their answers, and the latest attempts."""
    return [
        {
            "quiz": summary,
            "questions": [
                _shown(db, row, open_=True)
                for row in db.execute("SELECT * FROM quiz_items WHERE quiz_id = ? ORDER BY position", (summary.id,))
            ],
            "attempts": _attempts(db, summary.id),
        }
        for summary in quizzes(db)
    ]


# Writing


def add(
    db: Connection,
    name: str,
    questions: Sequence[NewItem],
    *,
    source_id: str | None,
    topic_id: str | None,
    language: OwnLanguage,
    model: str,
    local_only: bool,
) -> Quiz:
    if db.execute("SELECT count(*) FROM quizzes").fetchone()[0] >= MOST:
        raise AppError(409, ErrorCode.TOO_MANY, f"{MOST} quizzes")
    quiz_id = new_id()
    db.execute(
        "INSERT INTO quizzes (id, name, source_id, topic_id, language, model, local_only, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (quiz_id, name, source_id, topic_id, language, model, int(local_only), now_ms()),
    )
    db.executemany(
        "INSERT INTO quiz_items (id, quiz_id, position, kind, question, options, answer, criteria, quote, "
        "passage_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                new_id(),
                quiz_id,
                position,
                one.kind,
                one.question,
                json.dumps(one.options, ensure_ascii=False),
                one.answer,
                json.dumps(one.criteria, ensure_ascii=False),
                one.quote,
                one.passage_id,
            )
            for position, one in enumerate(questions)
        ],
    )
    return quiz(db, quiz_id)


def delete(db: Connection, quiz_id: str) -> None:
    if db.execute("DELETE FROM quizzes WHERE id = ?", (quiz_id,)).rowcount == 0:
        raise missing()


def begin(db: Connection, quiz_id: str, taker: str, model: str | None) -> str:
    """A new attempt. One of the same taker that was not finished is forgotten."""
    if not db.execute("SELECT 1 FROM quizzes WHERE id = ?", (quiz_id,)).fetchone():
        raise missing()
    db.execute("DELETE FROM quiz_attempts WHERE quiz_id = ? AND taker = ? AND finished_at IS NULL", (quiz_id, taker))
    attempt_id = new_id()
    db.execute(
        "INSERT INTO quiz_attempts (id, quiz_id, taker, model, started_at) VALUES (?, ?, ?, ?, ?)",
        (attempt_id, quiz_id, taker, model, now_ms()),
    )
    return attempt_id


def attempt_of_user(db: Connection, quiz_id: str) -> str:
    """The attempt that is under way. The first answer begins one."""
    row = db.execute(
        "SELECT id FROM quiz_attempts WHERE quiz_id = ? AND taker = 'user' AND finished_at IS NULL", (quiz_id,)
    ).fetchone()
    return str(row["id"]) if row else begin(db, quiz_id, "user", None)


def record(
    db: Connection,
    attempt_id: str,
    item_id: str,
    answer: str,
    verdict: Verdict,
    remark: str = "",
    met: Sequence[bool] = (),
    *,
    found: bool | None = None,
) -> bool:
    """Writes down one answer. Returns whether it was the last one. An answer cannot be changed afterwards."""
    try:
        db.execute(
            "INSERT INTO quiz_answers (attempt_id, item_id, answer, verdict, remark, met, found, at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                attempt_id,
                item_id,
                answer,
                verdict,
                remark,
                json.dumps(list(met)),
                None if found is None else int(found),
                now_ms(),
            ),
        )
    except sqlite3.IntegrityError:
        raise AppError(409, ErrorCode.CHANGED, "it was answered already") from None
    left = db.execute(
        "SELECT count(*) FROM quiz_items i JOIN quiz_attempts t ON t.quiz_id = i.quiz_id WHERE t.id = ? "
        "AND NOT EXISTS (SELECT 1 FROM quiz_answers a WHERE a.attempt_id = t.id AND a.item_id = i.id)",
        (attempt_id,),
    ).fetchone()[0]
    if left == 0:
        db.execute("UPDATE quiz_attempts SET finished_at = ? WHERE id = ?", (now_ms(), attempt_id))
    return bool(left == 0)


def answer_and_question(db: Connection, attempt_id: str, item_id: str) -> tuple[QuizAnswer, QuizItem]:
    """What was answered, and the question with everything that was hidden before."""
    answer = db.execute(
        "SELECT * FROM quiz_answers WHERE attempt_id = ? AND item_id = ?", (attempt_id, item_id)
    ).fetchone()
    question = db.execute("SELECT * FROM quiz_items WHERE id = ?", (item_id,)).fetchone()
    return _answer(answer), _shown(db, question, open_=True)
