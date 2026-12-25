"""Tools for the files in the folders that are open to the assistant.

Looking is free there. New files can simply be made. What the assistant did not make itself is changed only where the
user has allowed that for the whole folder, or says yes. Whatever is changed or deleted can be brought back.
"""

import asyncio
import fnmatch
import os
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher
from functools import partial
from itertools import islice
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from ..credentials import holds_secret
from ..db import Database
from ..difference import difference
from ..errors import AppError, ErrorCode
from ..files.extract import extract
from ..files.kinds import HEAD, recognise
from ..files.plain import decode_text
from ..schemas import DiffLine, FileChangeKind, Preview, Reason, Touched
from ..search import simplify
from .keeping import FileChange, Keeper, current, digest_of, is_own, note
from .places import HEAPS, Places, Spot, shown
from .tools import Arguments, Prepared, Result, Tool, Work, whole

_LARGEST_TEXT = 8 * 1024 * 1024
_LARGEST_DOCUMENT = 32 * 1024 * 1024
_MOST_ENTRIES = 300
_MOST_HITS = 60
#: When a file is not there: how many others are compared by name, and how many of them are named.
_MOST_COMPARED = 5000
_MOST_SIMILAR = 8
#: While looking for words in files: how long, and in how large files.
_SEARCH_SECONDS = 15.0
_LARGEST_SEARCHED = 2 * 1024 * 1024
_NOT_SHOWN = "[There seems to be a password or a key in this line, so it is not shown.]"

type FileName = Annotated[
    str, Field(min_length=1, max_length=1000, description='Folder and way, like "work/notes/plan.md"')
]


#: How models ask for everything there is, although every name begins with a folder.
_EVERYTHING = frozenset({".", "./", "/", "~", "*"})


class Listing(Arguments):
    folder: FileName
    pattern: Annotated[
        str | None, Field(max_length=100, description='Only names like this, such as "*.pdf", in all folders below')
    ] = None


class Search(Arguments):
    words: Annotated[
        str, Field(min_length=2, max_length=200, description="They have to stand in the name or the text")
    ]
    folder: Annotated[FileName | None, Field(description="null means all folders that are open to you")] = None


class FileToRead(Arguments):
    path: FileName
    from_line: Annotated[int, Field(ge=0, description="The first line is 1")] = 1


class FileToWrite(Arguments):
    path: FileName
    text: Annotated[str, Field(max_length=1_000_000, description="The whole content")]


class Replacement(Arguments):
    old: Annotated[
        str, Field(min_length=1, description="Exactly as it stands in the file. It has to occur only once")
    ]
    new: str


class FileToEdit(Arguments):
    path: FileName
    changes: Annotated[list[Replacement], Field(min_length=1, max_length=50)]


class Move(Arguments):
    path: FileName
    to: Annotated[FileName, Field(description="The new name, with its folder. Nothing may be there yet")]


class FilesToMove(Arguments):
    files: Annotated[list[Move], Field(min_length=1, max_length=100)]


class FilesToDelete(Arguments):
    paths: Annotated[list[FileName], Field(min_length=1, max_length=100)]


@dataclass(frozen=True, slots=True)
class _Text:
    text: str
    digest: str
    #: Whether it is a text file, which can be edited, or a document of which only the text can be read.
    plain: bool


def guard(work: Work, spot: Spot) -> None:
    """What only models on this computer may read is kept from others. Those that may are watched from then on."""
    if not spot.folder.local_only:
        return
    work.private = True
    if not work.model.local:
        raise AppError(
            403,
            ErrorCode.LOCAL_ONLY,
            f"Only models on this computer may read what is in {spot.folder.label}/. You are not one of them.",
        )


def touched(spot: Spot, change: FileChangeKind | None = None) -> Touched:
    return Touched(kind="file", name=spot.name, address=shown(spot.path), id=None, change=change)


