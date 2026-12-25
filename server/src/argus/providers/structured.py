"""Answers that Argus itself asks for: with a fixed shape, or as plain text.

A model's JSON is untrusted: it is checked against a Pydantic type before anything uses it. If it does
not fit, the model gets one more try with the problem explained.
"""

import json
from contextlib import aclosing

from pydantic import BaseModel, ValidationError

from ..errors import ErrorCode, ProviderError
from .base import Finished, Message, Model, Provider, Request, TextDelta, Usage


async def ask[T: BaseModel](
    provider: Provider,
    model: Model,
    messages: list[Message],
    shape: type[T],
    *,
    max_output: int = 1024,
) -> tuple[T, list[Usage]]:
    """The checked answer, and the usage of each request it took."""
    schema = shape.model_json_schema()
    rule = "Answer with one JSON object and nothing else. It must match this JSON Schema:\n" + json.dumps(
        schema, ensure_ascii=False
    )
    system = [m for m in messages if m.role == "system"]
    rest = [m for m in messages if m.role != "system"]
    asked = [Message("system", "\n\n".join([*(m.text for m in system), rule])), *rest]
    used: list[Usage] = []
    problem = ""
    for _ in range(2):
        request = Request(model=model, messages=asked, max_output=max_output, json_schema=schema)
        text, ended = await receive(provider, request)
        used.append(ended.usage)
        try:
            return shape.model_validate_json(_without_fence(text)), used
        except ValidationError as error:
            # Only places and kinds of problems: the values come from the model.
            problem = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'answer'}: {e['msg']}" for e in error.errors())
        asked = [
            *asked,
            Message("assistant", text or "(empty)"),
            Message("user", f"That does not match the schema ({problem}). Send only the corrected JSON object."),
        ]
    raise ProviderError(ErrorCode.BAD_OUTPUT, problem)


async def tell(
    provider: Provider, model: Model, messages: list[Message], *, max_output: int = 4096
) -> tuple[str, Finished]:
    """An answer in plain text, and how it ended."""
    text, ended = await receive(provider, Request(model=model, messages=messages, max_output=max_output))
    return text.strip(), ended


async def receive(provider: Provider, request: Request) -> tuple[str, Finished]:
    parts: list[str] = []
    ended = Finished("stop")
    async with aclosing(provider.stream(request)) as events:
        async for event in events:
            if isinstance(event, TextDelta):
                parts.append(event.text)
            elif isinstance(event, Finished):
                ended = event
    return "".join(parts), ended


def _without_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = text.partition("\n")[2].removesuffix("```")
    return text.strip()
