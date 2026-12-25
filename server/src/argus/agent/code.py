"""A tool that runs programs which a model has written.

They run in a place of their own: without the internet, without the user's files except copies of those that were
named, and with limits for time, memory and what they write. Without bubblewrap there is no such place, and then there
is no such tool.
"""

import asyncio
import os
import shutil
import stat
import sys
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import nullcontext, suppress
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field

from .. import sandbox
from ..common import new_id, redact
from ..credentials import holds_secret
from ..db import Database
from ..desktop.hand import Hand
from ..errors import AppError, ErrorCode
from ..files.plain import decode_text
from ..schemas import Effect, Preview
from .files import FileName, existing, guard, touched
from .keeping import Keeper, current, is_own, note
from .places import OWN_LABEL, Folder, Places, Spot, is_proper, shown
from .tools import Arguments, Prepared, Result, Tool, Work, cut, whole

SECONDS = 60
_MEMORY = 2 * 1024**3
_MOST_OUTPUT = 1024 * 1024
_LARGEST_FILE = 64 * 1024 * 1024
_MOST_FILES = 20
#: How much may lie in the folder of a program, and how often that is looked at.
_FULL = 1024**3
_LOOK_EVERY = 0.5
#: Also counts threads, of which numpy has a few.
_MOST_PROCESSES = 200
_LARGEST_INPUT = 256 * 1024 * 1024
#: What the folder is called for the program, so that it does not learn where it really is.
_ROOM = "/work"
type Language = Literal["python", "shell"]
#: What a program is called in its folder.
_MAIN: dict[Language, str] = {"python": "main.py", "shell": "main.sh"}


class Program(Arguments):
    code: Annotated[str, Field(min_length=1, max_length=100_000)]
    files: list[FileName] = Field(
        default_factory=list,
        max_length=10,
        description="Files that it reads. They lie beside it, by their last names",
    )


@dataclass(frozen=True, slots=True)
class Outside:
    """For a command that runs with the user's own rights instead of apart from everything else."""

    #: Files and folders that it must not see.
    hidden: Sequence[Path]
    emptied: Sequence[Path]
    environment: Mapping[str, str]
    network: bool
    hand: Hand
    #: How far it reaches, see `sandbox.with_own_rights`.
    reach: sandbox.Reach = "files"
    #: Run as the administrator. Then nothing is hidden from it, and the system asks for the user's password first.
    admin: bool = False


@dataclass(slots=True)
class Ran:
    code: int = 0
    output: str = ""
    errors: str = ""
    #: What it has made: names inside of its folder.
    made: list[Path] = field(default_factory=list)
    late: bool = False


async def run_apart(
    folder: Path,
    code: str,
    *,
    seconds: int = SECONDS,
    stdin: bytes | None = None,
    language: Language = "python",
    outside: Outside | None = None,
) -> Ran:
    """Runs a program in a folder that has its input and will have what it makes."""
    if not sandbox.available():
        raise AppError(503, ErrorCode.NO_SANDBOX, "Programs can only be run with bubblewrap, which is not installed.")
    main = _MAIN[language]
    await asyncio.to_thread((folder / main).write_text, code, "utf-8")
    before = {path.relative_to(folder) for path in await asyncio.to_thread(lambda: list(folder.rglob("*")))}
    inner = [sys.executable, "-I", "-u", main] if language == "python" else ["bash", "--noprofile", "--norc", main]
    ran = Ran()
    errors: list[bytes] = []

    async def run() -> sandbox.Ended:
        if outside is None:
            command = sandbox.apart(
                inner,
                see=sandbox.python_paths(),
                room=(folder, _ROOM),
                memory=_MEMORY,
                seconds=seconds * sandbox.cores(),
                largest=_FULL // 4,
                processes=_MOST_PROCESSES,
            )
            return await sandbox.run(command, patience=seconds, stdin=stdin, on_note=errors.append, most=_MOST_OUTPUT)
        if outside.admin:
            return await sandbox.run(
                sandbox.as_administrator(code, seconds),
                patience=seconds,
                on_note=errors.append,
                most=_MOST_OUTPUT,
                environment=outside.environment,
                own_rights=True,
                watched=True,
            )
        return await sandbox.run_with_own_rights(
            inner,
            emptied=outside.emptied,
            hidden=outside.hidden,
            room=folder,
            network=outside.network,
            reach=outside.reach,
            patience=seconds,
            environment=outside.environment,
            on_note=errors.append,
            most=_MOST_OUTPUT,
        )

    try:
        async with asyncio.TaskGroup() as group:
            watch = group.create_task(_keep_small(folder))
            ended = await run()
            watch.cancel()
        ran.code, ran.output = ended.code, _readable(ended.output)
    except* sandbox.TookTooLong:
        ran.late = True
    except* sandbox.TooMuchOutput:
        raise AppError(422, ErrorCode.PROGRAM_FAILED, "It wrote far too much. Print only what matters.") from None
    ran.errors = _readable(b"".join(errors)[-20_000:])
    ran.made = await asyncio.to_thread(_made, folder, before)
    return ran


