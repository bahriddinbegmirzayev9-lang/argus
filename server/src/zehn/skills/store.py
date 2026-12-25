"""Skills and their versions: guides that the assistant follows, and programs that it runs.

The assistant may propose them. Only the creator turns one on, and only a version whose tests have passed. A version
that was in use is never changed again, so there is always one to go back to.
"""

import ast
import json
import sqlite3
import sys
from collections.abc import Sequence
from functools import lru_cache

from ..common import Connection, new_id, now_ms
from ..credentials import holds_secret
from ..difference import difference
from ..errors import AppError, ErrorCode
from ..journal import Change
from ..journal import write as note_down
from ..schemas import (
    Actor,
    ConversationLink,
    Skill,
    SkillDifference,
    SkillField,
    SkillInput,
    SkillResult,
    SkillTest,
    SkillText,
    SkillVersion,
)

MOST = 200
#: Drafts and old versions beyond this are dropped, the oldest first, but never one that was in use.
MOST_DRAFTS = 20

_VERSIONS = """
SELECT v.*, m.conversation_id, c.title FROM skill_versions v
LEFT JOIN messages m ON m.id = v.message_id LEFT JOIN conversations c ON c.id = m.conversation_id
"""


def _version(row: sqlite3.Row) -> SkillVersion:
    results = [SkillResult.model_validate(result) for result in json.loads(row["results"])]
    needs, missing = _needs(row["program"] or "")
    return SkillVersion(
        number=row["number"],
        name=row["name"],
        purpose=row["purpose"],
        guide=row["guide"],
        program=row["program"],
        inputs=[SkillInput.model_validate(one) for one in json.loads(row["inputs"])],
        tests=[SkillTest.model_validate(one) for one in json.loads(row["tests"])],
        local_only=bool(row["local_only"]),
        makes_files=bool(row["makes_files"]),
        author=row["author"],
        reason=row["reason"],
        conversation=(
            ConversationLink(id=row["conversation_id"], title=row["title"]) if row["conversation_id"] else None
        ),
        influenced=bool(row["influenced"]),
        made_at=row["made_at"],
        tested_at=row["tested_at"],
        results=results,
        passed=bool(results) and all(result.passed for result in results),
        was_on=bool(row["was_on"]),
        needs=needs,
        missing=missing,
    )


def _skill(db: Connection, row: sqlite3.Row) -> Skill:
    versions = db.execute(f"{_VERSIONS} WHERE v.skill_id = ? ORDER BY v.number DESC", (row["id"],))
    used = db.execute(
        "SELECT count(*) AS times, sum(status = 'failed') AS failed, max(began_at) AS last FROM steps "
        "WHERE skill_id = ? AND tool = 'use_skill'",
        (row["id"],),
    ).fetchone()
    return Skill(
        id=row["id"],
        active=row["active"],
        versions=[_version(version) for version in versions],
        used=used["times"],
        failed=used["failed"] or 0,
        last_used_at=used["last"],
    )


def skills(db: Connection) -> list[Skill]:
    """By name, and those that wait for a decision first."""
    found = [_skill(db, row) for row in db.execute("SELECT * FROM skills ORDER BY seq")]
    return sorted(found, key=lambda one: (not waits(one), one.versions[0].name.casefold()))


def waits(skill: Skill) -> bool:
    """Whether the assistant has proposed something that nobody has decided about."""
    newest = skill.versions[0]
    return newest.author == "assistant" and not newest.was_on


def skill(db: Connection, skill_id: str) -> Skill:
    row = db.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
    if row is None:
        raise AppError(404, ErrorCode.NOT_FOUND, "skill")
    return _skill(db, row)


def version_of(found: Skill, number: int) -> SkillVersion:
    for version in found.versions:
        if version.number == number:
            return version
    raise AppError(404, ErrorCode.NOT_FOUND, "version")


_COMPARED: tuple[SkillField, ...] = (
    "name",
    "purpose",
    "guide",
    "program",
    "inputs",
    "tests",
    "local_only",
    "makes_files",
)


