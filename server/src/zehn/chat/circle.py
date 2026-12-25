"""Notices when a model says nothing but the same words again and again, as happens to small ones.

It would go on until its context is full, which takes minutes, and every other answer has to wait for it.
"""

#: So much of the same is no answer any more, if it is at least five times the same. (Letters)
_SAME = 1500
_TIMES = 5
#: It is looked at again after so much more. (Letters)
_EVERY = 100


class Circle:
    def __init__(self) -> None:
        self._end = ""
        self._new = 0

    def closes(self, text: str) -> bool:
        """Takes what has come, and says whether all of the last part is one repetition."""
        self._end = (self._end + text)[-_SAME:]
        self._new += len(text)
        if len(self._end) < _SAME or self._new < _EVERY:
            return False
        self._new = 0
        return any(self._end.startswith(self._end[step:]) for step in range(1, _SAME // _TIMES + 1))
