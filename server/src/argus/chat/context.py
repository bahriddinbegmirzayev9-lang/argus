"""Chooses what a model gets to read: as much of the conversation as fits, newest first."""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import groupby

from .. import schemas
from ..agent.steps import Told
from ..errors import ErrorCode, ProviderError
from ..providers.base import Image, Message, Model, ToolCall
from .language import note

_PER_MESSAGE = 8
#: DeepSeek's documented upper bound. Other models differ, but not by much.
_PER_IMAGE = 1024
_DIGITS = re.compile(r"\d")
#: How much of what tools said stays in a conversation, in characters: of the latest answers with steps, and of those
#: before. A model can look again if it needs the rest.
_RECENT = 4000
_FORMER = 600
_STILL_RECENT = 2


def estimate_tokens(text: str) -> int:
    """A rough count. Only the model's own tokenizer knows the real one.

    The weights were measured with Qwen3 on English, Uzbek, Russian, code and numbers. They are somewhat
    high for English and somewhat low for Uzbek.
    """
    ascii_length = len(text.encode("ascii", "ignore"))
    digits = len(_DIGITS.findall(text))
    return round((ascii_length - digits) * 0.33 + digits + (len(text) - ascii_length) * 0.55)


@dataclass(frozen=True, slots=True)
class Context:
    messages: list[Message]
    #: How many earlier messages were left out.
    omitted: int
    #: Whether documents in the latest message were shortened.
    trimmed: bool


def tokens_of(message: Message) -> int:
    """About how many tokens a message takes."""
    said = estimate_tokens(message.text) + estimate_tokens(message.reasoning)
    asked = sum(estimate_tokens(call.arguments) + 12 for call in message.tool_calls)
    return said + asked + _PER_MESSAGE + len(message.images) * _PER_IMAGE


def _shortened(result: str, limit: int) -> str:
    """The beginning of what a tool said, still marked as material if it was."""
    if len(result) <= limit:
        return result
    end = result[result.rfind("\n") :] if result.startswith("<result ") else ""
    return f"{result[:limit]}\n[{len(result) - limit} more characters stood here. Look again if you need them.]{end}"


def fit(work: Sequence[Message], room: int) -> list[Message]:
    """What was done for an answer so far, made to fit: what tools said is shortened, the oldest of it first."""
    kept = list(work)
    excess = sum(map(tokens_of, kept)) - room
    turns = [index for index, message in enumerate(kept) if message.role == "assistant"]
    latest = turns[-1] if turns else 0
    # First only what was said before the latest request, and then all of it, less and less.
    for limit, until in (
        (_FORMER, latest),
        *((limit, len(kept)) for limit in (_RECENT, 2500, 1500, 900, _FORMER, 150)),
    ):
        for index, message in enumerate(kept[:until]):
            if excess <= 0:
                return kept
            if message.role == "tool" and len(message.text) > limit:
                kept[index] = replace(message, text=_shortened(message.text, limit))
                excess -= tokens_of(message) - tokens_of(kept[index])
    return kept


def latest_pictures(work: Sequence[Message], most: int = 2) -> list[Message]:
    """Only the last pictures of the screen are sent again and again. The others say what is no longer so."""
    kept, left = list(work), most
    for index in range(len(kept) - 1, -1, -1):
        if not kept[index].images:
            continue
        if left:
            left -= 1
        else:
            kept[index] = replace(kept[index], text="[An earlier picture, which is out of date.]", images=())
    return kept


def _spoken(answer: schemas.Message, told: Sequence[Told], limit: int) -> list[Message]:
    """An answer the way it came about: what the model asked for, what it was told, and what it wrote in between."""
    found: list[Message] = []
    text_from = reasoning_from = 0
    for _, group in groupby(told, key=lambda one: one.turn):
        steps = list(group)
        text_to = max(one.text_at for one in steps)
        reasoning_to = max(one.reasoning_at for one in steps)
        calls = [one for one in steps if one.tool != "said"]
        text = answer.content[text_from:text_to].strip()
        if calls or text:
            # Without its thoughts, a model that thinks does not take its own calls back.
            thoughts = answer.reasoning[reasoning_from:reasoning_to].strip() if calls else ""
            asked = tuple(ToolCall(one.call_id, one.tool, one.arguments) for one in calls)
            found.append(Message("assistant", text, reasoning=thoughts, tool_calls=asked))
        found += [
            Message("tool", _shortened(one.result, limit), tool_call_id=one.call_id, tool_name=one.tool)
            for one in calls
        ]
        found += [Message("user", one.result) for one in steps if one.tool == "said"]
        text_from, reasoning_from = text_to, reasoning_to
    if rest := answer.content[text_from:].strip():
        found.append(Message("assistant", rest))
    return found


def _file_block(file: schemas.Attachment, text: str, limit: int) -> str:
    """A document, marked as material. The id is random, so the text cannot fake the closing tag."""
    name = re.sub(r'[<>"\n]', " ", file.name)
    kept = text[:limit]
    note = ""
    if len(kept) < (file.text_chars or 0):
        note = f"\n[Only the first {len(kept)} of {file.text_chars} characters are included.]"
    return f'<file id="{file.id}" name="{name}">\n{kept}{note}\n</file id="{file.id}">'


