"""The user's own hand as the mouse of this computer.

The page sees the hand through the camera, and tells where it points and what its fingers do. From that comes what a
real mouse does: it moves, presses, drags and scrolls, in whatever program lies there. The assistant has no part in
this and cannot reach it. A sign at the upper edge of the screen is there all the time, and ends it with one click.
"""

import logging
import math
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from typing import Literal, Protocol

from ..errors import AppError, ErrorCode
from .ring import LOOKS, STEPS, Look, Ring, ring_for
from .session import Session
from .sign import Sign
from .x11 import Button, Screen, Window

log = logging.getLogger(__name__)

type Does = Literal["aim", "press", "release", "cancel", "grab", "pull", "drop"]

#: Without news from the page for this long, it is gone, and whatever it holds is let go.
_PATIENCE = 1.5
#: For how long the page is told that the user has clicked on the sign.
_REFUSED = 3.0
#: Pictures of the camera come 30 times a second. In between, the pointer glides on, so that it does not jerk.
_BEAT = 0.008
_GLIDE = 0.38
#: A hand trembles. Up to this part of the height of the screen, a press stays a click and moves nothing.
_SLACK = 0.016
#: Two presses count as a double click if the second comes this soon, and this near. Programs themselves wait less
#: long, and want both in the same place, which only a mouse on a table can do.
_DOUBLE, _PROGRAMS_WAIT, _NEAR = 1.0, 0.36, 0.035
#: So far does the hand go, in heights of the screen, for one notch of the wheel.
_NOTCH = 0.04
#: What is let go while it moves rolls on, and comes to rest within about this time.
_ROLLS, _FAST, _SLOW = 0.45, 0.5, 0.12
#: Whoever takes the real mouse, or types, has the computer to themselves until both have rested for so long. After
#: that the hand gets it back once it has moved by a part of the height of the screen: it may just lie there.
_USER_FIRST, _NUDGE, _WAKES = 0.8, 6, 0.05


@dataclass(frozen=True, slots=True)
class Move:
    does: Does
    #: Where the hand points, in parts of the screen. For "pull": how far it has gone since the last time.
    x: float = 0.0
    y: float = 0.0
    #: For "aim": from 0, the fingers are open, to 1, they are about to meet.
    closing: float = 0.0


class Mouse(Protocol):
    """What this needs of the display."""

    @property
    def size(self) -> tuple[int, int]: ...
    def pointer(self) -> tuple[int, int]: ...
    def move(self, x: int, y: int) -> None: ...
    def hold(self, button: Button) -> None: ...
    def let_go(self, button: Button) -> None: ...
    def under(self, x: int, y: int) -> Window | None: ...
    def types(self) -> bool: ...
    def idle(self) -> float: ...
    def close(self) -> None: ...


@dataclass(slots=True)
class _Press:
    at: tuple[int, int]
    moved: bool = False


@dataclass(slots=True)
class _Pull:
    #: How far it has gone altogether, and what of that has not become a notch yet.
    way: tuple[float, float] = (0.0, 0.0)
    left: float = 0.0
    #: Pages scroll one way at a time. Which one is known as soon as the hand has moved.
    along: Literal["x", "y"] | None = None
    #: What was pulled last, and when. Tells how fast the hand was when it let go.
    last: tuple[tuple[float, float], ...] = ()


