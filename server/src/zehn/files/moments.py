"""Which moments of a video are worth looking at.

The video is looked through in small grey pictures, one every two seconds. What counts is what goes away: as long as
a slide or a drawing only grows it is still the same one, and the best moment to look at it is the last one before
something of it disappears.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray

type Shot = NDArray[np.int16]
type Points = NDArray[np.bool_]

#: The small pictures, and the seconds between two of them.
WIDTH, HEIGHT = 64, 36
STEP = 2.0
MOST_MOMENTS = 60

#: A point whose brightness (0 to 255) changes by more shows something else. Every video flickers a little.
_OTHER = 10
#: Shares of what can be seen in a picture. Less than this may come and go: a mouse pointer, a hand.
_LITTLE = 0.1
#: When so much is gone or new, it is another picture.
_MUCH = 0.45
#: A drawing that grows for longer than this is looked at in between, if so much of it is new.
_LONG_MS = 120_000
_GROWN = 0.33
#: Points that show something else in more than this share of the pictures belong to somebody who moves.
_RESTLESS = 0.3
#: So much of a picture has one brightness, if it is a slide or a board and not a photo.
_PAPER = 0.4


@dataclass(frozen=True, slots=True)
class Moment:
    """A time during which a video shows the same thing."""

    at_ms: int
    until_ms: int
    #: When the most of it can be seen.
    look_ms: int


@dataclass(slots=True)
class _Stretch:
    at_ms: int
    first: Shot
    best: Shot = field(init=False)
    look_ms: int = field(init=False)
    shots: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self.take(self.at_ms, self.first)

    def take(self, at_ms: int, shot: Shot) -> None:
        self.best, self.look_ms = shot, at_ms


def choose(
    times: Sequence[int], pictures: NDArray[np.uint8], duration_ms: int, most: int = MOST_MOMENTS
) -> tuple[list[Moment], int]:
    """The moments worth looking at, and how many more there are, if these are too many."""
    if not len(pictures):
        return [], 0
    shots = pictures.astype(np.int16)
    counts = _points_that_count(shots)
    stretches: list[_Stretch] = []
    for at_ms, shot in zip(times, shots, strict=False):
        if not stretches or _is_another(stretches[-1], at_ms, shot, counts):
            stretches.append(_Stretch(at_ms, shot))
        now = stretches[-1]
        now.shots += 1
        if _missing(now.best, shot, counts) <= _LITTLE:
            now.take(at_ms, shot)
    found = _worth_it(_with_ends(stretches, duration_ms), counts)
    chosen = sorted(found, key=lambda item: -item[0])[:most]
    return sorted((moment for _, moment in chosen), key=lambda moment: moment.at_ms), len(found) - len(chosen)


def _is_another(now: _Stretch, at_ms: int, shot: Shot, counts: Points) -> bool:
    if not _drawn(now.best).any():
        return bool(_drawn(shot).any())
    gone = _missing(now.best, shot, counts)
    if gone > _LITTLE and max(gone, _missing(shot, now.best, counts)) > _MUCH:
        return True
    return at_ms - now.at_ms >= _LONG_MS and _missing(shot, now.first, counts) > _GROWN


def _with_ends(stretches: list[_Stretch], duration_ms: int) -> list[tuple[_Stretch, int]]:
    """Each with its end. What was there for one picture only is on the way from one slide to the next, unless the
    whole video is that fast.
    """
    short = sum(stretch.shots == 1 for stretch in stretches)
    if short * 2 < len(stretches):
        stretches = [stretch for stretch in stretches if stretch.shots > 1]
    ends = [*(after.at_ms for _, after in pairwise(stretches)), duration_ms]
    return [(stretch, max(stretch.look_ms, until)) for stretch, until in zip(stretches, ends, strict=True)]


def _worth_it(stretches: list[tuple[_Stretch, int]], counts: Points) -> list[tuple[float, Moment]]:
    """Without empty pictures, and without those that show nothing but what was there before. The more there is to
    see, and the longer, the more a moment is worth.
    """
    found: list[tuple[float, Moment]] = []
    seen: list[Shot] = []
    for stretch, until in stretches:
        if len(stretches) > 1 and not _drawn(stretch.best).any():
            continue
        new = min((_missing(stretch.best, other, counts) for other in seen), default=1.0)
        before = found[-1][1] if found else None
        if new <= _LITTLE and before and before.until_ms == stretch.at_ms:
            if max(_missing(seen[-1], stretch.best, counts), _missing(stretch.best, seen[-1], counts)) <= _LITTLE:
                # The one before goes on, and has become a little more.
                seen[-1] = stretch.best
                found[-1] = (found[-1][0], Moment(before.at_ms, until, stretch.look_ms))
        elif new > _LITTLE:
            seen.append(stretch.best)
            worth = new * min(until - stretch.at_ms, 30_000)
            found.append((worth, Moment(stretch.at_ms, until, stretch.look_ms)))
    return found


def _drawn(shot: Shot) -> Points:
    """Where there is something on a slide or on a board. In a photo that is everywhere."""
    level = np.bincount((shot >> 3).ravel(), minlength=32).argmax()
    paper: Points = np.abs(shot - np.median(shot[shot >> 3 == level])) <= _OTHER
    return ~paper if paper.mean() > _PAPER else np.ones_like(paper)


def _missing(shot: Shot, other: Shot, counts: Points) -> float:
    """How much of what can be seen in one picture is not there in the other, from 0 to 1."""
    drawn = _drawn(shot) & counts
    return float((np.abs(shot - other) > _OTHER)[drawn].mean()) if drawn.any() else 0.0


def _points_that_count(shots: NDArray[np.int16]) -> Points:
    """Not what every slide has, such as a frame or a logo, and not somebody who moves in a corner all the time."""
    changes = np.abs(shots - np.median(shots, axis=0)) > _OTHER
    sometimes = changes.sum(axis=0) > min(2.0, len(shots) / 100)
    steps = np.abs(np.diff(shots, axis=0)) > _OTHER
    restless = (steps.sum(axis=0) >= 8) & (steps.sum(axis=0) > _RESTLESS * len(steps))
    if restless.mean() > 0.6:  # A film, in which everything moves.
        restless = np.zeros_like(restless)
    counts: Points = sometimes & ~restless
    return counts if counts.any() else np.ones_like(counts)