def existing(spot: Spot) -> Path:
    if spot.path.is_dir():
        raise AppError(422, ErrorCode.BAD_ARGUMENTS, f"{spot.name} is a folder. Use list_files to see what is in it.")
    if not spot.path.is_file():
        raise AppError(404, ErrorCode.NOT_FOUND, f"There is no file {spot.name}.")
    return spot.path


def file_tools(database: Database, places: Places, keeper: Keeper) -> list[Tool[Any]]:
    def find(work: Work, name: str) -> Spot:
        spot = places.find(work.folders, name)
        guard(work, spot)
        return spot

    # Looking

    def list_all(work: Work, pattern: str | None) -> Prepared:
        """What is in all folders that this model may look into."""
        allowed = [folder for folder in work.folders if work.model.local or not folder.local_only]
        spots = [Spot(folder, folder.path) for folder in allowed if folder.present]

        async def act() -> Result:
            parts = []
            for spot in spots:
                guard(work, spot)
                parts.append(f"{spot.name}/\n{await asyncio.to_thread(_list, places, spot, pattern)}")
            return Result(
                "\n\n".join(parts),
                touched=[
                    Touched(kind="folder", name=s.name, address=shown(s.path), id=None, change=None) for s in spots
                ],
                material=True,
            )

        return Prepared(act, "look")

    async def list_files(work: Work, wanted: Listing) -> Prepared:
        if wanted.folder.strip() in _EVERYTHING:
            return list_all(work, wanted.pattern)
        spot = find(work, wanted.folder)

        async def act() -> Result:
            text = await asyncio.to_thread(_list, places, spot, wanted.pattern)
            here = Touched(kind="folder", name=spot.name, address=shown(spot.path), id=None, change=None)
            return Result(text, touched=[here], material=True)

        return Prepared(act, "look")

    async def find_files(work: Work, wanted: Search) -> Prepared:
        allowed = [
            folder for folder in work.folders if folder.present and (work.model.local or not folder.local_only)
        ]
        spots = [find(work, wanted.folder)] if wanted.folder else [Spot(folder, folder.path) for folder in allowed]

        async def act() -> Result:
            text, hits = await asyncio.to_thread(_find, places, spots, wanted.words, local=work.model.local)
            for hit in hits:
                guard(work, hit)
            return Result(text, touched=[touched(hit) for hit in hits[:12]], material=True)

        return Prepared(act, "look")

    async def read_file(work: Work, wanted: FileToRead) -> Prepared:
        spot = find(work, wanted.path)
        if not spot.path.exists():
            return Prepared(partial(_not_there, places, spot), "look")
        found = await _read(existing(spot))
        text = _part(found, max(1, wanted.from_line), work.room)
        # In the program's own code, what looks like a key is an example in a test.
        secret = not work.model.local and spot.folder.fixed is None and holds_secret(text)

        async def act() -> Result:
            return Result(f"{spot.name}\n{text}", touched=[touched(spot)], material=True)

        preview = _preview(paths=[(shown(spot.path), None)]) if secret else None
        return Prepared(act, "look", ["secret"] if secret else [], preview=preview)

    # Changing

    async def special(work: Work, spot: Spot, digest: str | None) -> list[Reason]:
        """What speaks against changing something that is there already."""
        if spot.folder.access == "read":
            raise AppError(403, ErrorCode.READ_ONLY, f"The user has opened {spot.folder.label}/ only for reading.")
        if spot.folder.fixed is not None and spot.folder.fixed(spot.path.relative_to(spot.folder.path).as_posix()):
            raise AppError(
                403,
                ErrorCode.READ_ONLY,
                f"{spot.name} is fixed: it stays as it is, and nothing new is added there. Leave it.",
            )
        if digest is None or spot.folder.own:
            return []
        if await database.run(lambda db: is_own(db, spot.path, digest)):
            return []
        reasons: list[Reason] = ["not_own"] if spot.folder.access == "add" else []
        if work.influenced:
            reasons.append("influenced")
        return reasons

    async def put(work: Work, spot: Spot, text: str) -> Prepared:
        """Makes a file, or puts another text into it."""
        before = await asyncio.to_thread(current, spot.path)
        if before is None and spot.path.exists():
            raise AppError(409, ErrorCode.ALREADY_THERE, f"{spot.name} is there already, and it is no file.")
        old = ""
        if before is not None:
            old = (await _read(spot.path)).text
            if old == text:
                raise AppError(409, ErrorCode.ALREADY_THERE, f"{spot.name} already says exactly this.")
            if old.strip() and not text.strip():
                # Small models delete files like this, and nobody would be asked.
                raise AppError(
                    422,
                    ErrorCode.BAD_ARGUMENTS,
                    f"This would leave nothing in {spot.name}. Deleting it takes delete_files. If you do not have "
                    "that, tell the user that a larger model can do it.",
                )
        lines, hidden = difference(old, text)

        async def act() -> Result:
            return await carry_out(work, [lambda: keeper.write(spot.path, text.encode(), before)], [spot])

        return Prepared(
            act,
            "make" if before is None else "change",
            await special(work, spot, before),
            spot.folder.label,
            _preview(paths=[(shown(spot.path), None)], lines=lines, hidden=hidden),
            leaves=not spot.folder.local_only,
        )

    async def write_file(work: Work, wanted: FileToWrite) -> Prepared:
        return await put(work, find(work, wanted.path), wanted.text)

    async def edit_file(work: Work, wanted: FileToEdit) -> Prepared:
        spot = find(work, wanted.path)
        found = await _read(existing(spot))
        if not found.plain:
            raise AppError(415, ErrorCode.FILE_UNSUPPORTED, "Only text files can be edited.")
        text = found.text
        for number, change in enumerate(wanted.changes, 1):
            times = text.count(change.old)
            if times != 1:
                why = "does not stand in the file" if not times else f"stands there {times} times, so it is not clear"
                raise AppError(422, ErrorCode.TEXT_NOT_FOUND, f'The "old" of change {number} {why}. Read it again.')
            text = text.replace(change.old, change.new)
        return await put(work, spot, text)

    async def move_files(work: Work, wanted: FilesToMove) -> Prepared:
        moves: list[tuple[Spot, Spot, str]] = []
        reasons: list[Reason] = []
        for move in wanted.files:
            source, target = find(work, move.path), find(work, move.to)
            if target.path.is_dir():
                target = Spot(target.folder, target.path / source.path.name)
            if target.path.exists() or any(target.path == other.path for _, other, _ in moves):
                raise AppError(409, ErrorCode.ALREADY_THERE, f"There is something at {target.name} already.")
            if target.folder.local_only != source.folder.local_only:
                raise AppError(403, ErrorCode.LOCAL_ONLY, "Private files stay in their folder.")
            digest = await asyncio.to_thread(digest_of, existing(source))
            reasons += await special(work, source, digest)
            await special(work, target, None)
            moves.append((source, target, digest))

        async def act() -> Result:
            return await carry_out(
                work,
                [_mover(keeper, source.path, target.path, digest) for source, target, digest in moves],
                [target for _, target, _ in moves],
            )

        return Prepared(
            act,
            "change",
            list(dict.fromkeys(reasons)),
            ", ".join(sorted({source.folder.label for source, _, _ in moves})),
            _preview(paths=[(shown(source.path), shown(target.path)) for source, target, _ in moves]),
        )

    async def delete_files(work: Work, wanted: FilesToDelete) -> Prepared:
        doomed: list[tuple[Spot, str]] = []
        for name in dict.fromkeys(wanted.paths):
            spot = find(work, name)
            digest = await asyncio.to_thread(digest_of, existing(spot))
            await special(work, spot, digest)
            doomed.append((spot, digest))

        async def act() -> Result:
            return await carry_out(
                work,
                [_remover(keeper, spot.path, digest) for spot, digest in doomed],
                [spot for spot, _ in doomed],
            )

        preview = _preview(paths=[(shown(spot.path), None) for spot, _ in doomed])
        # What is deleted in a copy of the program is still in the program.
        in_copy = all(spot.folder.fixed is not None for spot, _ in doomed)
        return Prepared(act, "change" if in_copy else "delete", (), "", preview)

    async def carry_out(work: Work, doings: Sequence[Callable[[], FileChange]], spots: Sequence[Spot]) -> Result:
        """One after the other. Each is written down as soon as it is done, whatever happens to the next one."""
        done: list[tuple[FileChange, Spot]] = []
        trouble = ""

        async def one(do: Callable[[], FileChange], spot: Spot) -> None:
            change = await asyncio.to_thread(do)
            done.append((change, spot))
            work.done.append(touched(spot, change.kind))
            await database.run(partial(note, step_id=work.step_id, changes=[change]))

        for do, spot in zip(doings, spots, strict=True):
            try:
                await whole(one(do, spot))
            except (AppError, OSError) as error:
                if not done:
                    raise
                trouble = f"\nThe next one failed, and the rest was not tried: {error}"
                break
        fine = [await asyncio.to_thread(keeper.is_done, change) for change, _ in done]
        lines = [f"{_DONE[change.kind]}: {spot.name}" for change, spot in done]
        checked = all(fine)
        lines.append("Checked: it is on the disk as it should be." if checked else "But the disk looks different.")
        return Result(
            "\n".join(lines) + trouble,
            touched=[touched(spot, change.kind) for change, spot in done],
            checked=checked,
            error=ErrorCode.INTERNAL if trouble else None,
        )

    return [
        Tool(
            name="list_files",
            effect="look",
            arguments=Listing,
            description="See what is in a folder: names, sizes and dates.",
            about=lambda wanted: wanted.folder + (f" ({wanted.pattern})" if wanted.pattern else ""),
            prepare=list_files,
        ),
        Tool(
            name="find_files",
            effect="look",
            arguments=Search,
            description="Look for files by words in their names or in their text.",
            about=lambda wanted: wanted.words,
            prepare=find_files,
        ),
        Tool(
            name="read_file",
            effect="look",
            arguments=FileToRead,
            description="Read a text file or the text of a document, such as PDF or Word.",
            about=lambda wanted: wanted.path,
            prepare=read_file,
            seconds=120,
        ),
        Tool(
            name="write_file",
            effect="change",
            arguments=FileToWrite,
            description="""Make a text file, such as Markdown, CSV, HTML or code, or write one anew. The folder work/
            is your own; use it unless the user names another place. Folders on the way are made too. To change a part
            of a file, use edit_file.""",
            about=lambda wanted: wanted.path,
            prepare=write_file,
        ),
        Tool(
            name="edit_file",
            effect="change",
            arguments=FileToEdit,
            description="Change parts of a text file. Read it first.",
            about=lambda wanted: wanted.path,
            prepare=edit_file,
        ),
        Tool(
            name="move_files",
            effect="change",
            arguments=FilesToMove,
            description="Move or rename files. Send all of them at once.",
            about=lambda wanted: ", ".join(move.path for move in wanted.files),
            prepare=move_files,
            seconds=300,
        ),
        Tool(
            name="delete_files",
            effect="delete",
            arguments=FilesToDelete,
            description="Delete files. The user is always asked. Send all of them at once.",
            about=lambda wanted: ", ".join(wanted.paths),
            prepare=delete_files,
            seconds=300,
        ),
    ]