class _Hand:
    """Turns what the fingers do into what a mouse does. Lives in the thread of its display."""

    def __init__(self, mouse: Mouse, opens_twice: Callable[[Window], bool], clock: Callable[[], float]) -> None:
        self._mouse = mouse
        self._opens_twice = opens_twice
        self._clock = clock
        self._width, self._height = mouse.size
        self._at: tuple[float, float] = mouse.pointer()
        self._left_at = mouse.pointer()
        self._goal = self._at
        self._press: _Press | None = None
        self._pull: _Pull | None = None
        #: Along what it rolls on, how fast, since when, and what of its way has not become a notch yet.
        self._roll: tuple[Literal["x", "y"], float, float, float] | None = None
        self._clicked: tuple[float, tuple[int, int]] | None = None
        self._rests_until = 0.0
        #: Where the hand was when the user last did something without it. It has to move away from there first.
        self._wakes_from: tuple[int, int] | None = None
        self._is_here = False
        self._closing = 0.0

    @property
    def place(self) -> tuple[int, int]:
        return self._left_at

    @property
    def look(self) -> Look | None:
        """What the ring around the pointer shows."""
        if self._pull is not None:
            return "pulled"
        if self._press is not None:
            return "pressed"
        if not self._is_here or self._wakes_from is not None:
            return None
        return LOOKS[round(min(1.0, max(0.0, self._closing)) * STEPS)]

    # What the page tells

    def do(self, move: Move) -> None:
        match move.does:
            case "aim":
                self._aim(move)
            case "press":
                self._begin(move)
            case "release":
                self._end()
            case "cancel":
                self.cancel()
            case "grab":
                self._roll = None
                self._pull = _Pull()
            case "pull":
                self._pull_on(move)
            case "drop":
                self._drop()

    def _place(self, move: Move) -> tuple[int, int]:
        x, y = (min(1.0, max(0.0, part)) for part in (move.x, move.y))
        return round(x * (self._width - 1)), round(y * (self._height - 1))

    def _is_users(self, place: tuple[int, int]) -> bool:
        """Whether the user moves the real mouse or types. That goes first."""
        now, there = self._clock(), self._mouse.pointer()
        if math.dist(there, self._left_at) > _NUDGE:
            self._at = self._goal = self._left_at = there
            # Perhaps that was long ago, and the hand has only come back now.
            self._rests_until = now + _USER_FIRST - self._mouse.idle()
        if self._mouse.types():
            self._rests_until = now + _USER_FIRST
        if now < self._rests_until:
            self._goal = self._at = self._left_at
            self._wakes_from = place
        elif self._wakes_from is not None and math.dist(place, self._wakes_from) > _WAKES * self._height:
            self._wakes_from = None
        return self._wakes_from is not None

    def _aim(self, move: Move) -> None:
        self._is_here, self._closing = True, move.closing
        place = self._place(move)
        if self._pull is not None or (self._press is None and self._is_users(place)):
            return
        if self._press is not None and not self._press.moved:
            if math.dist(place, self._press.at) <= _SLACK * self._height:
                return
            self._press.moved = True
            self._clicked = None
        self._goal = place

    def _go(self, place: tuple[int, int]) -> None:
        self._at = self._goal = self._left_at = place
        self._mouse.move(*place)

    def glide(self) -> bool:
        """The next part of a movement. False when nothing moves any more."""
        rolls = self._roll_on()
        if self._pull is not None or self._at == self._goal:
            return rolls
        (x, y), (to_x, to_y) = self._at, self._goal
        there = math.dist(self._at, self._goal) < 1.0
        self._at = self._goal if there else (x + (to_x - x) * _GLIDE, y + (to_y - y) * _GLIDE)
        place = round(self._at[0]), round(self._at[1])
        if place != self._left_at:
            self._left_at = place
            self._mouse.move(*place)
        return True

    # The left button

    def _begin(self, move: Move) -> None:
        self._roll = None
        now, place = self._clock(), self._place(move)
        if self._press is not None or self._is_users(place):
            return
        since, before = self._clicked or (-math.inf, place)
        again = now - since < _DOUBLE and math.dist(place, before) < _NEAR * self._height
        self._go(before if again else place)
        if again and now - since > _PROGRAMS_WAIT and self._is_opened_twice(before):
            # Too slow for the program to see that the two belong together. So it gets both of them now.
            self._mouse.hold("left")
            self._mouse.let_go("left")
        self._mouse.hold("left")
        self._press = _Press(self._left_at)
        self._clicked = None if again else (now, self._left_at)

    def _is_opened_twice(self, place: tuple[int, int]) -> bool:
        window = self._mouse.under(*place)
        return window is not None and self._opens_twice(window)

    def _end(self) -> None:
        if self._press is not None:
            if self._press.moved:
                self._go((round(self._goal[0]), round(self._goal[1])))
            self._mouse.let_go("left")
            self._press = None

    def cancel(self) -> None:
        """The hand is gone. What it held goes back to where it was taken."""
        if self._press is not None:
            if self._press.moved:
                self._go(self._press.at)
            self._mouse.let_go("left")
            self._press = None
            self._clicked = None
        self._pull = None
        self._is_here = False

    # The wheel

    def _pull_on(self, move: Move) -> None:
        pull = self._pull
        if pull is None:
            return
        now, by = self._clock(), (move.x * self._width / self._height, move.y)
        pull.way = pull.way[0] + by[0], pull.way[1] + by[1]
        if pull.along is None:
            if math.hypot(*pull.way) <= _SLACK:
                return
            pull.along = "x" if abs(pull.way[0]) > 1.5 * abs(pull.way[1]) else "y"
        way = by[0 if pull.along == "x" else 1]
        pull.last = (*(one for one in pull.last if now - one[0] < 0.12), (now, way))
        pull.left = self._turn(pull.along, pull.left + way)

    def _turn(self, along: Literal["x", "y"], way: float) -> float:
        """Turns the wheel by as many notches as fit in. What lies there follows the hand."""
        forth: Button = "right_wheel" if along == "x" else "down"
        back: Button = "left_wheel" if along == "x" else "up"
        while abs(way) >= _NOTCH:
            button = forth if way < 0 else back
            self._mouse.hold(button)
            self._mouse.let_go(button)
            way -= math.copysign(_NOTCH, way)
        return way

    def _drop(self) -> None:
        pull, self._pull = self._pull, None
        if pull is None or pull.along is None:
            return
        now = self._clock()
        recent = [one for one in pull.last if now - one[0] < 0.12]
        speed = sum(way for _, way in recent) / 0.12
        if abs(speed) > _FAST:
            self._roll = pull.along, speed, now, pull.left

    def _roll_on(self) -> bool:
        if self._roll is None:
            return False
        along, speed, before, left = self._roll
        now = self._clock()
        left = self._turn(along, left + speed * (now - before))
        speed *= math.exp(-(now - before) / (_ROLLS / 2))
        self._roll = (along, speed, now, left) if abs(speed) > _SLOW else None
        return self._roll is not None


