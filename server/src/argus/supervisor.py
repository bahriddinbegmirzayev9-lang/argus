"""Runs the server as a program of its own, and puts another version of its code in place when it is told to.

A new version is only on trial at first. If it does not start, if it breaks down, or if nobody says within a few
minutes that it works, the version before it comes back by itself. Someone who only sees an empty page could not ask
for that. This uses nothing but Python itself, and is in memory before any other file is changed.

The server and this program tell each other what they want with small files in `data/code/`:
`switch.json` which version is wanted, and how far that is; `keep` and `back` what the user has decided about a
version on trial; `outcome.json` what came of it, for the server that runs afterwards.
"""

import contextlib
import os
import select
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from types import FrameType
from typing import IO, Any

from .workshop.tree import Shelf, read, write

#: Tells the server into which pipe it writes as soon as it can be reached.
READY = "ARGUS_READY"
_STARTS = 90.0
_TRIAL = 180.0
_LOOK = 0.25
_ENDS = 15.0
_LAST_WORDS = 3000


class Files:
    """Where the server and its supervisor tell each other what they want."""

    def __init__(self, data: Path) -> None:
        self.folder = data / "code"
        self.switch = self.folder / "switch.json"
        self.keep = self.folder / "keep"
        self.back = self.folder / "back"
        self.outcome = self.folder / "outcome.json"


class Supervisor:
    def __init__(self, command: list[str], root: Path, data: Path, *, trial: float = _TRIAL) -> None:
        self._command = command
        self._root = root
        self._files = Files(data)
        self._shelf = Shelf(self._files.folder)
        self._trial = trial
        self._child: subprocess.Popen[bytes] | None = None
        self._ready: IO[bytes] | None = None
        self._ending = False
        self._said = bytearray()

    def run(self) -> int:
        """Until the server ends by itself or is stopped. Returns what it returned."""
        for wanted in (signal.SIGTERM, signal.SIGINT):
            signal.signal(wanted, self._end)
        self._finish()
        child = self._start()
        while True:
            code = child.wait()
            switch = read(self._files.switch)
            if self._ending or switch is None or switch.get("stage") != "wanted":
                return max(code, 0)
            child = self._change(switch)

    def _end(self, number: int, frame: FrameType | None) -> None:
        self._ending = True
        if self._child is not None:
            self._child.terminate()

    # The server

    def _start(self, *, listen: bool = False) -> subprocess.Popen[bytes]:
        """`listen`: keep what it says last, in case that it breaks down."""
        if self._ready is not None:
            self._ready.close()
        inner, outer = os.pipe()
        self._child = subprocess.Popen(  # noqa: S603
            self._command,
            env={**os.environ, READY: str(outer)},
            pass_fds=(outer,),
            stderr=subprocess.PIPE if listen else None,
            # What is typed in the terminal to end it reaches only this program, which then ends the server in order.
            process_group=0,
        )
        os.close(outer)
        self._ready = os.fdopen(inner, "rb", buffering=0)
        self._said.clear()
        if listen:
            threading.Thread(target=self._listen, args=(self._child.stderr,), daemon=True).start()
        if self._ending:
            self._child.terminate()
        return self._child

    def _listen(self, stream: IO[bytes]) -> None:
        for line in stream:
            sys.stderr.buffer.write(line)
            sys.stderr.flush()
            self._said.extend(line)
            del self._said[:-_LAST_WORDS]

    def _stop(self, child: subprocess.Popen[bytes]) -> None:
        child.terminate()
        try:
            child.wait(_ENDS)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()

    # Another version

    def _change(self, switch: dict[str, Any]) -> subprocess.Popen[bytes]:
        try:
            for old in (self._files.keep, self._files.back, self._files.outcome):
                old.unlink(missing_ok=True)
            write(self._files.switch, {**switch, "stage": "changing"})
            self._shelf.put(self._root, int(switch["to"]))
        except Exception as error:
            return self._go_back(switch, "not_possible", f"{type(error).__name__}: {error}")
        child = self._start(listen=True)
        trouble = self._try(child, switch)
        if trouble is None:
            self._files.switch.unlink(missing_ok=True)
            self._files.keep.unlink(missing_ok=True)
            return child
        if self._ending:
            # The one who stopped it has not said that it works. The next start goes back.
            return child
        said = self._said.decode("utf-8", "replace")
        self._stop(child)
        return self._go_back(switch, trouble, said)

    def _try(self, child: subprocess.Popen[bytes], switch: dict[str, Any]) -> str | None:
        """What is wrong with the new version, or None once somebody has said that it works."""
        port = self._port(child)
        if port is None or not _answers(port):
            with contextlib.suppress(subprocess.TimeoutExpired):
                child.wait(1)
            return "not_started" if child.poll() is None else "crashed"
        until = time.time() + self._trial
        write(self._files.switch, {**switch, "stage": "trying", "until": round(until * 1000)})
        while time.time() < until:
            if self._files.keep.exists():
                return None
            if self._files.back.exists():
                return "not_wanted"
            if child.poll() is not None:
                return "crashed"
            time.sleep(_LOOK)
        return "not_confirmed"

    def _port(self, child: subprocess.Popen[bytes]) -> int | None:
        """Waits until the server can be reached."""
        until = time.monotonic() + _STARTS
        while self._ready is not None and time.monotonic() < until and not self._ending:
            if select.select([self._ready], [], [], _LOOK)[0]:
                line = self._ready.readline()
                return int(line) if line.strip().isdigit() else None
            if child.poll() is not None:
                return None
        return None

    def _go_back(self, switch: dict[str, Any], trouble: str, said: str) -> subprocess.Popen[bytes]:
        print(f"Argus goes back to the version before: {trouble}", file=sys.stderr, flush=True)
        self._restore(switch, trouble, said)
        return self._start()

    def _restore(self, switch: dict[str, Any], trouble: str, said: str) -> None:
        try:
            self._shelf.put(self._root, int(switch["from"]))
            write(self._files.outcome, {**switch, "trouble": trouble, "said": said[-_LAST_WORDS:]})
        except Exception as error:
            # The server may still start with what is there. Not to try would be worse.
            print(f"The version before could not be put in place: {error}", file=sys.stderr, flush=True)
        for done in (self._files.switch, self._files.keep, self._files.back):
            done.unlink(missing_ok=True)

    def _finish(self) -> None:
        """What was left half done when this program was ended the last time."""
        switch = read(self._files.switch)
        if switch is None:
            return
        if switch.get("stage") == "wanted":
            self._files.switch.unlink(missing_ok=True)
        elif self._files.keep.exists():
            self._files.switch.unlink(missing_ok=True)
            self._files.keep.unlink(missing_ok=True)
        else:
            self._restore(switch, "interrupted", "")


