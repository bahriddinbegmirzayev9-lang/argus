"""Has files read by `worker`, in a process that is apart from everything else."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, BinaryIO

from .. import sandbox
from ..errors import AppError, ErrorCode
from .worker import Task

type Extract = tuple[dict[str, Any], bytes]
type Progress = Callable[[int, int], None]

_PATIENCE = {"attachment": 90.0, "source": 3600.0, "page": 90.0}
_STATUS = {
    ErrorCode.FILE_TOO_LARGE: 413,
    ErrorCode.FILE_UNSUPPORTED: 415,
}


async def extract(data: bytes) -> Extract:
    """A file for a message."""
    return await _run("attachment", data)


async def extract_file(
    path: Path,
    task: Task = "source",
    *,
    charset: str | None = None,
    within: str = "",
    on_progress: Progress | None = None,
) -> Extract:
    """A file to learn from. It can be long, so it says how far it is. `within` is a folder of an archive."""
    with path.open("rb") as file:
        return await _run(task, file, charset or "", within, on_progress=on_progress)


async def _run(task: Task, source: BinaryIO | bytes, *more: str, on_progress: Progress | None = None) -> Extract:
    def note(line: bytes) -> None:
        done, _, total = line.decode("ascii", "replace").partition(" ")
        if on_progress and done.isdigit() and total.strip().isdigit():
            on_progress(int(done), int(total))

    command = sandbox.apart(sandbox.python("argus.files.worker", task, *more), see=sandbox.python_paths())
    try:
        ended = await sandbox.run(
            command, patience=_PATIENCE[task], stdin=source, on_note=note if on_progress else None
        )
    except sandbox.TookTooLong:
        raise AppError(422, ErrorCode.FILE_DAMAGED, "reading the file took too long") from None
    except sandbox.TooMuchOutput:
        raise AppError(413, ErrorCode.FILE_TOO_LARGE) from None
    header, newline, payload = ended.output.partition(b"\n")
    if ended.code != 0 or not newline:
        raise AppError(422, ErrorCode.FILE_DAMAGED, f"the reader ended with {ended.code}")
    found: dict[str, Any] = json.loads(header)
    if "error" in found:
        code = ErrorCode(found["error"])
        raise AppError(_STATUS.get(code, 422), code)
    return found, payload