def build(
    system: str,
    path: Sequence[schemas.Message],
    model: Model,
    documents: Mapping[str, str],
    load_image: Callable[[str], Image],
    *,
    share: float = 0.75,
    material: Mapping[str, str] | None = None,
    language: str | None = None,
    told: Mapping[str, Sequence[Told]] | None = None,
    besides: int = 0,
) -> Context:
    """`path` ends with the user's latest message. `share` of the model's context may be filled.

    `material` is what questions were given besides, by their ids (see `material.py`). `language` is the one that
    the user wants every answer in. `told` are the steps of answers, by the ids of these. `besides` is how many
    tokens something else takes, such as the descriptions of tools.
    """
    extra = dict(material or {})
    steps = told or {}
    room = int(model.context * share) - estimate_tokens(system) - _PER_MESSAGE - besides
    latest = path[-1]
    pictures = [file for file in latest.attachments if file.kind == "image"]
    if pictures and not model.vision:
        raise ProviderError(ErrorCode.NO_VISION, model.id)

    own = estimate_tokens(latest.content) + _PER_MESSAGE + len(pictures) * _PER_IMAGE
    if own > room:
        raise ProviderError(ErrorCode.TOO_LONG, "the message does not fit into the model's context")
    if latest.id in extra:
        cost = estimate_tokens(extra[latest.id])
        if own + cost > room:
            del extra[latest.id]
        else:
            own += cost
    limits, trimmed = _document_limits(latest, documents, room - own)
    #: An answer with steps consists of several messages.
    chosen = [[_convert(latest, documents, load_image, model, limits, extra, language)]]
    room -= own + sum(estimate_tokens(documents.get(name, "")[:limit]) for name, limit in limits.items())

    included = 1
    with_steps = 0
    for message in reversed(path[:-1]):
        if message.id in steps:
            with_steps += 1
            limit = min(_RECENT if with_steps <= _STILL_RECENT else _FORMER, model.context // 6)
            group = _spoken(message, steps[message.id], limit)
            if (needed := sum(map(tokens_of, group))) <= room:
                room -= needed
                included += 1
                chosen.append(group)
                continue
        if not message.content and not message.attachments:
            included += 1  # An answer that failed before its first word. There is nothing to send.
            continue
        everything = {file.id: len(documents.get(file.id, "")) for file in message.attachments}
        unanswered = message.role == chosen[-1][0].role
        converted = _convert(message, documents, load_image, model, everything, extra, language, hint=not unanswered)
        needed = tokens_of(converted)
        if needed > room and message.id in extra:
            # What was said matters more than what was looked up for it.
            converted = _convert(message, documents, load_image, model, everything, {}, language, hint=not unanswered)
            needed = tokens_of(converted)
        if needed > room:
            break
        room -= needed
        included += 1
        if unanswered:  # Some models refuse two questions in a row, so they become one.
            [following, *rest] = chosen.pop()
            text = f"{converted.text}\n\n{following.text}".strip()
            joined = Message(message.role, text, images=converted.images + following.images)
            chosen.append([joined, *rest])
        else:
            chosen.append([converted])
    chosen.reverse()
    while chosen[0][0].role == "assistant":  # An answer makes no sense without its question.
        chosen.pop(0)
        included -= 1
    messages = [message for group in chosen for message in group]
    return Context([Message("system", system), *messages], len(path) - included, trimmed)


def _document_limits(
    message: schemas.Message, documents: Mapping[str, str], room: int
) -> tuple[dict[str, int], bool]:
    """How many characters of each document to include, so that together they fit."""
    texts = {file.id: documents.get(file.id, "") for file in message.attachments if file.kind == "document"}
    costs = {name: estimate_tokens(text) + 40 for name, text in texts.items()}
    if sum(costs.values()) <= room:
        return {name: len(text) for name, text in texts.items()}, False
    limits: dict[str, int] = {}
    # Small documents stay whole. What they leave is shared by the larger ones.
    for index, (name, cost) in enumerate(sorted(costs.items(), key=lambda item: item[1])):
        fair = max(0, room // (len(costs) - index))
        limits[name] = int(len(texts[name]) * min(1.0, fair / cost))
        room -= min(cost, fair)
    return limits, True


def _convert(
    message: schemas.Message,
    documents: Mapping[str, str],
    load_image: Callable[[str], Image],
    model: Model,
    limits: Mapping[str, int],
    material: Mapping[str, str],
    language: str | None,
    *,
    hint: bool = True,
) -> Message:
    parts: list[str] = []
    images: list[Image] = []
    for file in message.attachments:
        if file.kind == "document":
            parts.append(_file_block(file, documents.get(file.id, ""), limits.get(file.id, 0)))
        elif model.vision:
            images.append(load_image(file.id))
        else:
            parts.append("[The user attached an image here that you cannot see.]")
    if message.id in material:
        parts.append(material[message.id])
    if message.content:
        # On every question, not only the latest one, so that a model can reuse its work on earlier turns.
        wanted = hint and message.role == "user"
        parts.append(message.content + (note(message.content, language) if wanted else ""))
    return Message(message.role, "\n\n".join(parts), images=tuple(images))