_DONE: dict[FileChangeKind, str] = {
    "made": "Made",
    "changed": "Changed",
    "moved": "Moved to",
    "deleted": "Deleted, and kept so that the user can bring it back",
}


def _mover(keeper: Keeper, path: Path, target: Path, digest: str) -> Callable[[], FileChange]:
    return lambda: keeper.move(path, target, digest)


def _remover(keeper: Keeper, path: Path, digest: str) -> Callable[[], FileChange]:
    return lambda: keeper.delete(path, digest)


def _preview(*, paths: list[tuple[str, str | None]], lines: Sequence[DiffLine] = (), hidden: int = 0) -> Preview:
    return Preview(address=None, paths=paths, lines=list(lines), hidden=hidden, code=None, for_task=False)


async def _read(path: Path) -> _Text:
    """The text of a file, whatever kind it is."""

    def load() -> tuple[bytes, str]:
        size = path.stat().st_size
        with path.open("rb") as file:
            head = file.read(HEAD)
            kind = recognise(head)
            if kind in ("picture", "media", "unknown"):
                raise AppError(415, ErrorCode.FILE_UNSUPPORTED, f"{path.name} is neither text nor a document.")
            if size > (_LARGEST_TEXT if kind == "text" else _LARGEST_DOCUMENT):
                raise AppError(413, ErrorCode.FILE_TOO_LARGE, f"{path.name} is too large to be read.")
            return head + file.read(), digest_of(path)

    data, digest = await asyncio.to_thread(load)
    if not data or recognise(data[:HEAD]) == "text":
        text = decode_text(data)
        if text is None:
            raise AppError(415, ErrorCode.FILE_UNSUPPORTED, f"{path.name} is no text.")
        return _Text(text, digest, plain=text.encode() == data)
    found, _ = await extract(data)
    return _Text(found.get("text") or "", digest, plain=False)


