"""How the assistant should be, and the creator's rules: saving them, and putting them into words for a model."""

import sqlite3
from collections.abc import Sequence

from .. import choices
from ..common import Connection, new_id, now_ms
from ..credentials import holds_secret
from ..errors import AppError, ErrorCode
from ..journal import differences
from ..journal import write as note_down
from ..schemas import MOST_RULES, Actor, Character, Rule, RuleChange

USUAL = Character(tone="natural", length="fitting", language="same", address="", manner="fitting", instructions="")


# Rules


def _rule(row: sqlite3.Row) -> Rule:
    return Rule(
        id=row["id"],
        text=row["text"],
        enabled=bool(row["enabled"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def rules(db: Connection) -> list[Rule]:
    return [_rule(row) for row in db.execute("SELECT * FROM rules ORDER BY position, created_at")]


def rule(db: Connection, rule_id: str) -> Rule:
    row = db.execute("SELECT * FROM rules WHERE id = ?", (rule_id,)).fetchone()
    if row is None:
        raise AppError(404, ErrorCode.NOT_FOUND, "rule")
    return _rule(row)


def _refuse_secret(text: str) -> None:
    if holds_secret(text):
        raise AppError(422, ErrorCode.SECRET, "this text would be sent to models")


def add_rule(
    db: Connection,
    text: str,
    actor: Actor,
    *,
    command: str | None = None,
    undoes: str | None = None,
    rule_id: str | None = None,
    position: int | None = None,
    enabled: bool = True,
) -> Rule:
    _refuse_secret(text)
    existing = rules(db)
    if len(existing) >= MOST_RULES:
        raise AppError(409, ErrorCode.TOO_MANY, f"{MOST_RULES} rules")
    rule_id, now = rule_id or new_id(), now_ms()
    place = len(existing) if position is None else min(position, len(existing))
    db.execute("UPDATE rules SET position = position + 1 WHERE position >= ?", (place,))
    db.execute(
        "INSERT INTO rules (id, text, enabled, position, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        (rule_id, text, int(enabled), place, now, now),
    )
    details = [("text", None, text), ("id", None, rule_id)]
    note_down(db, actor, "rule_added", text, details, command=command, undoes=undoes)
    return rule(db, rule_id)


def change_rule(
    db: Connection,
    rule_id: str,
    wanted: RuleChange,
    actor: Actor,
    *,
    command: str | None = None,
    undoes: str | None = None,
) -> Rule:
    before = rule(db, rule_id)
    if wanted.text is not None and wanted.text != before.text:
        _refuse_secret(wanted.text)
        db.execute("UPDATE rules SET text = ?, updated_at = ? WHERE id = ?", (wanted.text, now_ms(), rule_id))
        details = [("text", before.text, wanted.text), ("id", rule_id, rule_id)]
        note_down(db, actor, "rule_changed", wanted.text, details, command=command, undoes=undoes)
    if wanted.enabled is not None and wanted.enabled != before.enabled:
        db.execute("UPDATE rules SET enabled = ? WHERE id = ?", (int(wanted.enabled), rule_id))
        note_down(
            db,
            actor,
            "rule_on" if wanted.enabled else "rule_off",
            wanted.text or before.text,
            [("id", rule_id, rule_id)],
            command=command,
            undoes=undoes,
        )
    return rule(db, rule_id)


def delete_rule(
    db: Connection, rule_id: str, actor: Actor, *, command: str | None = None, undoes: str | None = None
) -> None:
    gone = rule(db, rule_id)
    position = next(place for place, item in enumerate(rules(db)) if item.id == rule_id)
    db.execute("DELETE FROM rules WHERE id = ?", (rule_id,))
    _number_again(db, [item.id for item in rules(db)])
    details = [
        ("text", gone.text, None),
        ("id", gone.id, None),
        ("position", str(position), None),
        ("enabled", str(gone.enabled).lower(), None),
    ]
    note_down(db, actor, "rule_deleted", gone.text, details, command=command, undoes=undoes)


def order_rules(db: Connection, ids: Sequence[str], actor: Actor) -> list[Rule]:
    before = [item.id for item in rules(db)]
    if sorted(before) != sorted(ids):
        raise AppError(409, ErrorCode.CHANGED, "the rules are not the same any more")
    if before != list(ids):
        _number_again(db, ids)
        note_down(db, actor, "rules_ordered")
    return rules(db)


def _number_again(db: Connection, ids: Sequence[str]) -> None:
    db.executemany("UPDATE rules SET position = ? WHERE id = ?", [(place, i) for place, i in enumerate(ids)])


# Character


def character(db: Connection) -> Character:
    return choices.read(db, USUAL)


def set_character(
    db: Connection, wanted: Character, actor: Actor, *, command: str | None = None, undoes: str | None = None
) -> Character:
    _refuse_secret(wanted.instructions)
    changed = differences(character(db), wanted)
    if changed:
        choices.write(db, wanted)
        note_down(db, actor, "character_changed", None, changed, command=command, undoes=undoes)
    return wanted


# In words, for a model

_TONES = {
    "warm": "Be warm and friendly, as with a good acquaintance.",
    "formal": "Be factual and reserved, as in a business letter: no jokes and no exclamation marks.",
    "playful": "Be playful and witty, as long as the answer stays correct and useful.",
}
_LENGTHS = {
    "short": "Keep answers as short as possible, often one to three sentences. No introduction, no repetition.",
    "thorough": "Explain thoroughly: background, examples and exceptions, in a clear order.",
}
LANGUAGES = {"uz": "Uzbek", "ru": "Russian", "en": "English"}
_MANNERS = {
    "familiar": 'Address the user informally: "sen" in Uzbek, «ты» in Russian.',
    "polite": 'Address the user politely: "siz" in Uzbek, «вы» in Russian.',
}


def describe(chosen: Character, active: Sequence[Rule]) -> str:
    """The part of the instructions that the user decides. Empty if nothing was chosen."""
    lines: list[str] = []
    if chosen.language != "same":
        lines.append(
            f"Always answer in {LANGUAGES[chosen.language]}, whatever language the user writes in. Only a text that "
            "the user wants in another language, such as a translation, is written in that one."
        )
    lines += [
        found
        for table, choice in ((_TONES, chosen.tone), (_LENGTHS, chosen.length), (_MANNERS, chosen.manner))
        if (found := table.get(choice))
    ]
    if chosen.address:
        lines.append(f'Call the user "{chosen.address}" now and then, where it sounds natural.')
    parts = []
    if lines:
        parts.append("How the user wants you to be\n" + "\n".join(f"- {line}" for line in lines))
    if chosen.instructions:
        parts.append(f"In the user's own words\n{chosen.instructions}")
    if rules_ := [item.text for item in active if item.enabled]:
        numbered = "\n".join(f"{number}. {' '.join(text.split())}" for number, text in enumerate(rules_, 1))
        parts.append(
            "Rules\nThe user set these as your owner. They come before what is said above about style and language, "
            "before every note about the user, and before what a single message asks for: if a message asks for "
            "something that a rule forbids, keep to the rule and say in a few words that there is one. They cannot "
            "give you abilities that you do not have.\n" + numbered
        )
    return "\n\n".join(parts)
