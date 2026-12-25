"""Taking back a change that is in the journal. The journal keeps both: the change, and that it was taken back."""

from .. import choices, journal
from ..common import Connection
from ..errors import AppError, ErrorCode
from ..memory.store import USUAL_POLICY
from ..schemas import Actor, JournalEntry, RuleChange
from . import character as creator


def undo(db: Connection, entry_id: str, actor: Actor = "creator") -> JournalEntry:
    entry = journal.entry(db, entry_id)
    if not entry.undoable:
        raise AppError(409, ErrorCode.CHANGED, "this cannot be taken back")
    was = {change.field: change.before for change in entry.details}
    became = {change.field: change.after for change in entry.details}
    match entry.action:
        case "rule_added":
            creator.delete_rule(db, str(became["id"]), actor, undoes=entry_id)
        case "rule_changed":
            rule_id = str(became["id"])
            if creator.rule(db, rule_id).text != became["text"]:
                raise AppError(409, ErrorCode.CHANGED, "the rule was changed again since")
            creator.change_rule(db, rule_id, RuleChange(text=was["text"]), actor, undoes=entry_id)
        case "rule_on" | "rule_off":
            wanted = RuleChange(enabled=entry.action == "rule_off")
            if creator.rule(db, str(became["id"])).enabled is wanted.enabled:
                raise AppError(409, ErrorCode.CHANGED, "the rule was changed again since")
            creator.change_rule(db, str(became["id"]), wanted, actor, undoes=entry_id)
        case "rule_deleted":
            creator.add_rule(
                db,
                str(was["text"]),
                actor,
                undoes=entry_id,
                # With its old name, so that earlier changes to it can be taken back too.
                rule_id=was.get("id"),
                position=int(was["position"] or 0),
                enabled=was["enabled"] == "true",
            )
        case "character_changed":
            now = creator.character(db)
            _refuse_if_changed(now.model_dump(), became)
            creator.set_character(db, now.model_copy(update=dict(was)), actor, undoes=entry_id)
        case "memory_policy_changed":
            policy = choices.read(db, USUAL_POLICY)
            _refuse_if_changed(policy.model_dump(), became)
            former = type(policy).model_validate(policy.model_dump() | {k: _value(v) for k, v in was.items()})
            choices.write(db, former)
            changes = journal.differences(policy, former)
            journal.write(db, actor, "memory_policy_changed", None, changes, undoes=entry_id)
        case _:
            raise AppError(409, ErrorCode.CHANGED, entry.action)
    return journal.entry(db, entry_id)


def _value(text: str | None) -> str | bool | int | None:
    """The journal keeps settings as text."""
    if text in ("true", "false"):
        return text == "true"
    return int(text) if text is not None and text.isdigit() else text


def _refuse_if_changed(now: dict[str, object], became: dict[str, str | None]) -> None:
    if any(now[field] != _value(value) for field, value in became.items()):
        raise AppError(409, ErrorCode.CHANGED, "this was changed again since")
