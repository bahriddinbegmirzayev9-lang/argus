"""Runs programs that handle untrusted data, apart from everything else on this computer.

Readers of documents, videos and web pages are a common way into a computer. So they run with bubblewrap, in a
place of their own: they see the programs under /usr and the files they are given, but nothing of the user's, and
no network unless their work is to fetch something. If bubblewrap is not installed they still run as a process of
their own, without this server's environment and with limits.
"""

import asyncio
import errno
import json
import os
import platform
import shutil
import signal
import socket
import struct
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import BinaryIO, Literal

_BWRAP = shutil.which("bwrap", path="/usr/bin:/bin")
_PRLIMIT = shutil.which("prlimit", path="/usr/bin:/bin")
#: The longest line a program may write, and the most it may write in all.
_LONGEST_LINE = 64 * 1024 * 1024
MOST_OUTPUT = 256 * 1024 * 1024
#: How large /tmp may become for a program without a limit for its memory.
_TEMPORARY = 2 * 1024**3

#: The programs that run with the user's rights now, and the places in which such programs were left running: the
#: numbers of their views of the files, which nobody can leave without being the administrator.
_OUTSIDE: set[int] = set()
_LEFT: set[int] = set()

#: What programs need besides /usr. Missing ones are left out.
_ALWAYS = ("/etc/ld.so.cache", "/etc/alternatives", "/etc/fonts", "/sys/devices/system/cpu")
_FOR_NETWORK = (
    "/etc/resolv.conf",
    "/run/systemd/resolve",
    "/etc/hosts",
    "/etc/nsswitch.conf",
    "/etc/ssl",
    "/etc/ca-certificates",
    "/etc/pki",
)


class TookTooLong(Exception):
    """A program was ended because it reached its time limit."""


