"""Several steps at the screen that a model asks for in one call.

Models that think before they act ask for one step at a time, and each time that costs seconds. So they may say at
once what they already know. It becomes the single calls that it stands for, and each of those is checked, shown and
written down like any other.
"""

import json
from collections.abc import Iterable, Sequence
from typing import Any

from ..providers import base
from .tools import Tool

NAME = "do_steps"
_TOOLS = ("open_app", "use_window", "click", "type_text", "press_keys", "drag")
_ABOUT = """\
Do several things at the screen one after the other, in one go. This is much quicker than one at a time, so take it \
whenever you know more than the next step, such as a click on a field, the text for it and the enter key. Each step \
names its tool and has what this tool needs. Numbers and places mean what you were shown last, also after the first \
steps. If one step fails, those after it are not done. At the end you are shown what there is then."""


def offer(tools: Sequence[Tool[Any]]) -> tuple[base.Tool, ...]:
    """Nothing if there are not at least two tools that could follow each other."""
    found = [tool.offer() for tool in tools if tool.name in _TOOLS]
    if len(found) < 2:
        return ()
    step: dict[str, Any] = {"tool": {"type": "string", "enum": [tool.name for tool in found]}}
    for tool in found:
        # What a "control" is stands best where one clicks. The others mean the same.
        step = {**step, **{name: about for name, about in tool.parameters["properties"].items() if name not in step}}
    steps = {
        "type": "array",
        "minItems": 1,
        "items": {"type": "object", "properties": step, "required": ["tool"]},
    }
    return (base.Tool(NAME, _ABOUT, {"type": "object", "properties": {"steps": steps}, "required": ["steps"]}),)


def taken_apart(calls: Iterable[base.ToolCall]) -> list[base.ToolCall]:
    """The same calls, but with the single ones instead of each row of them."""
    return [one for call in calls for one in (_single(call) if call.name == NAME else (call,))]


def _single(row: base.ToolCall) -> Sequence[base.ToolCall]:
    """What makes no sense stays as it is: the model is told that there is no such tool, and does one at a time."""
    try:
        steps = json.loads(row.arguments)["steps"]
        # Some models write the list down as a text.
        steps = json.loads(steps) if isinstance(steps, str) else steps
        return [
            base.ToolCall("", str(step["tool"]), json.dumps(_of_its_own(step), ensure_ascii=False)) for step in steps
        ] or [row]
    except (ValueError, KeyError, TypeError, AttributeError):
        return [row]


def _of_its_own(step: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in step.items() if name != "tool" and value is not None}
