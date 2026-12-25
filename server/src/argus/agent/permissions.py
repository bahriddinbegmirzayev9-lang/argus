"""Decides what the assistant may do. It stands between the model and every tool, and no model can change it.

Three things count, and the strictest of them wins: how much the assistant may do alone, what the user has set for a
tool, and what is special about this one step. With full control, the user can allow most of what would be asked about
for good, one kind after the other. A few steps are never simply done, whatever is set.
"""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal

from .. import choices
from ..common import Connection
from ..journal import Change
from ..schemas import Always, Autonomy, Effect, Missing, OpenFolder, Permissions, Reason, ToolName, ToolSetting

type Answer = Literal["allow", "ask", "refuse"]

#: "The default should be autonomous with risk-based approval."
#: The screen, the mouse and the commands of this computer are only for those who turn them on.
USUAL = Permissions(
    acting=True, autonomy="free", web=True, screen=False, control=False, commands=False, tools={}, always=[]
)
#: Everything that can be given. Together with the user's home folder, this is what the pages call full control.
FULL = Permissions(
    acting=True, autonomy="full", web=True, screen=True, control=True, commands=True, tools={}, always=[]
)

_LEVELS: dict[Autonomy, dict[Effect, Answer]] = {
    "advise": {
        "none": "allow",
        "look": "allow",
        "web": "ask",
        "make": "refuse",
        "change": "refuse",
        "delete": "refuse",
        "run": "refuse",
        "screen": "ask",
        "open": "refuse",
        "control": "refuse",
        "command": "refuse",
    },
    "assist": {
        "none": "allow",
        "look": "allow",
        "web": "ask",
        "make": "ask",
        "change": "ask",
        "delete": "ask",
        "run": "ask",
        "screen": "ask",
        "open": "ask",
        "control": "ask",
        "command": "ask",
    },
    "free": {
        "none": "allow",
        "look": "allow",
        "web": "allow",
        "make": "allow",
        "change": "allow",
        "delete": "ask",
        "run": "allow",
        "screen": "allow",
        "open": "allow",
        "control": "ask",
        "command": "ask",
    },
    "alone": {
        "none": "allow",
        "look": "allow",
        "web": "allow",
        "make": "allow",
        "change": "allow",
        "delete": "refuse",
        "run": "allow",
        "screen": "allow",
        "open": "allow",
        "control": "refuse",
        "command": "refuse",
    },
}
_LEVELS["full"] = {**_LEVELS["free"], "control": "allow"}
#: Whoever gives full control has said yes to these for good. What is sent, bought, deleted or run is not among them.
_AGREED: frozenset[Reason] = frozenset({"screen", "others", "many_pages"})
#: The user decides about each of these alone. There is no "yes" for the rest of the work.
_ALWAYS_ASKED: frozenset[Reason] = frozenset(
    {
        *("deletes", "secret", "address", "others", "weighty"),
        *("command", "network", "erases", "system", "admin", "attack"),
    }
)
#: What says more about such a step than how much the assistant may do alone.
_OF_EFFECT: dict[Effect, Reason] = {"delete": "deletes", "control": "control", "command": "command"}

#: In the order in which they are shown.
KINDS: tuple[Always, ...] = ("commands", "files", "erase", "internet", "buttons", "system")
#: What has to be allowed for good so that a reason is none any more. What is not here is asked about each time:
#: passwords and keys, what is to stay on this computer, tests of somebody's protection, and what the user has set
#: for a tool or a folder.
_SETTLED_BY: dict[Reason, Always] = {
    "command": "commands",
    "deletes": "files",
    "erases": "erase",
    "address": "internet",
    "many_pages": "internet",
    "network": "internet",
    "weighty": "buttons",
    "system": "system",
    "admin": "system",
}
#: Whatever a command can do.
_ANYTHING: frozenset[Always] = frozenset({"commands", "erase", "internet", "system"})

_RIGHTS: tuple[Autonomy, ...] = ("advise", "assist", "alone", "free", "full")
_SETTINGS: tuple[ToolSetting, ...] = ("never", "ask", "allow")
_SWITCHES = ("screen", "control", "commands")


@dataclass(frozen=True, slots=True)
class Verdict:
    answer: Answer
    reasons: tuple[Reason, ...] = ()
    #: Whether the user may allow the same for the rest of the work.
    for_task: bool = False
    #: What they would have to allow for good, so as not to be asked about the like any more.
    always: tuple[Always, ...] = ()


def _needed(effect: Effect, reasons: Collection[Reason]) -> frozenset[Always] | None:
    """What has to be allowed for good for a step not to be asked about. None if nothing settles that."""
    needed: set[Always] = set()
    for reason in reasons:
        if reason == "influenced":
            needed.add("commands" if "command" in reasons else "files")
        elif reason == "weighty" and "command" in reasons:
            needed |= _ANYTHING  # It hides what it does.
        elif reason == "weighty" and effect == "open":
            needed.add("commands")  # The file could be a program itself.
        elif reason in _SETTLED_BY:
            needed.add(_SETTLED_BY[reason])
        else:
            return None
    return frozenset(needed)