def _part(found: _Text, start: int, room: int) -> str:
    """The lines from `start` on, as many as fit, and what else there is."""
    lines = found.text.splitlines()
    if not found.text.strip():
        return "[The file is empty.]" if found.plain else "[There is no text in this document. It may be a scan.]"
    if start > len(lines):
        raise AppError(422, ErrorCode.BAD_ARGUMENTS, f"The file has only {len(lines)} lines.")
    kept: list[str] = []
    for line in lines[start - 1 :]:
        if len(line) + 1 > room:
            if not kept:
                kept.append(f"{line[:room]} [This line is cut. It has {len(line)} characters.]")
            break
        room -= len(line) + 1
        kept.append(line)
    end = start + len(kept) - 1
    about = f"[Lines {start} to {end} of {len(lines)}]" if (start, end) != (1, len(lines)) else ""
    more = f"\n[To go on, set from_line to {end + 1}.]" if end < len(lines) else ""
    return "\n".join([about, *kept]).lstrip("\n") + more


def _walk(places: Places, spot: Spot) -> Iterator[Spot]:
    """All files below a place, nearest first. Hidden ones, heaps, and links that lead away are left out."""
    waiting = [spot.path]
    while waiting:
        folder = waiting.pop(0)
        try:
            entries = sorted(os.scandir(folder), key=lambda entry: entry.name.casefold())
        except OSError:
            continue
        for entry in entries:
            path = Path(entry.path)
            if entry.name.startswith(".") or not places.allows(spot.folder, path):
                continue
            if entry.is_dir(follow_symlinks=False):
                if entry.name not in HEAPS:
                    waiting.append(path)
            elif entry.is_file():
                yield Spot(spot.folder, path)