def compare(old: SkillVersion, new: SkillVersion) -> list[SkillDifference]:
    """What is different in the new version."""

    def text(version: SkillVersion, field: str) -> str:
        value = getattr(version, field)
        if isinstance(value, list):
            return json.dumps([item.model_dump() for item in value], ensure_ascii=False, indent=1)
        return _plain(value) or ""

    found = []
    for field in _COMPARED:
        before, after = text(old, field), text(new, field)
        if before != after:
            lines, hidden = difference(before, after)
            found.append(SkillDifference(field=field, lines=lines, hidden=hidden))
    return found


#: What the place where programs run has besides Python itself.
_THERE = {"numpy": "numpy", "PIL": "Pillow"}


@lru_cache(maxsize=256)
def _needs(program: str) -> tuple[list[str], list[str]]:
    """What a program uses besides Python itself, and what of that is not there."""
    try:
        tree = ast.parse(program)
    except (SyntaxError, ValueError):
        return [], []  # The tests will say so.
    named = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    named |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module}
    others = sorted({name.partition(".")[0] for name in named} - sys.stdlib_module_names)
    return [_THERE.get(name, name) for name in others], [name for name in others if name not in _THERE]


def in_use(db: Connection, *, local: bool) -> list[tuple[str, SkillVersion]]:
    """What a model may use, by the names it uses. What was used last comes first."""
    rows = db.execute(
        f"{_VERSIONS} JOIN skills s ON s.id = v.skill_id AND s.active = v.number "  # noqa: S608
        "WHERE v.local_only = 0 OR ? "
        "ORDER BY (SELECT max(began_at) FROM steps WHERE steps.skill_id = s.id) DESC NULLS LAST, s.seq DESC",
        (local,),
    )
    return [(row["skill_id"], _version(row)) for row in rows]


def proposed_in(db: Connection, message_id: str, name: str) -> str | None:
    """The skill with this name that an answer has proposed already, so that a corrected one takes its place."""
    rows = db.execute("SELECT skill_id, name FROM skill_versions WHERE message_id = ? AND was_on = 0", (message_id,))
    return next((row["skill_id"] for row in rows if row["name"].casefold() == name.strip().casefold()), None)


def _free_name(db: Connection, name: str, skill_id: str | None) -> None:
    """Models know skills by their names."""
    rows = db.execute(
        "SELECT v.name FROM skills s JOIN skill_versions v ON v.skill_id = s.id "
        "WHERE s.id IS NOT ? AND (v.number = s.active "
        "OR v.number = (SELECT max(number) FROM skill_versions WHERE skill_id = s.id))",
        (skill_id,),
    )
    if name.casefold() in {row["name"].casefold() for row in rows}:
        raise AppError(409, ErrorCode.NAME_TAKEN, name)


def save(
    db: Connection,
    text: SkillText,
    author: Actor,
    skill_id: str | None = None,
    *,
    reason: str = "",
    message_id: str | None = None,
    influenced: bool = False,
) -> Skill:
    """A new skill, or a new version of one. A draft that was never in use is written over by its author."""
    if holds_secret("\n".join((text.name, text.purpose, text.guide, text.program or "", reason))):
        raise AppError(422, ErrorCode.SECRET, "this text would be sent to models")
    _free_name(db, text.name, skill_id)
    now = now_ms()
    before: SkillVersion | None = None
    if skill_id is None:
        if db.execute("SELECT count(*) FROM skills").fetchone()[0] >= MOST:
            raise AppError(409, ErrorCode.TOO_MANY, f"{MOST} skills")
        skill_id, number = new_id(), 1
        db.execute("INSERT INTO skills (id, created_at, updated_at) VALUES (?, ?, ?)", (skill_id, now, now))
    else:
        before = skill(db, skill_id).versions[0]
        number = before.number + 1
        if not before.was_on and before.author == author:
            number = before.number
            db.execute("DELETE FROM skill_versions WHERE skill_id = ? AND number = ?", (skill_id, number))
        db.execute("UPDATE skills SET updated_at = ? WHERE id = ?", (now, skill_id))
    db.execute(
        "INSERT INTO skill_versions (skill_id, number, name, purpose, guide, program, inputs, tests, local_only, "
        "makes_files, author, reason, message_id, influenced, made_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            skill_id,
            number,
            text.name,
            text.purpose,
            text.guide,
            text.program,
            _json(text.inputs),
            _json(text.tests),
            text.local_only,
            text.makes_files,
            author,
            reason,
            message_id,
            influenced,
            now,
        ),
    )
    db.execute(
        "DELETE FROM skill_versions WHERE skill_id = ? AND was_on = 0 AND number <= ?",
        (skill_id, number - MOST_DRAFTS),
    )
    action = "skill_proposed" if author == "assistant" else "skill_added" if before is None else "skill_changed"
    note_down(db, author, action, text.name, _changes(before, text, number))  # type: ignore[arg-type]
    return skill(db, skill_id)


