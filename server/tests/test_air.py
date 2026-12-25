"""The user's own hand as the mouse of the computer."""

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import pytest

from argus.desktop.air import Air, Does, Move, _Hand
from argus.desktop.session import Session
from argus.desktop.x11 import Button, Window
from argus.errors import AppError

from .conftest import Api

SESSION = Session("x11", "KDE", ":77", {}, names=False)
FILES = Window(21, "Rasmlar", "dolphin", 0, 0, 500, 1000, True, False, "normal", 601)
PAGE = Window(22, "Yangiliklar", "firefox", 500, 0, 500, 1000, False, False, "normal", 602)


@dataclass
class FakeMouse:
    """Notes what a real mouse would have done."""

    size: tuple[int, int] = (1001, 1001)
    place: tuple[int, int] = (500, 500)
    done: list[Any] = field(default_factory=list)
    closed: bool = False
    typing: bool = False
    seconds_idle: float = 0.0

    def pointer(self) -> tuple[int, int]:
        return self.place

    def move(self, x: int, y: int) -> None:
        self.place = (x, y)

    def hold(self, button: Button) -> None:
        self.done.append((button, self.place))

    def let_go(self, button: Button) -> None:
        if button in ("left", "middle", "right"):
            self.done.append(("open", self.place))

    def under(self, x: int, y: int) -> Window | None:
        return next((window for window in (FILES, PAGE) if window.holds(x, y)), None)

    def types(self) -> bool:
        return self.typing

    def idle(self) -> float:
        return self.seconds_idle

    def close(self) -> None:
        self.closed = True

    def wheel(self) -> list[str]:
        return [one[0] for one in self.done if one[0] not in ("left", "open")]


class Played:
    """A hand whose time goes on only when it is told to."""

    def __init__(self) -> None:
        self.now = 100.0
        self.mouse = FakeMouse()
        self.hand = _Hand(self.mouse, lambda window: window is FILES, lambda: self.now)

    def do(self, does: Does, x: float = 0.0, y: float = 0.0, *, after: float = 0.033) -> None:
        self.now += after
        self.hand.do(Move(does, x, y))

    def rest(self, seconds: float = 0.2) -> None:
        until = self.now + seconds
        while self.now < until:
            self.now += 0.008
            self.hand.glide()

    def aim(self, x: float, y: float) -> None:
        self.do("aim", x, y)
        self.rest()


@pytest.fixture
def played() -> Played:
    return Played()


def test_the_pointer_glides_to_where_the_finger_points(played: Played) -> None:
    played.do("aim", 0.8, 0.5)
    played.hand.glide()
    first = played.mouse.place
    assert 500 < first[0] < 800
    played.rest()
    assert played.mouse.place == (800, 500)
    assert not played.hand.glide(), "it rests"
    # What lies beyond the screen is its edge.
    played.aim(1.7, -0.4)
    assert played.mouse.place == (1000, 0)


def test_two_fingers_that_meet_are_the_left_button(played: Played) -> None:
    played.aim(0.3, 0.3)
    played.do("press", 0.31, 0.3)
    # The hand trembles while the fingers are together. That does not move anything.
    played.aim(0.32, 0.305)
    played.do("release")
    assert played.mouse.done == [("left", (310, 300)), ("open", (310, 300))]


def test_what_is_held_goes_along(played: Played) -> None:
    played.do("press", 0.2, 0.2)
    for step in range(10):
        played.aim(0.2 + step * 0.05, 0.2)
    played.do("release")
    assert played.mouse.done == [("left", (200, 200)), ("open", (650, 200))]


def test_if_the_hand_is_gone_what_it_held_goes_back(played: Played) -> None:
    played.do("press", 0.2, 0.2)
    played.aim(0.7, 0.7)
    played.do("cancel")
    assert played.mouse.done == [("left", (200, 200)), ("open", (200, 200))]
    # Nothing is held any more, so nothing is let go a second time.
    played.do("release")
    played.do("cancel")
    assert len(played.mouse.done) == 2


