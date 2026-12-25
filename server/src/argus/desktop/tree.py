"""Asks programs what their windows have, through a helper that stays ready for the next question.

Starting the helper takes longer than what it does. While a program is used, it is asked several times for each click.
"""

import json
import logging
import os
import select
import signal
import subprocess
import time
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

from .x11 import Window

log = logging.getLogger(__name__)

_HELPER = Path(__file__).with_name("tree_helper.py")
SYSTEM_PYTHON = "/usr/bin/python3"
_PATIENCE = 8.0


class Tree:
    """For one thread."""

    def __init__(self, environment: Mapping[str, str]) -> None:
        self._environment = dict(environment)
        self._helper: subprocess.Popen[bytes] | None = None

    def read(self, window: Window) -> dict[str, Any] | None:
        """None if the program says nothing about itself."""
        area = [window.x, window.y, window.width, window.height]
        question = json.dumps({"pid": window.pid, "title": window.title, "area": area}).encode() + b"\n"
        is_new = self._helper is None
        try:
            answer = self._ask(question)
            if answer is None and not is_new:
                # The one from before had gone to rest by itself.
                answer = self._ask(question)
            found = json.loads(answer or b"null")
        except (OSError, ValueError, TimeoutError) as error:
            log.info("The buttons of a window could not be read: %s", error)
            self.close()
            return None
        return found if isinstance(found, dict) else None

    def _ask(self, question: bytes) -> bytes | None:
        """None if the helper is gone."""
        if self._helper is None:
            self._helper = subprocess.Popen(  # noqa: S603
                [SYSTEM_PYTHON, "-I", str(_HELPER)],
                env=self._environment,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
                start_new_session=True,
            )
        helper = self._helper
        assert helper.stdin is not None and helper.stdout is not None  # noqa: S101
        said, until = b"", time.monotonic() + _PATIENCE
        try:
            helper.stdin.write(question)
            while not said.endswith(b"\n"):
                if not select.select([helper.stdout], [], [], max(0.0, until - time.monotonic()))[0]:
                    raise TimeoutError("no answer")
                if not (piece := os.read(helper.stdout.fileno(), 65536)):
                    raise BrokenPipeError
                said += piece
        except BrokenPipeError:
            self.close()
            return None
        return said

    def close(self) -> None:
        helper, self._helper = self._helper, None
        if helper is None:
            return
        # Together with the child that is just reading.
        with suppress(ProcessLookupError):
            os.killpg(helper.pid, signal.SIGKILL)
        helper.communicate()