class TooMuchOutput(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Ended:
    code: int
    output: bytes


#: How far a command with the user's rights reaches. The kernel sees to that, whatever the command says.
#:
#: closed: it can write nowhere but in its room, and sees files, but no network, no device and no other program.
#: looks: it can write nowhere either, but sees the network, the devices and the other programs.
#: files: it can write wherever the user can. What it has started ends with it.
#: programs: also what runs beside it. It can end that, or leave something running.
type Reach = Literal["closed", "looks", "files", "programs"]


def available() -> bool:
    return _BWRAP is not None


@cache
def _understands(option: str) -> bool:
    """Older versions of bubblewrap do not know everything."""
    if _BWRAP is None:
        return False
    answer = subprocess.run([_BWRAP, "--help"], capture_output=True, text=True, timeout=10, check=False)  # noqa: S603
    return option in answer.stdout + answer.stderr


def python_paths() -> list[Path]:
    """What a program written in Python needs to see: the interpreter, its packages, and this one."""
    here = Path(__file__).resolve().parents[1]
    interpreter = Path(sys.executable).resolve().parents[1]
    found = [Path(sys.prefix), Path(sys.base_prefix), Path(sys.base_prefix).resolve(), interpreter, here]
    return list(dict.fromkeys(path for path in found if not path.is_relative_to("/usr")))


def python(module: str, *arguments: str) -> list[str]:
    return [sys.executable, "-I", "-m", module, *arguments]


def apart(
    command: Sequence[str | Path],
    *,
    see: Iterable[Path] = (),
    write: Path | None = None,
    room: tuple[Path, str] | None = None,
    network: bool = False,
    memory: int | None = None,
    seconds: int | None = None,
    largest: int | None = None,
    processes: int | None = None,
    stand_ins: Mapping[Path, Path] | None = None,
    empty: Iterable[Path] = (),
    programs: Iterable[Path] = (),
    nested: bool = False,
    temporary: int = _TEMPORARY,
) -> list[str]:
    """The command that runs another one apart. It sees the paths in `see`, and may only write into `write`.

    `room` is a folder for it to work in, and the name under which it finds it there. `seconds` are those of the
    processor, for all threads together. `largest` is for each file that it writes, `processes` also counts threads.

    `stand_ins`: folders that it finds in the place of others, and may change. `empty`: folders that are empty at
    first, and gone afterwards. `programs`: where it finds more programs. `nested`: whether it may use a sandbox
    itself. `temporary`: how large its /tmp may become if there is no limit for its memory.
    """
    chosen = {"as": memory, "cpu": seconds, "fsize": largest, "nproc": processes}
    limits = [f"--{name}={value}" for name, value in chosen.items() if value]
    if limits:
        limits = [_PRLIMIT, "--core=0", *limits, "--"] if _PRLIMIT is not None else []
    inner = [*limits, *map(str, command)]
    if _BWRAP is None:
        return inner
    outer = [_BWRAP, "--unshare-all", "--die-with-parent", "--new-session", "--clearenv"]
    outer += ["--setenv", "PATH", ":".join([*map(str, programs), "/usr/bin"]), "--setenv", "LANG", "C.UTF-8"]
    outer += ["--setenv", "HOME", "/tmp"]  # noqa: S108
    outer += ["--setenv", "OPENBLAS_NUM_THREADS", str(cores())]
    outer += ["--proc", "/proc", "--dev", "/dev", "--ro-bind", "/usr", "/usr"]
    # What lies in /tmp is in the memory of this computer.
    outer += ["--size", str(memory or temporary), "--tmpfs", "/tmp"]  # noqa: S108
    if not nested and _understands("--disable-userns"):
        # Without rights of its own inside, there is less of the system that a program could try to break.
        outer += ["--unshare-user", "--disable-userns"]
    for name in ("bin", "sbin", "lib", "lib32", "lib64"):
        path = Path("/", name)
        if path.is_symlink():
            outer += ["--symlink", str(path.readlink()), str(path)]
        elif path.is_dir():
            outer += ["--ro-bind", str(path), str(path)]
    for place in (*_ALWAYS, *(_FOR_NETWORK if network else ())):
        outer += ["--ro-bind-try", place, place]
    if network:
        outer.append("--share-net")
    for place_inside, folder in (stand_ins or {}).items():
        outer += ["--bind", str(folder), str(place_inside)]
    for path in see:
        outer += ["--ro-bind", str(path), str(path)]
    for path in empty:
        outer += ["--tmpfs", str(path)]
    if write is not None:
        outer += ["--bind", str(write), str(write)]
    if room is not None:
        outer += ["--bind", str(room[0]), room[1]]
    return [*outer, "--chdir", room[1] if room else "/", "--", *inner]


_PUT_AWAY = "/var/tmp"  # noqa: S108 - an empty one of its own
#: How the kernel tells computers apart, and the number of the call that opens a way to others there.
_KERNELS = {"x86_64": (0xC000003E, 41), "aarch64": (0xC00000B7, 198)}
_IO_URING, _OTHER_NUMBERS = 425, 0x40000000


def can_close() -> bool:
    """Whether a command can be kept from every other program."""
    return _BWRAP is not None and platform.machine() in _KERNELS


def _no_way_to_programs() -> bytes:
    """Rules for the kernel (seccomp): whoever runs under them can open no connection to another program here.

    A folder that can only be read does not keep anybody from that. Docker, the sound, the screen and what keeps
    passwords all listen in such places.
    """
    here, opens = _KERNELS[platform.machine()]
    load, equal, at_least, end = 0x20, 0x15, 0x35, 0x06
    fail, go_on = 0x00050000, 0x7FFF0000
    rules = [
        (load, 0, 0, 4),  # For which kind of computer the program was made.
        (equal, 1, 0, here),
        (end, 0, 0, fail | errno.EACCES),
        (load, 0, 0, 0),  # Which call it is.
        (at_least, 0, 1, _OTHER_NUMBERS),  # The same calls have other numbers there.
        (end, 0, 0, fail | errno.EACCES),
        (equal, 0, 1, _IO_URING),  # It could do the same without the call.
        (end, 0, 0, fail | errno.ENOSYS),
        (equal, 0, 3, opens),
        (load, 0, 0, 16),  # To whom.
        (equal, 0, 1, socket.AF_UNIX),
        (end, 0, 0, fail | errno.EACCES),
        (end, 0, 0, go_on),
    ]
    return b"".join(struct.pack("=HBBI", *rule) for rule in rules)


def _note_place(told: int) -> None:
    """Remembers where a command has run, if it has left something running there. `told`: what bubblewrap says."""
    os.set_blocking(told, False)
    with suppress(OSError, ValueError, KeyError):
        _LEFT.add(int(json.loads(os.read(told, 4096))["mnt-namespace"]))
        _still_there()


def _still_there() -> list[Path]:
    """The programs that commands have left running. Forgets the places in which there is none any more."""
    found: dict[int, list[Path]] = {}
    for place in Path("/proc").glob("[0-9]*"):
        with suppress(OSError):  # Those of others cannot be looked at.
            if (inside := (place / "ns" / "mnt").stat().st_ino) in _LEFT:
                found.setdefault(inside, []).append(place)
    _LEFT.intersection_update(found)
    return [place for places in found.values() for place in places]


def with_own_rights(
    command: Sequence[str],
    *,
    emptied: Iterable[Path],
    hidden: Iterable[Path],
    room: Path,
    network: bool,
    reach: Reach,
    pipe: int,
) -> list[str]:
    """The command that runs another one on the real computer, as the user could.

    It sees everything but what is `hidden` (files) or `emptied` (folders), and starts in `room`. The system gives it
    no more rights than it begins with, so it cannot become the administrator. Through `pipe`, bubblewrap reads the
    rules for a closed command, and says about others where they run.
    """
    if _BWRAP is None:
        raise RuntimeError("bubblewrap is missing")
    outer = [_BWRAP, "--die-with-parent", "--new-session"]
    if reach in ("closed", "looks"):
        outer = low_priority([*outer, "--ro-bind", "/", "/", "--unshare-ipc"])
        # What it wants to put away for a moment.
        outer += ["--tmpfs", _PUT_AWAY, "--setenv", "TMPDIR", _PUT_AWAY]
    if reach == "closed":
        outer += ["--dev", "/dev", "--proc", "/proc", "--seccomp", str(pipe)]
    else:
        outer += ["--dev-bind", *(("/dev", "/dev") if reach == "looks" else ("/", "/"))]
    if reach == "programs":
        outer += ["--info-fd", str(pipe)]
    else:
        outer.append("--unshare-pid")
    if not network or reach == "closed":
        outer.append("--unshare-net")
    for folder in emptied:
        outer += ["--tmpfs", str(folder)]
    outer += ["--bind", str(room), str(room)]
    for file in hidden:
        outer += ["--ro-bind", "/dev/null", str(file)]
    return [*outer, "--chdir", str(room), "--", *command]


#: Asks the user for their password in a window of the system, and runs something as the administrator then.
_PKEXEC = shutil.which("pkexec")
#: The administrator's programs cannot be ended from here. So they end themselves when their input is closed, which
#: happens when somebody presses stop, when it takes too long, and when this server is gone.
_WATCHED = """
exec 3<&0 </dev/null
export DEBIAN_FRONTEND=noninteractive
timeout --kill-after=5 "$1" bash --noprofile --norc -c "$2" 3<&- &
work=$!
{ while read -r -u 3 _; do :; done; kill -TERM "$work"; } >/dev/null 2>&1 &
watch=$!
exec 3<&-
wait "$work"
code=$?
kill "$watch" 2>/dev/null
exit "$code"
"""


def as_administrator(code: str, seconds: int) -> list[str]:
    """The command that runs a script with all rights, once the user has typed their password for it.

    The script is a part of the command. In a file, somebody could change it after the user has seen it.
    """
    if _PKEXEC is None:
        raise RuntimeError("pkexec is missing")
    return [_PKEXEC, "bash", "--noprofile", "--norc", "-c", _WATCHED, "argus", str(seconds), code]


def has_administrator() -> bool:
    return _PKEXEC is not None


async def run(
    command: Sequence[str],
    *,
    patience: float,
    stdin: BinaryIO | bytes | None = None,
    on_line: Callable[[bytes], None] | None = None,
    on_note: Callable[[bytes], None] | None = None,
    most: int = MOST_OUTPUT,
    environment: Mapping[str, str] | None = None,
    own_rights: bool = False,
    watched: bool = False,
    passing: Sequence[int] = (),
) -> Ended:
    """Runs a command to its end. Its lines go to `on_line` as they come, if there is one, or else are collected.

    `on_note` gets the lines that it writes to its error output. `environment` is all that it learns of this one.
    `own_rights`: it does not run apart, so what it asks this server for is refused. `watched`: its input stays open
    until it has ended. Whoever is cancelled while waiting here ends the program too.
    """
    given: int | BinaryIO = asyncio.subprocess.PIPE
    if not watched and not isinstance(stdin, bytes):
        given = stdin or asyncio.subprocess.DEVNULL
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=given,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE if on_note else asyncio.subprocess.DEVNULL,
        env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", **(environment or {})},
        cwd="/",
        limit=_LONGEST_LINE,
        # With a group of its own, everything that it starts can be ended together with it.
        start_new_session=True,
        pass_fds=passing,
    )
    collected = bytearray()
    if own_rights:
        _OUTSIDE.add(process.pid)

    async def feed() -> None:
        if isinstance(stdin, bytes) and process.stdin is not None:
            try:
                process.stdin.write(stdin)
                await process.stdin.drain()
            except (BrokenPipeError, ConnectionResetError):
                pass  # It knew enough before the end.
            finally:
                process.stdin.close()

    async def read(stream: asyncio.StreamReader | None, take: Callable[[bytes], None] | None) -> None:
        if stream is None:
            return
        if take is not None:
            async for line in stream:
                take(line)
            return
        while piece := await stream.read(1 << 20):
            collected.extend(piece)
            if len(collected) > most:
                raise TooMuchOutput

    tasks = [
        asyncio.create_task(work) for work in (feed(), read(process.stdout, on_line), read(process.stderr, on_note))
    ]
    try:
        async with asyncio.timeout(patience):
            await asyncio.gather(*tasks)
            code = await process.wait()
    except BaseException as error:
        await _end(process, tasks)
        if isinstance(error, TimeoutError):
            raise TookTooLong from None
        raise
    finally:
        _OUTSIDE.discard(process.pid)
    return Ended(code, bytes(collected))


