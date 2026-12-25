"""What is to be read, and how it is written down which parts could not be."""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

from ..chat.language import guess
from ..schemas import Gap, OwnLanguage, ReadingWishes, SourceKind, SpeechPolicy, Stage
from .sources import Film

type Report = Callable[[Stage, float | None], None]


@dataclass(frozen=True, slots=True)
class Order:
    source_id: str
    kind: SourceKind
    name: str
    address: str | None
    original: Path | None
    wishes: ReadingWishes
    #: Only models on this computer may see it.
    private: bool
    report: Report
    #: Which model writes down which language.
    speech: SpeechPolicy
    #: Of a video that was read before. It is not kept, but these pictures are.
    film: Film


def own_language(text: str, declared: str | None = None) -> OwnLanguage | None:
    """Which of its own languages a text is in, if Argus can tell."""
    votes: dict[OwnLanguage, int] = {}
    for start in range(0, min(len(text), 40_000), 8000):
        found = guess(text[start : start + 2000])
        language: OwnLanguage | None = (
            None if found is None else "en" if found == "English" else "ru" if found == "Russian" else "uz"
        )
        if language:
            votes[language] = votes.get(language, 0) + 1
    if votes:
        return max(votes, key=lambda key: votes[key])
    return declared if declared in ("uz", "ru", "en") else None  # type: ignore[return-value]


# Gaps


def ranges(numbers: Iterable[int]) -> list[tuple[int, int]]:
    """3, 4, 5, 9 are 3 to 5, and 9."""
    wanted = sorted(set(numbers))
    if not wanted:
        return []
    ends = [a for a, b in pairwise(wanted) if b != a + 1]
    starts = [b for a, b in pairwise(wanted) if b != a + 1]
    return list(zip([wanted[0], *starts], [*ends, wanted[-1]], strict=True))


def _gap(what: Any, why: Any, count: int, places: Sequence[tuple[int, int]], names: Sequence[str]) -> list[Gap]:
    if count == 0:
        return []
    return [Gap(what=what, why=why, count=count, ranges=list(places[:200]), names=list(names[:20]))]


def gap(what: str, why: str, count: int, names: Sequence[str] = ()) -> list[Gap]:
    """None at all if there is nothing to report."""
    return _gap(what, why, count, (), names)


def gap_of_pages(why: str, numbers: Iterable[int], what: str = "page") -> list[Gap]:
    found = ranges(numbers)
    return _gap(what, why, sum(b - a + 1 for a, b in found), found, ())


def gap_of_times(why: str, spans: Sequence[tuple[int, int]]) -> list[Gap]:
    """From and to, in milliseconds."""
    return _gap("time", why, len(spans), spans, ())