class Air:
    """At most one hand at a time has the mouse, for as long as the page tells about it."""

    def __init__(
        self,
        session: Session,
        *,
        opens_twice: Callable[[Window], bool] = lambda _: False,
        open_mouse: Callable[[str], Mouse] = Screen,
        signs: bool = True,
        patience: float = _PATIENCE,
    ) -> None:
        self._session = session
        self._opens_twice = opens_twice
        self._open_mouse = open_mouse
        self._signs = signs
        self._patience = patience
        self._news = threading.Condition()
        self._moves: deque[Move] = deque()
        self._thread: threading.Thread | None = None
        #: Whether the hand is to let go: because of the page, or because the user has clicked on the sign.
        self._ends = False
        self._refused_at = -math.inf
        self._heard_at = -math.inf
        self._broken = False

    @property
    def on(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._ends

    def follow(self, moves: Sequence[Move], language: str) -> bool:
        """What the hand has done since the last time, if anything. False if the user does not want it any more."""
        if self._session.kind != "x11":
            raise AppError(503, ErrorCode.NO_DESKTOP, "only with X11 can the real mouse be moved")
        with self._news:
            if self._broken:
                self._broken = False
                raise AppError(503, ErrorCode.NO_DESKTOP, "the display cannot be reached")
            if time.monotonic() - self._refused_at < _REFUSED:
                # Said once. If the hand comes back after that, the user has turned the camera on again.
                self._refused_at = -math.inf
                return False
            self._heard_at = time.monotonic()
            if self.on:
                self._moves.extend(moves)
                self._news.notify()
            elif self._thread is None or not self._thread.is_alive():
                self._moves.extend(moves)
                self._start(language)
            # Otherwise the last one is just letting go. The next news are only an instant away.
        return True

    def _start(self, language: str) -> None:
        self._ends = False
        self._thread = threading.Thread(target=self._live, args=(language,), daemon=True, name="hand")
        self._thread.start()

    def let_go(self) -> None:
        with self._news:
            self._ends = True
            self._moves.clear()
            self._news.notify()

    def _refuse(self) -> None:
        self._refused_at = time.monotonic()
        self.let_go()

    def close(self) -> None:
        self.let_go()
        if self._thread is not None:
            self._thread.join(2)

    def _live(self, language: str) -> None:
        try:
            mouse = self._open_mouse(self._session.display)
        except Exception as error:
            log.warning("The display could not be opened for the hand: %s", error)
            self._broken = True
            return
        sign = Sign(self._session.display, language, self._refuse, whose="hand") if self._signs else None
        ring = ring_for(self._session.display) if self._signs else None
        hand = _Hand(mouse, self._opens_twice, time.monotonic)
        try:
            self._listen(hand, ring)
        except Exception:
            log.exception("The hand has lost the mouse")
            self._broken = True
        finally:
            with suppress(Exception):
                hand.cancel()
            if sign is not None:
                sign.end()
            if ring is not None:
                ring.close()
            mouse.close()

    def _listen(self, hand: _Hand, ring: Ring | None) -> None:
        moving = False
        while True:
            with self._news:
                if not self._moves and not self._ends:
                    self._news.wait(_BEAT if moving else self._patience)
                if self._ends:
                    return
                if time.monotonic() - self._heard_at >= self._patience:
                    return
                moves = list(self._moves)
                self._moves.clear()
            for move in moves:
                hand.do(move)
            moving = hand.glide()
            if ring is not None:
                ring.show(hand.place, hand.look)