def _similar(places: Places, spot: Spot) -> list[Spot]:
    """Files with a name like that of one that is not there. Those beside it come first if they are as similar."""
    wanted = simplify(spot.path.name)

    def likeness(one: Spot) -> float:
        beside = 0.2 if one.path.parent == spot.path.parent else 0.0
        return beside + SequenceMatcher(None, wanted, simplify(one.path.name)).ratio()

    below = islice(_walk(places, Spot(spot.folder, spot.folder.path)), _MOST_COMPARED)
    return sorted(below, key=likeness, reverse=True)[:_MOST_SIMILAR]


async def _not_there(places: Places, spot: Spot) -> Result:
    """Names are often guessed. What there is instead saves a step, and a second guess."""
    missing = f"It failed: There is no file {spot.name}."
    similar = await asyncio.to_thread(lambda: "\n".join(map(_entry, _similar(places, spot))))
    if not similar:
        return Result(missing, error=ErrorCode.NOT_FOUND)
    # The names were given by others, so they are material.
    missing += " Perhaps it is one of these. If not, use find_files."
    return Result(similar, error=ErrorCode.NOT_FOUND, note=missing, material=True)


def _list(places: Places, spot: Spot, pattern: str | None) -> str:
    if spot.path.is_file():
        return _entry(spot)
    if not spot.path.is_dir():
        raise AppError(404, ErrorCode.NOT_FOUND, f"There is no folder {spot.name}.")
    lines: list[str] = []
    late = False
    if pattern:
        wanted = simplify(pattern)
        ends = time.monotonic() + _SEARCH_SECONDS
        for found in _walk(places, spot):
            if fnmatch.fnmatchcase(simplify(found.path.name), wanted):
                lines.append(_entry(found))
            late = time.monotonic() > ends
            if late or len(lines) > _MOST_ENTRIES:
                break
    else:
        entries = sorted(os.scandir(spot.path), key=lambda entry: (not entry.is_dir(), entry.name.casefold()))
        for entry in entries:
            path = Path(entry.path)
            if entry.name.startswith(".") or not places.allows(spot.folder, path):
                continue
            here = Spot(spot.folder, path)
            lines.append(f"{here.name}/" if entry.is_dir() else _entry(here))
    if not lines and not late:
        return "There is nothing like this." if pattern else "The folder is empty."
    more = f"\n[Only the first {_MOST_ENTRIES} are shown.]" if len(lines) > _MOST_ENTRIES else _ENDED if late else ""
    return "\n".join(lines[:_MOST_ENTRIES]) + more


