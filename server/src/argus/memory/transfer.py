"""Taking memories out as a file, and in from one: Argus's own, other JSON, or a list with one memory per line."""

import json
import re
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from ..common import Connection, now_ms
from ..credentials import holds_secret
from ..schemas import ImportCandidate, ImportedMemory, ImportPreview
from . import store
from .learning import says_the_same

MOST = 2000
#: Names under which other programs keep the text of a memory.
_TEXT_NAMES = ("text", "memory", "content", "value", "note")
_LIST_NAMES = ("memories", "memory", "notes", "items", "data")
_BULLET = re.compile(r"^(?:[-*+•–—·]|\d{1,4}[.)])\s+(?:\[[ xX]\]\s+)?")
_DATE = re.compile(r"^[\[(]?\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?[\])]?\s*[-–—:]?\s+")
_NOTHING = re.compile(r"^(?:#{1,6}\s.*|[-*_=]{3,}|```.*|~~~.*|\|?[\s:|-]+\|?)$")


def export(db: Connection) -> dict[str, Any]:
    """Everything about every memory, in a shape that can be read in again."""
    found = []
    for memory in store.memories(db):
        if memory.status == "suggested":
            continue
        saved = memory.model_dump(exclude={"replaces", "corrected", "former"})
        saved["history"] = [former.model_dump(exclude={"id"}) for former in store.history(db, memory.id)]
        found.append(saved)
    return {"zehn": "memories", "version": 1, "exported_at": now_ms(), "memories": found}


def preview(db: Connection, text: str) -> ImportPreview:
    """What a file holds. Nothing is saved yet."""
    candidates, unreadable = _read(text)
    known = [memory.text for memory in store.memories(db)]
    found: list[ImportCandidate] = []
    seen: set[str] = set()
    for new in candidates[:MOST]:
        if new.text in seen:
            continue
        seen.add(new.text)
        if holds_secret(new.text):
            state = "secret"
        elif any(says_the_same(new.text, other) for other in known):
            state = "known"
        else:
            state = "new"
        found.append(ImportCandidate.model_validate({"memory": new, "state": state}))
    return ImportPreview(candidates=found, unreadable=unreadable + max(0, len(candidates) - MOST))


def take_in(db: Connection, memories: Sequence[ImportedMemory]) -> int:
    now = now_ms()
    # What was added last is shown first. So the order of the file is kept.
    for new in reversed(memories):
        status = "paused" if new.paused else "active"
        added = store.add(db, new, source="import", status=status, cues=new.cues or None, write_down=False)
        if new.created_at:
            created = min(new.created_at, now)
            updated = min(max(created, new.updated_at or 0), now)
            db.execute(
                "UPDATE memories SET created_at = ?, updated_at = ? WHERE id = ?", (created, updated, added.id)
            )
    return len(memories)


def _read(text: str) -> tuple[list[ImportedMemory], int]:
    try:
        found = json.loads(text)
    except ValueError:
        return _lines(text)
    if isinstance(found, dict):
        found = next((found[name] for name in _LIST_NAMES if isinstance(found.get(name), list)), [found])
    entries = found if isinstance(found, list) else [found]
    return _collect(_from_json(entry) for entry in entries)


def _collect(entries: Iterable[ImportedMemory | None]) -> tuple[list[ImportedMemory], int]:
    memories, unreadable = [], 0
    for entry in entries:
        if entry is None:
            unreadable += 1
        else:
            memories.append(entry)
    return memories, unreadable


def _from_json(entry: object) -> ImportedMemory | None:
    if isinstance(entry, str):
        return _memory(entry)
    if not isinstance(entry, dict):
        return None
    text = next((entry[name] for name in _TEXT_NAMES if isinstance(entry.get(name), str)), None)
    return None if text is None else _memory(text, entry)


def _lines(text: str) -> tuple[list[ImportedMemory], int]:
    kept = [line.strip() for line in text.splitlines()]
    return _collect(
        _memory(_DATE.sub("", _BULLET.sub("", line))) for line in kept if line and not _NOTHING.match(line)
    )


def _memory(text: str, known: dict[str, Any] | None = None) -> ImportedMemory | None:
    """With the other fields that are there, as far as they make sense."""
    said = dict(known or {})
    said["paused"] = said.get("status") == "paused"
    for name in ("created_at", "updated_at"):
        said[name] = _moment(said.get(name))
    wanted: dict[str, Any] = {"category": "person", "importance": "normal", "local_only": False, "expires_at": None}
    for name in (*wanted, "paused", "cues", "created_at", "updated_at"):
        value = said.get(name)
        if name == "expires_at" and not (isinstance(value, int) and value > now_ms()):
            continue
        try:
            ImportedMemory.model_validate({**wanted, "text": "x", name: value})
        except ValidationError:
            continue
        wanted[name] = value
    try:
        return ImportedMemory.model_validate({**wanted, "text": " ".join(text.split())})
    except ValidationError:
        return None


def _moment(value: object) -> int | None:
    """Milliseconds, seconds, or a written date. Nothing from before computers kept notes."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value).timestamp()
        except (ValueError, OverflowError, OSError):
            return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    ms = int(value if value > 1e11 else value * 1000)
    return ms if 0 < ms <= now_ms() else None