@pytest.mark.parametrize(
    ("x", "pause", "presses"),
    [
        # Quick enough for the program itself.
        (0.2, 0.25, 2),
        # Among files, it is helped: one of the two would not be seen as belonging to the other.
        (0.2, 0.7, 3),
        # Anywhere else a third click could do something that nobody wants.
        (0.8, 0.7, 2),
        # These are two clicks and nothing else.
        (0.2, 1.4, 2),
    ],
)
def test_two_clicks_open_a_file(played: Played, x: float, pause: float, presses: int) -> None:
    played.do("press", x, 0.5)
    played.do("release", after=0.1)
    played.aim(x + 0.01, 0.51)
    played.do("press", x + 0.01, 0.51, after=pause - 0.3)
    played.do("release")
    places = [place for kind, place in played.mouse.done if kind == "left"]
    assert len(places) == presses
    if pause < 1:
        assert len(set(places)) == 1, "a hand cannot hold still, but programs want both clicks in one place"


def test_thumb_and_middle_finger_scroll(played: Played) -> None:
    played.aim(0.5, 0.5)
    played.do("grab")
    # Less than a hand trembles: nothing.
    played.do("pull", 0, -0.01)
    assert played.mouse.wheel() == []
    for _ in range(10):
        played.do("pull", 0.004, -0.02, after=0.1)
    # The page follows the hand upwards, so what is further down comes into sight.
    assert played.mouse.wheel() == ["down"] * 5
    played.aim(0.9, 0.9)
    assert played.mouse.place == (500, 500), "it stays above what it pulls at"
    for _ in range(4):
        played.do("pull", 0, 0.031, after=0.1)
    assert played.mouse.wheel()[5:] == ["up"] * 3
    played.do("drop", after=0.3)
    played.rest(1)
    assert len(played.mouse.wheel()) == 8, "it was let go at rest"
    played.aim(0.9, 0.9)
    assert played.mouse.place == (900, 900)


def test_sideways_it_scrolls_sideways(played: Played) -> None:
    played.do("grab")
    for _ in range(5):
        played.do("pull", 0.04, 0.01, after=0.1)
    assert set(played.mouse.wheel()) == {"left_wheel"}


def test_what_is_let_go_in_motion_rolls_on_and_comes_to_rest(played: Played) -> None:
    played.do("grab")
    for _ in range(6):
        played.do("pull", 0, -0.05)
    before = len(played.mouse.wheel())
    played.do("drop")
    played.rest(0.3)
    after = len(played.mouse.wheel())
    assert after > before
    played.rest(3)
    assert not played.hand.glide()
    assert len(played.mouse.wheel()) < before + 14
    # A press stops it at once.
    played.do("grab")
    for _ in range(6):
        played.do("pull", 0, -0.05)
    played.do("drop")
    played.do("press", 0.5, 0.5)
    stopped = len(played.mouse.wheel())
    played.rest(1)
    assert len(played.mouse.wheel()) == stopped


def test_the_real_mouse_goes_first(played: Played) -> None:
    played.aim(0.4, 0.4)
    played.mouse.place = (700, 100)
    played.do("aim", 0.41, 0.4)
    played.rest(0.1)
    played.do("press", 0.41, 0.4)
    played.do("release")
    assert played.mouse.place == (700, 100)
    assert played.mouse.done == []
    assert played.hand.look is None, "the hand has nothing to say at the moment"
    # Once it rests, the hand gets the pointer back. But it may just lie there, so it has to move first.
    played.rest(1)
    played.aim(0.42, 0.41)
    played.do("press", 0.42, 0.41)
    assert (played.mouse.place, played.mouse.done) == ((700, 100), [])
    played.aim(0.5, 0.4)
    assert played.mouse.place == (500, 400)
    assert played.hand.look == 0


def test_a_hand_that_comes_back_later_need_not_wait(played: Played) -> None:
    played.aim(0.4, 0.4)
    played.do("cancel")
    played.mouse.place, played.mouse.seconds_idle = (700, 100), 60
    played.aim(0.41, 0.4)
    assert played.mouse.place == (410, 400)


def test_nothing_is_clicked_while_the_user_types(played: Played) -> None:
    played.aim(0.4, 0.4)
    played.mouse.typing = True
    played.aim(0.6, 0.6)
    played.do("press", 0.6, 0.6)
    played.do("release")
    assert (played.mouse.place, played.mouse.done) == ((400, 400), [])
    # What is held already stays held: a name can be typed while something is dragged.
    played.mouse.typing = False
    played.rest(1)
    played.aim(0.7, 0.7)
    played.do("press", 0.7, 0.7)
    played.mouse.typing = True
    played.aim(0.8, 0.8)
    played.do("release")
    assert played.mouse.done == [("left", (700, 700)), ("open", (800, 800))]