_ENDED = "\n[There may be more: the search was ended early. Name a folder further in to look there.]"


def _entry(spot: Spot) -> str:
    about = spot.path.stat()
    size = about.st_size
    amount = (
        f"{size} bytes"
        if size < 1024
        else f"{size / 1024:.0f} KB"
        if size < 1 << 20
        else f"{size / (1 << 20):.1f} MB"
    )
    return f"{spot.name}  ({amount}, {datetime.fromtimestamp(about.st_mtime).astimezone():%Y-%m-%d %H:%M})"


def _find(places: Places, spots: Sequence[Spot], words: str, *, local: bool) -> tuple[str, list[Spot]]:
    """Files in whose name or text all the words stand. `local`: whoever reads this does so on this computer."""
    wanted = simplify(words).split()
    ends = time.monotonic() + _SEARCH_SECONDS
    lines: list[str] = []
    hits: list[Spot] = []
    looked = 0
    late = False
    for spot in (found for start in spots for found in _walk(places, start)):
        if time.monotonic() > ends or len(hits) >= _MOST_HITS:
            late = True
            break
        looked += 1
        if all(word in simplify(spot.path.name) for word in wanted):
            hits.append(spot)
            lines.append(_entry(spot))
            continue
        if (place := _line_with(spot.path, wanted)) is not None:
            hits.append(spot)
            line = _NOT_SHOWN if not local and holds_secret(place[1]) else place[1]
            lines.append(f"{_entry(spot)}\n    line {place[0]}: {line}")
    if not lines:
        lines.append(f"Nothing was found in {looked} files. Only text files are looked into, not PDF or Word.")
    return "\n".join(lines) + (_ENDED if late else ""), hits


def _line_with(path: Path, wanted: Sequence[str]) -> tuple[int, str] | None:
    """The line in which most of the words stand, if all of them stand somewhere in the text."""
    try:
        if path.stat().st_size > _LARGEST_SEARCHED:
            return None
        text = decode_text(path.read_bytes())
    except OSError:
        return None
    if text is None or not all(word in simplify(text) for word in wanted):
        return None
    lines = text.splitlines()
    counts = [sum(word in plain for word in wanted) for plain in map(simplify, lines)]
    best = max(range(len(lines)), key=lambda index: counts[index])
    return best + 1, " ".join(lines[best].split())[:200]
