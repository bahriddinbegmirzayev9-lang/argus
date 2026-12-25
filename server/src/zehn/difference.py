"""What is different between two texts, line by line, and two changes in one."""

import difflib
from itertools import pairwise

from .schemas import DiffLine

#: How many lines are shown around one that changes, and how many in all.
_AROUND = 3
_MOST = 400


def difference(old: str, new: str, most: int = _MOST) -> tuple[list[DiffLine], int]:
    """The lines that change, with a few around them, and how many of them had to be left out."""
    found: list[DiffLine] = []
    before, after = old.splitlines(), new.splitlines()
    for group in difflib.SequenceMatcher(None, before, after, autojunk=False).get_grouped_opcodes(_AROUND):
        for kind, a, b, c, d in group:
            if kind == "equal":
                found += [DiffLine(kind="same", text=line) for line in before[a:b]]
                continue
            found += [DiffLine(kind="gone", text=line) for line in before[a:b]]
            found += [DiffLine(kind="new", text=line) for line in after[c:d]]
    return found[:most], max(0, len(found) - most)


def merged(base: str, *versions: str) -> str | None:
    """The text with the changes of all versions. None if two are in the same place or right beside each other."""
    lines = base.splitlines(keepends=True)
    changes: list[tuple[int, int, list[str]]] = []
    for version in versions:
        other = version.splitlines(keepends=True)
        for kind, a, b, c, d in difflib.SequenceMatcher(None, lines, other, autojunk=False).get_opcodes():
            if kind != "equal" and (a, b, other[c:d]) not in changes:
                changes.append((a, b, other[c:d]))
    changes.sort(key=lambda change: change[:2])
    if any(later[0] <= earlier[1] for earlier, later in pairwise(changes)):
        return None
    for a, b, new in reversed(changes):
        lines[a:b] = new
    return "".join(lines)