def _answers(port: int) -> bool:
    """Whether both the server and its page are there."""
    # Never through a proxy that somebody has set for the internet.
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for path in ("/api/status", "/"):
        try:
            with direct.open(f"http://127.0.0.1:{port}{path}", timeout=20) as reply:
                if reply.status != 200:
                    return False
        except OSError:
            return False
    return True


def data_folder(root: Path) -> Path:
    """The same as in `config.py`, which might be broken."""
    chosen = os.environ.get("ARGUS_DATA_DIR", "")
    with contextlib.suppress(OSError):
        for line in (root / ".env").read_text("utf-8").splitlines() if not chosen else ():
            name, _, value = line.partition("=")
            if name.strip() == "ARGUS_DATA_DIR":
                chosen = value.strip().strip("\"'")
    return (root / Path(chosen or "data").expanduser()).resolve()


def go_back(root: Path) -> str:
    """The version before the present one, for somebody who cannot use the page. Returns what was done."""
    files = Files(data_folder(root))
    shelf = Shelf(files.folder)
    if not shelf.numbers():
        return "The code of Argus has never been changed with Argus, so there is no version to go back to."
    now = shelf.now(root)
    earlier = next((number for number in shelf.numbers() if number < now.number), None)
    if earlier is None:
        return "This is the oldest version."
    shelf.put(root, earlier)
    write(files.outcome, {"from": earlier, "to": now.number, "trouble": "by_hand", "said": ""})
    files.switch.unlink(missing_ok=True)
    return f"Argus has the code of version {earlier} again. If it is running, end it and start it again."


def announce(port: int) -> None:
    """The server says that it can be reached."""
    if (pipe := os.environ.pop(READY, "")).isdigit():
        with contextlib.suppress(OSError), os.fdopen(int(pipe), "wb") as told:
            told.write(f"{port}\n".encode())


def supervised() -> bool:
    return READY in os.environ


__all__ = ["READY", "Files", "Supervisor", "announce", "data_folder", "go_back", "supervised"]
