"""Everything that is stored, as files that can be read without Argus."""

import asyncio
import json
import os
import re
import tempfile
import zipfile
from datetime import datetime
from functools import partial
from pathlib import Path, PurePath
from typing import Any

from pydantic import BaseModel

from . import choices, journal
from .agent import permissions, steps
from .chat import store as chat
from .chat.material import clock, where
from .chat.prompt import NAME
from .common import Connection
from .creator import character as creator
from .db import Database
from .files.store import FileStore
from .knowledge import notes, quizzes, sources
from .memory import transfer
from .memory.store import USUAL_POLICY
from .schemas import Conversation, GivenNote, GivenPage, GivenPassage, Message, Source, Step
from .skills import store as skills

_PREFIX = ".export-"

_README = f"""\
Everything {NAME} had stored when this file was made.

conversations/       one readable file for each conversation, as it was on screen
conversations.json   the same with all versions of every message
steps.json           what the assistant did: what it asked for, what came of it, and who allowed it
pictures/            pictures from the conversations
attachments/         the text of documents that were attached to messages
memory.json          memories with their history. The Memory section can read this file in again.
library/             the text of everything in the Learning Center
originals/           the files it came from, as far as they are kept. Of recordings: their sound
library.json         names, places on the web, settings, and which parts could not be read
learned.json         what was learned from it, by subject and topic, and the contradictions that were found
quizzes.json         quizzes with their questions, answers and results
skills.json          skills with all their versions and tests
assistant.json       character, rules, memory settings, permissions and opened folders
journal.json         every change to the assistant, and who made it

Times in the JSON files are milliseconds since 1970.
Files that the assistant wrote are not in here. They are in the folders that were opened for it, and in its own
folder "work" next to the database.


Bu yerda {NAME} saqlagan hamma narsa bor: suhbatlar, rasmlar, xotira, oʻquv markazi, qoidalar va jurnal.

Здесь всё, что хранил {NAME}: беседы, картинки, память, учебный центр, правила и журнал.
"""


def drop_leftovers(folder: Path) -> None:
    """Of an export that the server did not finish."""
    for path in folder.glob(f"{_PREFIX}*"):
        path.unlink(missing_ok=True)


async def export(database: Database, files: FileStore) -> Path:
    """Writes a zip file. Whoever asked for it deletes it afterwards."""
    return await asyncio.to_thread(_export, database, files)


def _export(database: Database, files: FileStore) -> Path:
    handle, name = tempfile.mkstemp(prefix=_PREFIX, suffix=".zip", dir=database.path.parent)
    os.close(handle)
    path = Path(name)
    try:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            _write(archive, database, files)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def _write(archive: zipfile.ZipFile, database: Database, files: FileStore) -> None:
    names = _Names()
    archive.writestr("README.txt", _README)
    # Each part is read on its own, so that nothing else has to wait for all of them.
    ids = database.run_now(_conversation_ids)
    with tempfile.TemporaryFile("w+", encoding="utf-8", dir=database.path.parent) as everything:
        before = "[\n"
        for conversation_id in ids:
            found = database.run_now(partial(_conversation, wanted=conversation_id))
            if found is None:
                continue  # Deleted a moment ago.
            shown, whole = found
            day = _moment(shown.created_at)[:10]
            archive.writestr(names.unused("conversations", f"{day} {shown.title}", ".md"), _markdown(shown))
            everything.write(before + whole.model_dump_json(indent=1))
            before = ",\n"
            _add_attachments(archive, whole, database, files)
        everything.write("\n]\n" if before == ",\n" else "[]\n")
        everything.seek(0)
        with archive.open("conversations.json", "w", force_zip64=True) as target:
            while piece := everything.read(1 << 20):
                target.write(piece.encode())
    _add_steps(archive, database)
    database.run_now(partial(_add_rest, archive, names))
    for source_id, name, original in database.run_now(sources.originals):
        path = database.path.parent / "library" / source_id / original
        if path.is_file():
            archive.write(path, names.unused("originals", PurePath(name).stem, path.suffix), zipfile.ZIP_STORED)


def _conversation_ids(db: Connection) -> list[str]:
    return [row["id"] for row in db.execute("SELECT id FROM conversations ORDER BY created_at, seq")]


def _conversation(db: Connection, wanted: str) -> tuple[Conversation, Conversation] | None:
    """As it was on screen, and with all versions."""
    if not db.execute("SELECT 1 FROM conversations WHERE id = ?", (wanted,)).fetchone():
        return None
    return chat.conversation(db, wanted), chat.everything_in(db, wanted)


def _add_steps(archive: zipfile.ZipFile, database: Database) -> None:
    with archive.open("steps.json", "w", force_zip64=True) as target:
        before, last = b"[\n", 0
        while True:
            found, last = database.run_now(partial(steps.in_full, after=last))
            if not found:
                break
            for step in found:
                target.write(before + step.model_dump_json(indent=1).encode())
                before = b",\n"
        target.write(b"\n]\n" if before == b",\n" else b"[]\n")


