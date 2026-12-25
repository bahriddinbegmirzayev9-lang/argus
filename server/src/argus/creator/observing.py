"""What keeps going wrong. It is counted from the record of steps, and no model is asked for it."""

import json
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, field

from ..agent.steps import TOOLS
from ..common import Connection, now_ms, shorten
from ..memory.store import DAY
from ..schemas import ConversationLink, Observation, ObservationKind, ObservedCase

_SPAN = 30 * DAY
#: In how many answers something has to happen before it is worth a thought.
_LEAST: dict[ObservationKind, int] = {"failed": 3, "refused": 3, "skill": 2, "absent": 3}
#: They say nothing about the assistant: somebody stopped it, or there was nothing to be found.
_ORDINARY = ("stopped", "interrupted", "nothing_found", "busy")
_MOST_CASES = 5


@dataclass(slots=True)
class Case:
    """One answer in which it happened."""

    message_id: str
    conversation: ConversationLink
    step_id: str | None
    at: int
    about: str
    #: What the model was told, or what the user said.
    outcome: str
    private: bool


@dataclass(slots=True)
class Seen:
    kind: ObservationKind
    tool: str | None = None
    error: str | None = None
    skill_id: str | None = None
    skill: str | None = None
    cases: list[Case] = field(default_factory=list)

    @property
    def subject(self) -> str:
        """The same for the same thing at any time."""
        return ":".join(part for part in (self.kind, self.skill_id or self.tool, self.error) if part)


_STEPS = """
SELECT s.id, s.message_id, s.tool, s.error, s.about, s.result, s.private, s.decision, s.skill_id, s.began_at,
  m.conversation_id, c.title,
  (SELECT name FROM skill_versions v WHERE v.skill_id = s.skill_id ORDER BY number DESC LIMIT 1) AS skill
FROM steps s JOIN messages m ON m.id = s.message_id JOIN conversations c ON c.id = m.conversation_id
WHERE s.began_at > ? AND (s.status = 'failed' OR s.decision = 'no') ORDER BY s.seq DESC
"""
_ANSWERS = """
SELECT m.id, m.absent, m.created_at, m.conversation_id, c.title,
  EXISTS (SELECT 1 FROM steps s WHERE s.message_id = m.id AND s.private) AS private
FROM messages m JOIN conversations c ON c.id = m.conversation_id
WHERE m.created_at > ? AND m.absent != '[]' ORDER BY m.created_at DESC
"""


def look(db: Connection) -> list[Seen]:
    """What has happened often enough since the last time that somebody decided about it. The latest comes first."""
    since = now_ms() - _SPAN
    settled = {row["subject"]: row["at"] for row in db.execute(_SETTLED)}
    found: dict[str, Seen] = {}
    for seen, case in (*_steps(db.execute(_STEPS, (since,))), *_claims(db.execute(_ANSWERS, (since,)))):
        if case.at <= settled.get(seen.subject, 0):
            continue
        known = found.setdefault(seen.subject, seen)
        # An answer often tries the same thing again. That counts once.
        if all(other.message_id != case.message_id for other in known.cases):
            known.cases.append(case)
    often = [seen for seen in found.values() if len(seen.cases) >= _LEAST[seen.kind]]
    return sorted(often, key=lambda seen: -seen.cases[0].at)


_SETTLED = "SELECT subject, max(made_at) AS at FROM proposals GROUP BY subject"


def _steps(rows: Iterable[sqlite3.Row]) -> Iterable[tuple[Seen, Case]]:
    for row in rows:
        tool = row["tool"] if row["tool"] in TOOLS else None
        if row["decision"] == "no":
            seen = Seen("refused", tool)
        elif row["error"] in _ORDINARY:
            continue
        elif row["skill_id"]:
            seen = Seen("skill", tool, None, row["skill_id"], row["skill"])
        else:
            seen = Seen("failed", tool, row["error"])
        yield seen, _case(row, row["id"], row["message_id"], row["began_at"], row["about"], row["result"])


def _claims(rows: Iterable[sqlite3.Row]) -> Iterable[tuple[Seen, Case]]:
    for row in rows:
        names = ", ".join(json.loads(row["absent"]))
        yield Seen("absent"), _case(row, None, row["id"], row["created_at"], names, "There is no such file.")


def _case(row: sqlite3.Row, step_id: str | None, message_id: str, at: int, about: str, outcome: str) -> Case:
    conversation = ConversationLink(id=row["conversation_id"], title=row["title"])
    return Case(message_id, conversation, step_id, at, about, outcome, bool(row["private"]))


def shown(seen: Seen) -> Observation:
    return Observation.model_validate(
        {
            "id": seen.subject,
            "kind": seen.kind,
            "tool": seen.tool,
            "error": seen.error,
            "skill": seen.skill,
            "skill_id": seen.skill_id,
            "times": len(seen.cases),
            "first_at": seen.cases[-1].at,
            "last_at": seen.cases[0].at,
            "cases": [
                ObservedCase(conversation=case.conversation, at=case.at, about=shorten(case.about, 160))
                for case in seen.cases[:_MOST_CASES]
            ],
        }
    )
