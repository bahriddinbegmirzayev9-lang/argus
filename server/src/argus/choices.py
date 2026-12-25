"""Settings of the assistant itself. Those of the interface stay in the browser."""

import json

from pydantic import BaseModel, ValidationError

from .common import Connection


def read[T: BaseModel](db: Connection, usual: T) -> T:
    """What was chosen, or the usual. A field that an older version did not know has its usual value."""
    row = db.execute("SELECT value FROM choices WHERE name = ?", (type(usual).__name__,)).fetchone()
    if row is None:
        return usual
    saved = json.loads(row["value"])
    known = {name: value for name, value in saved.items() if name in type(usual).model_fields}
    try:
        return type(usual).model_validate(usual.model_dump() | known)
    except ValidationError:
        return usual


def write(db: Connection, chosen: BaseModel) -> None:
    db.execute(
        "INSERT INTO choices (name, value) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value",
        (type(chosen).__name__, chosen.model_dump_json()),
    )
