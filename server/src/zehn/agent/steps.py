"""The steps of answers in the database: what models asked for, whether it was allowed, and what came of it."""

import json
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from ..common import Connection, new_id, now_ms, shorten
from ..errors import AppError, ErrorCode
from ..schemas import (
    AgentTask,
    ConversationLink,
    PastStep,
    PlanItem,
    Step,
    StepDetails,
    StepPage,
    StepStatus,
    TaskPage,
    ToolName,
    Touched,
)
from .keeping import Undo, can_be_undone

PAGE = 50
LONGEST_ABOUT = 300
#: They say what the assistant intends, not what it does.
_SILENT = ("plan", "said")
TOOLS: frozenset[str] = frozenset(ToolName.__value__.__args__)


def interface_length(text: str) -> int:
    """How many characters a text has for the interface, where some characters, such as emoji, count twice."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


@dataclass(frozen=True, slots=True)
class Asked:
    """A call, as the model made it."""

    turn: int
    text_at: int
    reasoning_at: int
    call_id: str
    #: As the model wrote them.
    name: str
    arguments: str


def add(db: Connection, message_id: str, asked: Asked, *, about: str, effect: str, status: StepStatus) -> str:
    step_id = new_id()
    db.execute(
        "INSERT INTO steps (id, message_id, turn, text_at, reasoning_at, call_id, tool, arguments, about, effect, "
        "status, began_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            step_id,
            message_id,
            asked.turn,
            asked.text_at,
            asked.reasoning_at,
            asked.call_id,
            asked.name,
            asked.arguments,
            shorten(about, LONGEST_ABOUT),
            effect,
            status,
            now_ms(),
        ),
    )
    return step_id


def add_said(db: Connection, message_id: str, step: Step, turn: int, text_at: int, reasoning_at: int) -> None:
    """Words that the user has added while the answer is being written. `step.about` has all of them."""
    db.execute(
        "INSERT INTO steps (id, message_id, turn, text_at, reasoning_at, call_id, tool, arguments, about, effect, "
        "status, result, began_at) VALUES (?, ?, ?, ?, ?, '', 'said', '{}', ?, 'none', 'waiting', ?, ?)",
        (step.id, message_id, turn, text_at, reasoning_at, step.about, step.about, step.began_at),
    )


def hand_over(db: Connection, step_id: str, turn: int, text_at: int, reasoning_at: int) -> Step:
    """The model reads them now, after everything that it was told before."""
    db.execute(
        "UPDATE steps SET seq = (SELECT max(seq) + 1 FROM steps), turn = ?, text_at = ?, reasoning_at = ?, "
        "status = 'done', ended_at = ? WHERE id = ?",
        (turn, text_at, reasoning_at, now_ms(), step_id),
    )
    return step(db, step_id)


def change(db: Connection, step_id: str, /, **values: object) -> Step:
    """Changes some fields, and returns the step as it is now. Lists are saved as JSON."""
    fields = {
        name: json.dumps([_plain(item) for item in value], ensure_ascii=False)
        if isinstance(value, (list, tuple))
        else value
        for name, value in values.items()
    }
    # The names are written in this program, never taken from outside.
    db.execute(
        f"UPDATE steps SET {', '.join(f'{name} = ?' for name in fields)} WHERE id = ?",  # noqa: S608
        (*fields.values(), step_id),
    )
    return step(db, step_id)


def _plain(item: object) -> object:
    return item.model_dump() if isinstance(item, Touched) else item


def _step(row: sqlite3.Row, at: int, undo: Undo | None) -> Step:
    name = row["tool"]
    return Step(
        id=row["id"],
        tool=name if name in TOOLS or name == "said" else None,
        status=row["status"],
        effect=row["effect"],
        about=row["about"] if name in TOOLS or name == "said" else name[:80],
        at=at,
        reasons=json.loads(row["reasons"]),
        decision=row["decision"],
        touched=[Touched.model_validate(item) for item in json.loads(row["touched"])],
        checked=None if row["checked"] is None else bool(row["checked"]),
        error=row["error"],
        undo=undo,
        preview=None,
        began_at=row["began_at"],
        ended_at=row["ended_at"],
    )


def step(db: Connection, step_id: str) -> Step:
    row = db.execute(
        "SELECT s.*, substr(m.content, 1, s.text_at) AS before FROM steps s JOIN messages m ON m.id = s.message_id "
        "WHERE s.id = ?",
        (step_id,),
    ).fetchone()
    if row is None:
        raise AppError(404, ErrorCode.NOT_FOUND, "step")
    return _step(row, interface_length(row["before"]), can_be_undone(db, [step_id]).get(step_id))


@dataclass(frozen=True, slots=True)
class Done:
    """What an answer did besides writing."""

    plan: list[PlanItem]
    steps: list[Step]


def _rows(db: Connection, message_ids: Sequence[str]) -> Iterable[sqlite3.Row]:
    for start in range(0, len(message_ids), 500):
        part = message_ids[start : start + 500]
        yield from db.execute(
            f"SELECT * FROM steps WHERE message_id IN ({','.join('?' * len(part))}) ORDER BY seq",  # noqa: S608
            part,
        )


def of_answers(db: Connection, contents: Mapping[str, str]) -> dict[str, Done]:
    """The plan and the steps of answers, by their ids. `contents` are their texts."""
    rows: dict[str, list[sqlite3.Row]] = {}
    for row in _rows(db, list(contents)):
        rows.setdefault(row["message_id"], []).append(row)
    undo = can_be_undone(db, [row["id"] for found in rows.values() for row in found])
    done = {}
    for message_id, found in rows.items():
        places = {at: interface_length(contents[message_id][:at]) for at in {row["text_at"] for row in found}}
        done[message_id] = Done(
            plan=_plan(found),
            steps=[_step(row, places[row["text_at"]], undo.get(row["id"])) for row in found if row["tool"] != "plan"],
        )
    return done


def _plan(rows: Iterable[sqlite3.Row]) -> list[PlanItem]:
    """The plan as the model wrote it last."""
    latest = [row for row in rows if row["tool"] == "plan" and row["status"] == "done"]
    return read_plan(latest[-1]["arguments"]) if latest else []


def plan_of(db: Connection, message_id: str) -> list[PlanItem]:
    return _plan(_rows(db, [message_id]))


def read_plan(arguments: str) -> list[PlanItem]:
    return [PlanItem(text=item["text"], state=item["state"]) for item in json.loads(arguments)["steps"]]


@dataclass(frozen=True, slots=True)
class Told:
    """A step as models read it in later requests."""

    turn: int
    text_at: int
    reasoning_at: int
    call_id: str
    tool: str
    arguments: str
    result: str


_WITHHELD = "[Only models on this computer may read what this was about and what came of it.]"


def any_private(db: Connection, message_ids: Sequence[str]) -> bool:
    return any(row["private"] for row in _rows(db, message_ids))


def for_models(db: Connection, message_ids: Sequence[str], *, local: bool) -> dict[str, list[Told]]:
    """All of them, by the ids of the answers. What was taken back since is said with it.

    `local`: whether the model runs on this computer. Others are not told what private steps were about.
    """
    found: dict[str, list[Told]] = {}
    rows = list(_rows(db, message_ids))
    undone = {name for name, undo in can_be_undone(db, [row["id"] for row in rows]).items() if undo == "done"}
    for row in rows:
        result = row["result"] or f"[This step was not finished: {row['status']}]"
        withheld = row["private"] and not local
        found.setdefault(row["message_id"], []).append(
            Told(
                row["turn"],
                row["text_at"],
                row["reasoning_at"],
                row["call_id"],
                row["tool"],
                "{}" if withheld else row["arguments"],
                (_WITHHELD if withheld else result)
                + ("\n[Since then, the user has taken this back.]" if row["id"] in undone else ""),
            )
        )
    return found


def close(db: Connection, message_id: str) -> None:
    """When an answer ends, nothing of it can still go on."""
    db.execute(
        "UPDATE steps SET status = 'stopped', ended_at = ? WHERE message_id = ? "
        "AND status IN ('waiting', 'asking', 'running')",
        (now_ms(), message_id),
    )


def recover(db: Connection) -> None:
    """The same for all of them, after the server was stopped."""
    db.execute(
        "UPDATE steps SET status = 'stopped', ended_at = ? WHERE status IN ('waiting', 'asking', 'running')",
        (now_ms(),),
    )


# For the history


_PAST = """
SELECT s.*, m.conversation_id, m.provider, m.model, c.title FROM steps s
JOIN messages m ON m.id = s.message_id JOIN conversations c ON c.id = m.conversation_id
"""


def page(
    db: Connection, after: int | None, *, effects: bool, limit: int = PAGE, skill_id: str | None = None
) -> StepPage:
    """What was done, newest first. With `effects` only what left something behind or went out of this computer."""
    where = "s.tool NOT IN ('plan', 'said') AND (? IS NULL OR s.seq < ?)"
    if effects:
        where += " AND s.effect NOT IN ('none', 'look')"
    of_skill = "(? IS NULL OR s.skill_id = ?)"
    rows = db.execute(
        f"{_PAST} WHERE {where} AND {of_skill} ORDER BY s.seq DESC LIMIT ?",
        (after, after, skill_id, skill_id, limit + 1),
    ).fetchall()
    kept = rows[:limit]
    undo = can_be_undone(db, [row["id"] for row in kept])
    return StepPage(
        steps=[
            PastStep(
                step=_step(row, row["text_at"], undo.get(row["id"])),
                conversation=ConversationLink(id=row["conversation_id"], title=row["title"]),
            )
            for row in kept
        ],
        next=str(kept[-1]["seq"]) if len(rows) > limit else None,
    )


def details(db: Connection, step_id: str) -> StepDetails:
    row = db.execute(f"{_PAST} WHERE s.id = ?", (step_id,)).fetchone()
    if row is None:
        raise AppError(404, ErrorCode.NOT_FOUND, "step")
    return _details(row, step(db, step_id))


def _details(row: sqlite3.Row, step: Step) -> StepDetails:
    return StepDetails(
        step=step,
        conversation=ConversationLink(id=row["conversation_id"], title=row["title"]),
        model=f"{row['provider']}/{row['model']}",
        arguments=_pretty(row["arguments"]),
        result=row["result"],
    )


def in_full(db: Connection, after: int, limit: int = 100) -> tuple[list[StepDetails], int]:
    """All steps, oldest first, a part at a time. With the number to go on after."""
    rows = db.execute(f"{_PAST} WHERE s.seq > ? ORDER BY s.seq LIMIT ?", (after, limit)).fetchall()
    undo = can_be_undone(db, [row["id"] for row in rows])
    found = [_details(row, _step(row, row["text_at"], undo.get(row["id"]))) for row in rows]
    return found, rows[-1]["seq"] if rows else after


def words_in(db: Connection, message_id: str) -> tuple[str, str]:
    """What the user has added while an answer was worked on, and what the model has asked tools for."""
    rows = db.execute("SELECT tool, about, arguments FROM steps WHERE message_id = ?", (message_id,)).fetchall()
    said = [row["about"] for row in rows if row["tool"] == "said"]
    asked = [_pretty(row["arguments"]) for row in rows if row["tool"] != "said"]
    return "\n".join(said), "\n".join(asked)


def _pretty(arguments: str) -> str:
    try:
        return json.dumps(json.loads(arguments), ensure_ascii=False, indent=2)
    except ValueError:
        return arguments


# As tasks


def tasks(db: Connection, after: int | None, limit: int = 20) -> TaskPage:
    """Answers with a plan, with several steps, or with one that did something. Newest first."""
    rows = db.execute(
        """
        SELECT m.*, c.title, q.content AS question FROM messages m
        JOIN conversations c ON c.id = m.conversation_id JOIN messages q ON q.id = m.parent_id
        WHERE (? IS NULL OR m.seq < ?) AND m.id IN (
          SELECT message_id FROM steps WHERE tool != 'said' GROUP BY message_id
          HAVING count(*) >= 3 OR max(tool = 'plan') OR max(effect IN ('make', 'change', 'delete', 'run'))
        ) ORDER BY m.seq DESC LIMIT ?
        """,
        (after, after, limit + 1),
    ).fetchall()
    kept = rows[:limit]
    done = of_answers(db, {row["id"]: row["content"] for row in kept})
    return TaskPage(
        tasks=[_task(row, done[row["id"]]) for row in kept],
        next=str(kept[-1]["seq"]) if len(rows) > limit else None,
    )


def _task(row: sqlite3.Row, done: Done) -> AgentTask:
    steps = [one for one in done.steps if one.tool != "said"]
    checked = [one for one in steps if one.checked is not None]
    return AgentTask(
        id=row["id"],
        conversation=ConversationLink(id=row["conversation_id"], title=row["title"]),
        question=shorten(row["question"], 300),
        model=f"{row['provider']}/{row['model']}",
        status=row["status"],
        phase=None,
        error=row["error"],
        halted=row["halted"],
        plan=done.plan,
        steps=len(steps),
        failed=sum(one.status in ("failed", "refused") for one in steps),
        current=current(steps) if row["status"] == "running" else None,
        changes=changes(steps),
        checked=len(checked),
        confirmed=sum(bool(one.checked) for one in checked),
        began_at=row["created_at"],
        ended_at=row["finished_at"],
    )


def undoable(db: Connection, message_id: str) -> list[str]:
    """The steps of an answer that can be taken back, the latest first."""
    ids = [row["id"] for row in _rows(db, [message_id])]
    undo = can_be_undone(db, ids)
    return [name for name in reversed(ids) if undo.get(name) == "possible"]


def current(steps: Sequence[Step]) -> Step | None:
    """The step that goes on, or waits for the user."""
    return next((one for one in reversed(steps) if one.status in ("asking", "running")), None)


def changes(steps: Iterable[Step]) -> list[Touched]:
    """What is different on this computer after these steps. What was taken back does not count."""
    last: dict[tuple[str, str], Touched] = {}
    for one in steps:
        if one.undo == "done":
            continue
        for item in one.touched:
            if item.change is None:
                continue
            key = (item.kind, item.address or item.id or item.name)
            before = last.pop(key, None)
            # A file that was made and then changed is still a new one.
            new = before is not None and before.change == "made" and item.change == "changed"
            last[key] = item.model_copy(update={"change": "made"}) if new else item
    return list(last.values())