def _allowed_for_good(permissions: Permissions) -> frozenset[Always]:
    return frozenset(permissions.always) if permissions.autonomy == "full" else frozenset()


def decide(
    permissions: Permissions,
    tool: ToolName,
    effect: Effect,
    special: Collection[Reason] = (),
    *,
    granted: bool = False,
) -> Verdict:
    """`special` is what makes this step more than ordinary. `granted`: the user has allowed the like before."""
    # Whoever does not want programs to be run means all of them, whichever tool runs them.
    names: list[ToolName] = [tool, "run_python"] if effect == "run" else [tool]
    setting = min((permissions.tools.get(name, "allow") for name in names), key=_SETTINGS.index)
    if not permissions.acting or setting == "never":
        return Verdict("refuse", ("tool",))
    answer = _LEVELS[permissions.autonomy][effect]
    reasons = list(dict.fromkeys(special))
    if permissions.autonomy == "full":
        reasons = [reason for reason in reasons if reason not in _AGREED]
    if answer != "allow":
        why = "level" if permissions.autonomy == "advise" else _OF_EFFECT.get(effect, "level")
        reasons = list(dict.fromkeys([why, *reasons]))
    elif reasons:
        answer = "ask"
    elif setting == "ask":
        answer, reasons = "ask", ["tool"]
    if answer == "ask" and permissions.autonomy == "alone":
        answer = "refuse"  # Nobody is there to be asked.
    missing: tuple[Always, ...] = ()
    if answer == "ask" and permissions.autonomy == "full" and setting != "ask":
        needed = _needed(effect, reasons) or frozenset()
        missing = tuple(kind for kind in KINDS if kind in needed - _allowed_for_good(permissions))
        if needed and not missing:
            return Verdict("allow", tuple(reasons))
    # With full control, one yes is enough for the ordinary commands of a task.
    alone = _ALWAYS_ASKED - {"command"} if permissions.autonomy == "full" else _ALWAYS_ASKED
    for_task = answer == "ask" and not alone & set(reasons)
    if for_task and granted:
        return Verdict("allow")
    return Verdict(answer, tuple(reasons), for_task, missing)


def read(db: Connection) -> Permissions:
    return choices.read(db, USUAL)


def switched_off(permissions: Permissions, effect: Effect) -> Missing | None:
    """Why a tool with this effect is not there, as far as the switches decide it."""
    if effect == "web" and not permissions.web:
        return "web_off"
    if effect in ("screen", "control") and not permissions.screen:
        return "screen_off"
    if effect in ("open", "control") and not permissions.control:
        return "control_off"
    if effect == "command" and not permissions.commands:
        return "commands_off"
    return None


def loosens(before: Permissions, after: Permissions) -> bool:
    """Whether the assistant may do anything afterwards that it could not do before, or not without asking."""
    return (
        (after.acting and not before.acting)
        or any(getattr(after, name) and not getattr(before, name) for name in ("web", *_SWITCHES))
        or _RIGHTS.index(after.autonomy) > _RIGHTS.index(before.autonomy)
        or not _allowed_for_good(after) <= _allowed_for_good(before)
        or any(
            _SETTINGS.index(after.tools.get(tool, "allow")) > _SETTINGS.index(before.tools.get(tool, "allow"))
            for tool in {*before.tools, *after.tools}
        )
    )


def how_full(given: Permissions, home: OpenFolder | None) -> Literal["no", "partly", "yes"]:
    """`home`: the user's home folder, if it is open."""
    given = given.model_copy(update={"always": []})
    if given == FULL and home is not None and home.access == "change" and not home.local_only:
        return "yes"
    return "partly" if given.autonomy == "full" or home is not None else "no"


def without_full(given: Permissions) -> Permissions:
    """What is left once full control is taken back. It never allows more than before."""
    autonomy: Autonomy = "free" if given.autonomy == "full" else given.autonomy
    return given.model_copy(update={"autonomy": autonomy, "always": [], **dict.fromkeys(_SWITCHES, False)})


def write(db: Connection, chosen: Permissions) -> list[Change]:
    """Saves them, and says what is different."""
    before = read(db)
    # What is usual need not be written down, and what does not count must not come back with another choice.
    allowed = _allowed_for_good(chosen)
    chosen = chosen.model_copy(
        update={
            "tools": {k: v for k, v in sorted(chosen.tools.items()) if v != "allow"},
            "always": [kind for kind in KINDS if kind in allowed],
        }
    )
    choices.write(db, chosen)
    changes: list[Change] = [
        (name, str(getattr(before, name)).lower(), str(getattr(chosen, name)).lower())
        for name in ("acting", "autonomy", "web", *_SWITCHES)
        if getattr(before, name) != getattr(chosen, name)
    ]
    for kind in KINDS:
        if (kind in before.always) != (kind in chosen.always):
            old, new = ("allow", "ask") if kind in before.always else ("ask", "allow")
            changes.append((f"always_{kind}", old, new))
    for tool in sorted({*before.tools, *chosen.tools}):
        old, new = before.tools.get(tool, "allow"), chosen.tools.get(tool, "allow")
        if old != new:
            changes.append((tool, old, new))
    return changes