def test_the_ring_shows_what_was_understood(played: Played) -> None:
    looks = []
    for does, closing in (
        ("aim", 0.0),
        ("aim", 0.5),
        ("aim", 1.0),
        ("press", 0),
        ("release", 0),
        ("grab", 0),
        ("drop", 0),
    ):
        played.now += 0.033
        played.hand.do(Move(does, 0.5, 0.5, closing))  # type: ignore[arg-type]
        looks.append(played.hand.look)
    assert looks == [0, 2, 5, "pressed", 5, "pulled", 5]
    played.do("cancel")
    assert played.hand.look is None


# With a thread, as it really runs


def until(is_so: Callable[[], bool]) -> None:
    for _ in range(300):
        if is_so():
            return
        time.sleep(0.01)
    raise AssertionError("it has not happened")


def test_it_lets_go_when_the_page_says_nothing_any_more() -> None:
    mouse = FakeMouse()
    air = Air(SESSION, open_mouse=lambda _: mouse, signs=False, patience=0.15)
    assert air.follow([Move("aim", 0.2, 0.2), Move("press", 0.2, 0.2)], "uz")
    until(lambda: mouse.done == [("left", (200, 200))])
    assert air.on
    # The page was closed with the fingers together.
    until(lambda: mouse.closed)
    assert mouse.done == [("left", (200, 200)), ("open", (200, 200))]
    assert not air.on
    # Later it can go on.
    again = FakeMouse()
    air._open_mouse = lambda _: again
    until(lambda: air.follow([Move("aim", 0.9, 0.9)], "uz") and again.place == (900, 900))
    air.close()
    assert again.closed


def test_the_sign_ends_it_and_the_page_is_told() -> None:
    mouse = FakeMouse()
    air = Air(SESSION, open_mouse=lambda _: mouse, signs=False)
    assert air.follow([Move("aim", 0.2, 0.2)], "uz")
    until(lambda: mouse.place == (200, 200))
    air._refuse()
    until(lambda: mouse.closed)
    assert not air.follow([Move("aim", 0.3, 0.3)], "uz")
    # It is only said once: whoever turns the camera on again wants to go on.
    assert air.follow([Move("aim", 0.3, 0.3)], "uz")
    air.close()


def test_without_x11_the_page_is_told_that_it_cannot_be() -> None:
    for kind in ("wayland", "none"):
        air = Air(Session(kind, "", "", {}, names=False), signs=False)
        with pytest.raises(AppError) as refused:
            air.follow([Move("aim", 0.5, 0.5)], "en")
        assert refused.value.status == 503


def test_a_display_that_cannot_be_reached_is_no_secret() -> None:
    def broken(_: str) -> FakeMouse:
        raise OSError("no display")

    air = Air(SESSION, open_mouse=broken, signs=False)
    air.follow([Move("aim", 0.5, 0.5)], "en")
    until(lambda: not air.on)
    with pytest.raises(AppError):
        air.follow([Move("aim", 0.5, 0.5)], "en")


async def test_the_page_moves_it(api: Api, start: Callable[..., Awaitable[Api]]) -> None:
    # Without a desktop of the user.
    moves: list[dict[str, Any]] = [{"does": "aim", "x": 0.25, "y": 0.75, "closing": 0.5}]
    refused = await api.post("/api/desktop/hand", json={"language": "uz", "moves": moves})
    assert (refused.status_code, refused.json()["error"]["code"]) == (503, "no_desktop")

    mouse = FakeMouse()
    air = Air(SESSION, open_mouse=lambda _: mouse, signs=False)
    api = await start(air=air)
    moves += [{"does": "press", "x": 0.25, "y": 0.75}, {"does": "release"}]
    answer = await api.post("/api/desktop/hand", json={"language": "uz", "moves": moves})
    assert answer.json() == {"on": True}
    until(lambda: mouse.done == [("left", (250, 750)), ("open", (250, 750))])
    assert (await api.delete("/api/desktop/hand")).status_code == 204
    until(lambda: mouse.closed)
    for wrong in ({"does": "aim", "x": 28}, {"does": "aim", "closing": 2}, {"does": "type"}):
        assert (await api.post("/api/desktop/hand", json={"language": "uz", "moves": [wrong]})).status_code == 422