async def run_with_own_rights(
    command: Sequence[str],
    *,
    emptied: Iterable[Path],
    hidden: Iterable[Path],
    room: Path,
    network: bool,
    reach: Reach,
    patience: float,
    environment: Mapping[str, str],
    on_note: Callable[[bytes], None],
    most: int = MOST_OUTPUT,
) -> Ended:
    """Runs a command on the real computer, as far as it may reach."""
    reads, writes = os.pipe()
    try:
        if reach == "closed":
            os.write(writes, _no_way_to_programs())
            os.close(writes)
            writes = -1
        inner = reads if reach == "closed" else writes
        whole = with_own_rights(
            command, emptied=emptied, hidden=hidden, room=room, network=network, reach=reach, pipe=inner
        )
        try:
            return await run(
                whole,
                patience=patience,
                on_note=on_note,
                most=most,
                environment=environment,
                own_rights=True,
                passing=[inner],
            )
        finally:
            if reach == "programs":
                await asyncio.shield(asyncio.to_thread(_note_place, reads))
    finally:
        for end in (reads, writes):
            if end >= 0:
                os.close(end)


def holds_connection(inode: int) -> bool:
    """Whether this end of a connection belongs to a command that runs with the user's rights, or to what one of them
    has left running."""
    wanted = f"socket:[{inode}]"
    waiting = [Path("/proc", str(pid)) for pid in _OUTSIDE] + (_still_there() if _LEFT else [])
    while waiting:
        place = waiting.pop()
        with suppress(OSError):  # It may have ended meanwhile.
            waiting += [
                Path("/proc", child)
                for thread in (place / "task").iterdir()
                for child in (thread / "children").read_text().split()
            ]
        with suppress(OSError):
            for entry in (place / "fd").iterdir():
                with suppress(OSError):
                    if str(entry.readlink()) == wanted:
                        return True
    return False


async def _end(process: asyncio.subprocess.Process, tasks: Sequence[asyncio.Task[None]]) -> None:
    """Ends a program and throws away what is left in its pipes. Otherwise they would stay open."""

    async def empty(stream: asyncio.StreamReader | None) -> None:
        while stream is not None and await stream.read(1 << 20):
            pass

    if process.stdin is not None:
        process.stdin.close()
    # What runs as the administrator cannot be ended from here. It does that itself when its input is closed.
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)
    for task in tasks:  # If one of them has failed, the others still wait.
        task.cancel()
    with suppress(TimeoutError):  # Without a sandbox, something may have left the group and hold them.
        async with asyncio.timeout(5):
            await asyncio.wait(tasks)
            await process.wait()
            await asyncio.gather(empty(process.stdout), empty(process.stderr))


def low_priority(command: Sequence[str]) -> list[str]:
    """For work that may take hours: everything else on this computer goes first."""
    nice, ionice = shutil.which("nice"), shutil.which("ionice")
    return [*((nice, "-n", "15") if nice else ()), *((ionice, "-c", "3") if ionice else ()), *command]


def cores() -> int:
    """How many threads long work may use, so that the computer stays pleasant to use."""
    return max(1, min(8, (os.cpu_count() or 2) // 2))