async def _keep_small(folder: Path) -> None:
    """Ends a program that would fill the disk."""

    def size() -> int:
        found = 0
        for place, _, names in os.walk(folder):
            for name in names:
                with suppress(OSError):
                    found += Path(place, name).lstat().st_size
        return found

    while True:
        await asyncio.sleep(_LOOK_EVERY)
        if await asyncio.to_thread(size) > _FULL:
            raise sandbox.TooMuchOutput


def _readable(output: bytes) -> str:
    """Without the places on this computer that stand in the messages of Python."""
    return redact(output.decode("utf-8", "replace").replace(str(Path.home()), "~")).strip()


def _made(folder: Path, before: set[Path]) -> list[Path]:
    """Ordinary files that are new. Links could lead anywhere, so they do not count."""
    found = []
    for place, folders, names in os.walk(folder):
        folders[:] = [name for name in folders if not name.startswith(".")]
        for name in names:
            path = Path(place, name)
            inner = path.relative_to(folder)
            if inner in before or name.startswith(".") or not is_proper(inner):
                continue
            about = path.lstat()
            if stat.S_ISREG(about.st_mode) and about.st_size <= _LARGEST_FILE:
                found.append(inner)
    return sorted(found)[:_MOST_FILES]


def copies(work: Work, places: Places, names: Sequence[str]) -> list[Spot]:
    """The files that a program is to get, if it may have them."""
    spots = []
    for name in dict.fromkeys(names):
        spot = places.find(work.folders, name)
        guard(work, spot)
        existing(spot)
        spots.append(spot)
    last = [spot.path.name for spot in spots]
    if len(set(last)) != len(last) or set(_MAIN.values()) & set(last):
        raise AppError(422, ErrorCode.BAD_ARGUMENTS, "Every file needs a name of its own.")
    return spots


@dataclass(frozen=True, slots=True)
class Runner:
    """Runs programs for an answer, and keeps what they make."""

    database: Database
    keeper: Keeper
    #: Where the programs get their folders.
    rooms: Path

    async def prepare(
        self,
        work: Work,
        code: str,
        spots: Sequence[Spot],
        *,
        stdin: bytes | None = None,
        keeps: bool = True,
        before: Callable[[], Awaitable[object]] | None = None,
        note: str = "",
        language: Language = "python",
        seconds: int = SECONDS,
        outside: Outside | None = None,
        also_shown: str = "",
    ) -> Prepared:
        """`before` is done first. `note` is told to the model together with what the program says.

        `also_shown` is what the user has to see besides the program itself before they allow it.
        """
        secret = not work.model.local and await asyncio.to_thread(_any_secret, spots)

        async def act() -> Result:
            if before is not None:
                await before()
            room = self.rooms / new_id()
            looks = outside is not None and outside.reach in ("closed", "looks")
            await asyncio.to_thread(_furnish, room, spots)
            try:
                # What can only look does nothing that the user could have meant to do themselves.
                acts = outside is not None and not looks
                with outside.hand.using() if outside and acts else nullcontext():
                    ran = await run_apart(
                        room, code, seconds=seconds, stdin=stdin, language=language, outside=outside
                    )
                kept = [await whole(self._keep(work, room / inner, inner)) for inner in ran.made if keeps]
            finally:
                await asyncio.to_thread(shutil.rmtree, room, ignore_errors=True)
            return replace(_told(work, ran, kept, seconds, looks=looks), note=note)

        preview = Preview(
            address=None,
            paths=[(shown(spot.path), None) for spot in spots],
            lines=[],
            hidden=0,
            # What it is given is a part of what it does.
            code=(code if stdin is None else f"# {stdin.decode()}\n\n{code}") + also_shown,
            for_task=False,
        )
        effect: Effect = "command" if outside else "run"
        return Prepared(act, effect, ["secret"] if secret else [], "", preview, leaves=True)

    async def _keep(self, work: Work, path: Path, inner: Path) -> Spot:
        """Puts what a program has made into the assistant's own folder."""
        folder = next(folder for folder in work.folders if folder.own)
        target, before = await self._free_place(folder, inner)
        change = await asyncio.to_thread(lambda: self.keeper.write(target, path.read_bytes(), before))
        spot = Spot(folder, target)
        work.done.append(touched(spot, change.kind))
        await self.database.run(partial(note, step_id=work.step_id, changes=[change]))
        return spot

    async def _free_place(self, folder: Folder, inner: Path) -> tuple[Path, str | None]:
        """Where nothing of the user's is: what the assistant itself has made there before can be replaced."""
        number, target = 1, folder.path / inner
        while True:
            before = await asyncio.to_thread(current, target)
            taken = before is not None or await asyncio.to_thread(target.exists)
            if not taken or await self.database.run(partial(is_own, path=target, digest=before)):
                return target, before
            number += 1
            target = (folder.path / inner).with_stem(f"{inner.stem} {number}")


