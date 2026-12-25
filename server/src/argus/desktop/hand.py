"""Tells what the user does with their own hands from what the assistant does with the same mouse.

A click that this program makes looks to a browser like any other. So for a moment after it nothing counts that only
the user may do: allowing a step, giving more rights, turning on Creator Mode.
"""

import time
from collections.abc import Generator
from contextlib import contextmanager

from ..errors import AppError, ErrorCode

_WHILE = 2.0


class Hand:
    def __init__(self) -> None:
        self._used = float("-inf")
        self._going_on = 0

    def used(self) -> None:
        """The assistant has just moved the mouse, clicked or typed."""
        self._used = time.monotonic()

    @contextmanager
    def using(self) -> Generator[None]:
        """While this goes on, something that the assistant has started may be doing anything."""
        self._going_on += 1
        try:
            yield
        finally:
            self._going_on -= 1
            self.used()

    @property
    def seconds(self) -> float:
        """How long ago that was."""
        return time.monotonic() - self._used

    @property
    def is_users(self) -> bool:
        return not self._going_on and self.seconds >= _WHILE

    def require(self) -> None:
        if not self.is_users:
            raise AppError(409, ErrorCode.NOT_BY_HAND, "the assistant has just used the mouse or the keyboard")