def _json(items: Sequence[SkillInput | SkillTest | SkillResult]) -> str:
    return json.dumps([item.model_dump() for item in items], ensure_ascii=False)


def _changes(before: SkillVersion | None, text: SkillText, number: int) -> list[Change]:
    """For the journal: which version it is, and what is different in it."""
    changes: list[Change] = [("version", str(before.number) if before else None, str(number))]
    for field in ("name", "purpose", "guide", "program", "local_only", "makes_files"):
        old, new = getattr(before, field, None), getattr(text, field)
        if old != new and (before is not None or new not in ("", None, False)):
            changes.append((field, _plain(old), _plain(new)))
    return changes


def _plain(value: object) -> str | None:
    return None if value is None else str(value).lower() if isinstance(value, bool) else str(value)


def tested(db: Connection, skill_id: str, seen: SkillVersion, results: Sequence[SkillResult]) -> Skill:
    """Keeps what came of the tests, unless the version was written anew in the meantime."""
    changed = db.execute(
        "UPDATE skill_versions SET tested_at = ?, results = ? WHERE skill_id = ? AND number = ? AND made_at = ?",
        (now_ms(), _json(results), skill_id, seen.number, seen.made_at),
    ).rowcount
    if not changed:
        raise AppError(409, ErrorCode.CHANGED, "the skill was changed while it was tested")
    return skill(db, skill_id)


def turn_on(db: Connection, skill_id: str, number: int, made_at: int, actor: Actor) -> Skill:
    """Puts a version in use, the newest or an earlier one."""
    found = skill(db, skill_id)
    version = version_of(found, number)
    if version.made_at != made_at:
        # A draft can be written anew. Only what the creator has seen is put in use.
        raise AppError(409, ErrorCode.CHANGED, "the draft was written anew")
    if not version.passed:
        raise AppError(409, ErrorCode.UNTESTED, version.name)
    _free_name(db, version.name, skill_id)
    db.execute("UPDATE skills SET active = ?, updated_at = ? WHERE id = ?", (number, now_ms(), skill_id))
    db.execute("UPDATE skill_versions SET was_on = 1 WHERE skill_id = ? AND number = ?", (skill_id, number))
    if found.active != number:
        change = ("version", str(found.active) if found.active else None, str(number))
        note_down(db, actor, "skill_on", version.name, [change])
    return skill(db, skill_id)


def turn_off(db: Connection, skill_id: str, actor: Actor) -> Skill:
    found = skill(db, skill_id)
    if found.active is not None:
        db.execute("UPDATE skills SET active = NULL, updated_at = ? WHERE id = ?", (now_ms(), skill_id))
        note_down(
            db, actor, "skill_off", version_of(found, found.active).name, [("version", str(found.active), None)]
        )
    return skill(db, skill_id)


def drop_draft(db: Connection, skill_id: str, actor: Actor) -> Skill | None:
    """Throws away the newest version if it was never in use, such as a proposal that nobody wants."""
    found = skill(db, skill_id)
    newest = found.versions[0]
    if newest.was_on:
        raise AppError(409, ErrorCode.CHANGED, "this version was in use")
    if len(found.versions) == 1:
        delete(db, skill_id, actor)
        return None
    db.execute("DELETE FROM skill_versions WHERE skill_id = ? AND number = ?", (skill_id, newest.number))
    note_down(db, actor, "skill_draft_dropped", newest.name, [("version", str(newest.number), None)])
    return skill(db, skill_id)


def delete(db: Connection, skill_id: str, actor: Actor) -> None:
    found = skill(db, skill_id)
    db.execute("DELETE FROM skills WHERE id = ?", (skill_id,))
    note_down(db, actor, "skill_deleted", found.versions[0].name)


def mark(db: Connection, step_id: str, skill_id: str, number: int) -> None:
    """Notes with a step which skill it uses."""
    db.execute("UPDATE steps SET skill_id = ?, skill_version = ? WHERE id = ?", (skill_id, number, step_id))
