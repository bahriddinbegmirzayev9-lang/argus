"""A program that stays. It keeps its models in memory for the next question, apart from everything else.

Questions and answers are a line of JSON each, followed by as many bytes of sound as the line says. Whatever goes
wrong ends the program, because nobody could know any more where it is. The next question starts it anew.
"""

import asyncio
import json
import os
import signal
from collections.abc import Iterable, Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

from .. import sandbox
from ..errors import AppError, ErrorCode

#: After as many seconds without a question it makes room again.
_REST = 300.0
_LINE = 1 << 20


class Helper:
    def __init__(self, module: str, *arguments: str, rest: float = _REST) -> None:
        self._command = sandbox.python(module, *arguments)
        self._rest = rest
        self._one_at_a_time = asyncio.Lock()
        self._process: asyncio.subprocess.Process | None = None
        self._sees: frozenset[Path] = frozenset()
        self._resting: asyncio.TimerHandle | None = None

    @property
    def awake(self) -> bool:
        return self._process is not None and self._process.returncode is None

    async def ask(
        self, wanted: Mapping[str, object], sound: bytes = b"", *, see: Iterable[Path], patience: float
    ) -> dict[str, Any]:
        async with self._one_at_a_time:
            if self._resting is not None:
                self._resting.cancel()
            process = await self._ready(frozenset(see))
            if process.stdin is None or process.stdout is None:
                raise RuntimeError("the program has no pipes")
            try:
                async with asyncio.timeout(patience):
                    process.stdin.write(json.dumps({**wanted, "bytes": len(sound)}).encode() + b"\n" + sound)
                    await process.stdin.drain()
                    answer = json.loads(await process.stdout.readline())
                    answer["sound"] = await process.stdout.readexactly(int(answer.get("bytes", 0)))
            except BaseException as error:
                await self.end()
                if isinstance(error, TimeoutError):
                    raise AppError(503, ErrorCode.INTERNAL, "it took too long") from None
                if isinstance(error, (OSError, ValueError, EOFError)):
                    raise AppError(500, ErrorCode.INTERNAL, "the program has ended") from error
                raise
            self._resting = asyncio.get_running_loop().call_later(self._rest, self._sleep)
        if "trouble" in answer:
            raise AppError(500, ErrorCode.INTERNAL, str(answer["trouble"]))
        return dict(answer)

    async def _ready(self, see: frozenset[Path]) -> asyncio.subprocess.Process:
        if self._process is not None and self.awake and see <= self._sees:
            return self._process
        await self.end()
        self._sees |= see
        self._process = await asyncio.create_subprocess_exec(
            *sandbox.apart(self._command, see=[*sandbox.python_paths(), *sorted(self._sees)]),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
            cwd="/",
            limit=_LINE,
            start_new_session=True,
        )
        return self._process

    def _sleep(self) -> None:
        if self.awake and self._process is not None:
            os.killpg(self._process.pid, signal.SIGKILL)

    async def end(self) -> None:
        process, self._process = self._process, None
        if self._resting is not None:
            self._resting.cancel()
        if process is None:
            return
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        if process.stdin is not None:
            process.stdin.close()
        while process.stdout is not None and await process.stdout.read(1 << 20):
            pass
        await process.wait()