def _add_attachments(archive: zipfile.ZipFile, whole: Conversation, database: Database, files: FileStore) -> None:
    for file in {file.id: file for message in whole.messages for file in message.attachments}.values():
        if file.kind == "image":
            picture, _ = files.image_path(file.id)
            if f"pictures/{picture.name}" not in archive.NameToInfo:
                archive.write(picture, f"pictures/{picture.name}", zipfile.ZIP_STORED)
        else:
            text = database.run_now(partial(files.texts, ids=[file.id])).get(file.id, "")
            archive.writestr(f"attachments/{file.id} {_clean(file.name)}.txt", text)


def _add_rest(archive: zipfile.ZipFile, names: "_Names", db: Connection) -> None:
    archive.writestr("memory.json", _json(transfer.export(db)))
    library = sources.sources(db)
    for source in library:
        archive.writestr(names.unused("library", source.name, ".txt"), _source_text(db, source))
    archive.writestr("library.json", _json(library))
    learned = {"overview": notes.overview(db), "notes": notes.notes(db)}
    archive.writestr("learned.json", _json(learned))
    archive.writestr("quizzes.json", _json(quizzes.everything(db)))
    archive.writestr("skills.json", _json(skills.skills(db)))
    archive.writestr(
        "assistant.json",
        _json(
            {
                "character": creator.character(db),
                "rules": creator.rules(db),
                "memory": choices.read(db, USUAL_POLICY),
                "permissions": permissions.read(db),
                "folders": [dict(row) for row in db.execute("SELECT * FROM folders ORDER BY label")],
            }
        ),
    )
    archive.writestr("journal.json", _json(journal.page(db, None, limit=1_000_000).entries))
    journal.write(db, "user", "everything_exported")


def _source_text(db: Connection, source: Source) -> str:
    """The text with its places. In a recording and in a repository they are not in the text itself."""
    parts: list[str] = []
    path = page = None
    for passage in sources.read(db, source.id).passages:
        if passage.path is not None and passage.path != path:
            path = passage.path
            parts.append(f"\n===== {path} =====\n")
        if passage.page is not None and passage.page != page:
            page = passage.page
            parts.append(f"\n[Page {page}]\n")
        if passage.start_ms is not None:
            parts.append(f"[{clock(passage.start_ms)}] ")
        parts.append(passage.text)
    return "".join(parts).lstrip("\n")


def _json(value: object) -> str:
    def plain(item: object) -> Any:
        if isinstance(item, BaseModel):
            return item.model_dump()
        raise TypeError(type(item).__name__)

    return json.dumps(value, default=plain, ensure_ascii=False, indent=1) + "\n"


def _moment(ms: int) -> str:
    return f"{datetime.fromtimestamp(ms / 1000).astimezone():%Y-%m-%d %H:%M}"


def _markdown(conversation: Conversation) -> str:
    parts = [f"# {conversation.title}", *(_message(message) for message in conversation.messages)]
    return "\n\n".join(parts) + "\n"


def _message(message: Message) -> str:
    who = "You" if message.role == "user" else f"{NAME} ({message.model})"
    lines = [f"**{who}**, {_moment(message.created_at)}"]
    lines += [f"[{file.name}]" for file in message.attachments]
    lines.append("\n".join(_did(step) for step in message.steps))
    lines.append(message.content)
    if message.recalled:
        items: list[GivenPassage | GivenNote | GivenPage] = [
            *message.recalled.notes,
            *message.recalled.passages,
            *message.recalled.pages,
        ]
        given = {item.number: _place(item) for item in items}
        lines.append("\n".join(given[number] for number in sorted(given)))
    return "\n\n".join(line for line in lines if line)


def _did(step: Step) -> str:
    if step.tool == "said":
        return f"- You added: {step.about}"
    about = " ".join(step.about.split())
    return f"- {step.tool}" + (f": {about}" if about else "") + ("" if step.status == "done" else f" ({step.status})")


def _place(item: GivenPassage | GivenNote | GivenPage) -> str:
    if isinstance(item, GivenPage):
        return f"[{item.number}] {item.title}, {item.address}"
    return f"[{item.number}] " + ", ".join(part for part in (item.source or item.text, where(item)) if part)


def _clean(name: str) -> str:
    """Without the characters that Windows does not allow in names of files."""
    kept = re.sub(r'[\x00-\x1f<>:"/\\|?*]+', " ", name)
    return " ".join(kept.split()).replace(" .", ".")[:80].strip(" .") or "untitled"


class _Names:
    def __init__(self) -> None:
        self._used: set[str] = set()

    def unused(self, folder: str, name: str, suffix: str) -> str:
        name = _clean(name)
        number, wanted = 1, f"{folder}/{name}{suffix}"
        while wanted.lower() in self._used:
            number += 1
            wanted = f"{folder}/{name} ({number}){suffix}"
        self._used.add(wanted.lower())
        return wanted