def code_tools(runner: Runner, places: Places) -> list[Tool[Any]]:
    async def run_python(work: Work, wanted: Program) -> Prepared:
        return await runner.prepare(work, wanted.code, copies(work, places, wanted.files))

    return [
        Tool(
            name="run_python",
            effect="run",
            arguments=Program,
            description=f"""Run a Python 3 program that you write, for calculations and for work on data. It runs
            apart from everything else: no internet, and no files but copies of those you name. It has the standard
            library, numpy and Pillow. Print what you want to know. What it writes into its own folder is kept in
            {OWN_LABEL}/. It may take {SECONDS} seconds.""",
            about=lambda wanted: _first_line(wanted.code),
            prepare=run_python,
            seconds=SECONDS + 30,
        )
    ]


def _first_line(code: str) -> str:
    """What a program says about itself at its beginning, or else the first line that does something."""
    lines = [line.strip() for line in code.splitlines()]
    telling = [line.strip("#\"' ") for line in lines if not line.startswith(("import ", "from ", "#!", "# -*-"))]
    return next(filter(None, telling), "") or next(filter(None, lines), "")


def _furnish(room: Path, spots: Sequence[Spot]) -> None:
    room.mkdir(parents=True, mode=0o700)
    if sum(spot.path.stat().st_size for spot in spots) > _LARGEST_INPUT:
        raise AppError(413, ErrorCode.FILE_TOO_LARGE, "Together these files are too large.")
    for spot in spots:
        shutil.copyfile(spot.path, room / spot.path.name)


def _any_secret(spots: Sequence[Spot]) -> bool:
    for spot in spots:
        with suppress(OSError):
            text = decode_text(spot.path.read_bytes()[:1_000_000])
            if text and holds_secret(text):
                return True
    return False


def _told(work: Work, ran: Ran, kept: Sequence[Spot], seconds: int, *, looks: bool = False) -> Result:
    parts = []
    # Many commands that look for something end like this if it is not there, and that is an answer as well.
    absent = looks and not ran.late and 0 < ran.code < 124 and not ran.errors
    if ran.late:
        parts.append(f"It was ended after {seconds} seconds.")
    elif absent:
        parts.append(
            f"It ended with code {ran.code}. For which, grep and others this means that something is not there."
        )
    elif ran.code:
        parts.append(f"It failed with code {ran.code}.")
    if ran.output:
        parts.append(f"Output:\n{cut(ran.output, work.room)}")
    if ran.errors:
        parts.append(f"Messages:\n{ran.errors[-4000:]}")
    if kept:
        parts.append("Kept: " + ", ".join(spot.name for spot in kept))
    if not parts:
        parts.append("It ended without any output. Print what you want to know.")
    fine = absent or (not ran.late and ran.code == 0)
    return Result(
        "\n\n".join(parts),
        touched=list(work.done),
        checked=None if absent else fine,
        material=True,
        error=None if fine else ErrorCode.PROGRAM_FAILED,
    )
