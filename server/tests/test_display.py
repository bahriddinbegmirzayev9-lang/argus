"""The lowest layer, on an invisible display that the test starts itself. The one of the user is never touched."""

import os
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator

import pytest
from PIL import ImageChops
from Xlib import XK, X
from Xlib.display import Display
from Xlib.ext import composite, xtest

from argus.desktop.air import Air, Does, Move
from argus.desktop.eye import Eye
from argus.desktop.pointing import Mark
from argus.desktop.ring import Ring
from argus.desktop.session import look
from argus.desktop.sign import Sign
from argus.desktop.x11 import Interrupted, Screen

pytestmark = pytest.mark.skipif(shutil.which("Xvfb") is None, reason="Xvfb is missing")


@pytest.fixture(scope="module")
def display() -> Iterator[str]:
    ours, theirs = os.pipe()
    # Without 3D: its drivers fall over where there is no graphics card, as in the workshop.
    size = ["-screen", "0", "640x480x24"]
    # Without "-noreset" it begins anew whenever its last window is gone, and refuses whoever comes at that moment.
    command = ["Xvfb", "-displayfd", str(theirs), *size, "-nolisten", "tcp", "-extension", "GLX", "-noreset"]
    with subprocess.Popen(command, pass_fds=[theirs], stderr=subprocess.DEVNULL) as running:  # noqa: S603
        os.close(theirs)
        try:
            with os.fdopen(ours) as told:
                yield f":{told.readline().strip()}"
        finally:
            running.terminate()


class Made:
    """A window of the test, which also does what a window manager does: it says which windows there are."""

    def __init__(self, name: str) -> None:
        self.display = Display(name)
        self.root = self.display.screen().root
        # So that pictures of single windows are kept.
        self.root.composite_redirect_subwindows(composite.RedirectAutomatic)
        colour = self.display.screen().default_colormap.alloc_named_color("red").pixel
        self.window = self.root.create_window(
            100,
            50,
            300,
            200,
            0,
            X.CopyFromParent,
            background_pixel=colour,
            event_mask=X.ButtonPressMask | X.ButtonReleaseMask | X.ButtonMotionMask | X.KeyPressMask,
        )
        self.window.set_wm_name("Sinov")
        self.window.set_wm_class("sinov", "Sinov-Dasturi")
        self.window.map()
        atom, number = self.display.intern_atom, [self.window.id]
        for name_ in ("_NET_CLIENT_LIST_STACKING", "_NET_ACTIVE_WINDOW"):
            self.root.change_property(atom(name_), atom("WINDOW"), 32, number)
        self.display.sync()
        self.window.set_input_focus(X.RevertToParent, X.CurrentTime)
        self.display.sync()

    def everything(self) -> list[tuple[int, int, int, int]]:
        self.display.sync()
        found = []
        while self.display.pending_events():
            event = self.display.next_event()
            if event.type in (X.ButtonPress, X.ButtonRelease, X.MotionNotify, X.KeyPress):
                found.append((event.type, event.event_x, event.event_y, event.detail))
        return found

    def events(self, kind: int) -> list[tuple[int, int, int]]:
        return [(x, y, detail) for type_, x, y, detail in self.everything() if type_ == kind]


def until(is_so: Callable[[], bool]) -> None:
    for _ in range(300):
        if is_so():
            return
        time.sleep(0.01)
    raise AssertionError("it does not become so")


@pytest.fixture
def made(display: str) -> Iterator[Made]:
    window = Made(display)
    yield window
    window.window.destroy()
    window.display.close()


@pytest.fixture
def screen(display: str) -> Iterator[Screen]:
    found = Screen(display)
    yield found
    found.close()


def test_what_is_there(made: Made, screen: Screen) -> None:
    assert screen.size == (640, 480)
    [window] = screen.windows()
    assert (window.title, window.app, window.active) == ("Sinov", "sinov-dasturi", True)
    assert (window.x, window.y, window.width, window.height) == (100, 50, 300, 200)
    assert screen.in_front() == window
    below = screen.under(150, 80)
    assert below is not None and below.id == window.id and screen.under(10, 10) is None
    assert screen.picture().getpixel((150, 80)) == (255, 0, 0)
    assert screen.picture().getpixel((10, 10)) == (0, 0, 0)
    alone = screen.picture_of(window)
    assert alone is not None and alone.size == (300, 200) and alone.getpixel((0, 0)) == (255, 0, 0)


def test_the_mouse_and_the_keyboard(made: Made, screen: Screen) -> None:
    screen.move(150, 80)
    assert screen.pointer() == (150, 80)
    screen.press("left", times=2)
    assert made.events(X.ButtonPress) == [(50, 30, 1), (50, 30, 1)]
    screen.press("down", times=3)
    assert [button for _, _, button in made.events(X.ButtonPress)] == [5, 5, 5]
    assert not screen.held() and screen.idle() < 5
    screen.write("abc шў €", lambda: True)
    assert len(made.events(X.KeyPress)) >= 8
    with pytest.raises(Interrupted) as stopped:
        screen.write("abcdef", iter([True, True, False]).__next__)
    assert stopped.value.typed == 2


def test_something_is_dragged(made: Made, screen: Screen) -> None:
    assert screen.drag((150, 80), (350, 200), lambda: True)
    first, *between, last = made.everything()
    assert first == (X.ButtonPress, 50, 30, 1) and last == (X.ButtonRelease, 250, 150, 1)
    assert {kind for kind, *_ in between} == {X.MotionNotify} and len(between) > 15
    # It begins slowly, so that the program notices what is taken.
    assert between[0][1] - 50 < 5 and between[-1][1:3] == (250, 150)
    assert not screen.held()


def test_what_is_dragged_is_brought_back(made: Made, screen: Screen, display: str) -> None:
    assert not screen.drag((150, 80), (350, 200), iter([*[True] * 9, False]).__next__)
    story = made.everything()
    assert story[-1] == (X.ButtonRelease, 50, 30, 1) and max(x for _, x, _, _ in story) > 80

    # The user moves the mouse at the same time.
    user = Screen(display)
    steps = 0

    def and_the_user() -> bool:
        nonlocal steps
        steps += 1
        x, y = user.pointer()
        user.move(x, y + 9)
        return True

    monkey = screen.move
    try:
        # Its own way goes on from where it had put the mouse, so what the user adds shows after a moment.
        screen.move = lambda x, y: (monkey(x, y), and_the_user())[0]  # type: ignore[method-assign]
        assert not screen.drag((150, 80), (350, 200), lambda: True)
    finally:
        screen.move = monkey  # type: ignore[method-assign]
        user.close()
    assert steps < 40 and not screen.held()


def test_a_sign_above_another_one_is_pressed_as_itself(made: Made, screen: Screen) -> None:
    def typed() -> list[str]:
        found = []
        made.display.sync()
        while made.display.pending_events():
            event = made.display.next_event()
            if event.type == X.KeyPress:
                shifted = 1 if event.state & X.ShiftMask else 0
                found.append(XK.keysym_to_string(made.display.keycode_to_keysym(event.detail, shifted)) or "")
        return [sign for sign in found if sign]

    typed()
    screen.shortcut([], "plus")
    screen.shortcut([], "asterisk", 2)
    screen.shortcut(["Control_L"], "plus")
    screen.shortcut(["Control_L"], "s")
    assert typed() == ["+", "*", "*", "+", "s"]


def test_the_sign_is_on_top_and_can_be_clicked(made: Made, screen: Screen, display: str) -> None:
    clicks: list[bool] = []
    sign = Sign(display, "uz", lambda: clicks.append(True))

    def shows() -> bool:
        found = screen.under(sign.area[0] + 20, sign.area[1] + 20)
        return found is not None and found.app == "argus-sign"

    until(shows)
    x, y, width, height = sign.area
    assert x > 0 and x + width < 640 and sign.covers(x + 5, y + 5) and not sign.covers(x, y + height)
    sign.hide(True)
    until(lambda: not shows())
    sign.hide(False)
    until(shows)
    screen.move(x + width - 10, y + 10)
    screen.press("left")
    until(lambda: bool(clicks))
    sign.end()
    assert clicks == [True] and not shows()


def test_escape_twice_does_the_same_but_only_by_the_user(
    made: Made, screen: Screen, display: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stops(*keys: str, pause: float = 0.0) -> int:
        """How often it stops while a program presses these."""
        found: list[bool] = []
        sign = Sign(display, "uz", lambda: found.append(True))
        until(lambda: screen.under(sign.area[0] + 20, sign.area[1] + 20) is not None and sign.area[2] > 0)
        time.sleep(0.2)
        for key in keys:
            screen.shortcut([], key)
            time.sleep(pause)
        time.sleep(0.2)
        sign.end()
        return len(found)

    assert stops("Escape", "Escape") == 0
    # On this display there is no keyboard but that of programs, so here it stands for the user's.
    monkeypatch.setattr("argus.desktop.sign.own_keyboards", lambda _: set())
    assert stops("Escape", "Escape") == 1
    assert stops("Escape", "Tab", "Escape") == 0
    monkeypatch.setattr("argus.desktop.sign._Escape._WITHIN", 0.1)
    assert stops("Escape", "Escape", pause=0.2) == 0


def test_a_place_is_shown_and_clicks_go_through_it(made: Made, screen: Screen, display: str) -> None:
    made.everything()
    before = screen.picture().convert("RGB")
    mark = Mark(display, (150, 90, 80, 30), "Shu yerni bosing", 30)
    assert mark.is_shown()
    time.sleep(0.15)
    now = screen.picture().convert("RGB")
    # The line is around the place, and what lies inside can still be seen.
    assert now.getpixel((190, 81)) == (138, 180, 255) and now.getpixel((190, 105)) == before.getpixel((190, 105))
    changed = ImageChops.difference(before, now).getbbox()
    assert changed is not None and changed[0] >= 139 and changed[3] > 140
    screen.move(190, 82)
    screen.press("left")
    until(lambda: any(kind == X.ButtonPress for kind, *_ in made.everything()))
    mark.end()
    until(lambda: ImageChops.difference(before, screen.picture().convert("RGB")).getbbox() is None)
    # At the edge its words stay on the screen, and it goes by itself.
    short = Mark(
        display, (600, 460, 40, 20), "Bu juda uzun gap, shuning uchun u bir necha qatorga boʻlinadi, albatta", 0.2
    )
    assert short.is_shown()
    until(lambda: ImageChops.difference(before, screen.picture().convert("RGB")).getbbox() is None)


def test_the_mouse_moves_so_that_one_can_follow_it(made: Made, screen: Screen) -> None:
    screen.move(10, 10)
    begun = time.monotonic()
    assert screen.glide(400, 300, 0.2) and screen.pointer() == (400, 300)
    assert 0.2 <= time.monotonic() - begun < 1.5
    # Without any time, it touches nothing on the way.
    made.everything()
    made.window.change_attributes(event_mask=X.PointerMotionMask)
    made.display.sync()
    screen.move(110, 60)
    made.everything()
    assert screen.glide(380, 240, 0) and screen.pointer() == (380, 240)
    assert [kind for kind, *_ in made.everything()] == [X.MotionNotify]


def test_open_menus_are_noticed(made: Made, screen: Screen, display: str) -> None:
    mark = Mark(display, (150, 90, 80, 30), "Shu yer", 30)
    assert mark.is_shown() and not screen.has_menu_open()
    mark.end()
    menu = made.root.create_window(120, 80, 140, 90, 0, X.CopyFromParent, override_redirect=True)
    small = made.root.create_window(0, 0, 32, 32, 0, X.CopyFromParent, override_redirect=True)
    small.map()
    made.display.sync()
    assert not screen.has_menu_open()
    menu.map()
    made.display.sync()
    assert screen.has_menu_open()
    for window in (menu, small):
        window.destroy()
    made.display.sync()
    assert not screen.has_menu_open()


def test_the_sign_of_the_hand_makes_itself_small(
    made: Made, screen: Screen, display: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("argus.desktop.sign._READ", 0.3)
    monkeypatch.setattr("argus.desktop.sign._LEAVE", 0.2)
    screen.move(600, 400)
    clicks: list[bool] = []
    sign = Sign(display, "uz", lambda: clicks.append(True), whose="hand")
    until(lambda: sign.area[2] > 200)
    until(lambda: sign.area[2] < 60)
    left, top, width, height = sign.area
    assert top == 0 and height < 16
    # The pointer at the edge brings it out again. Its words do nothing, its button does.
    screen.move(left + width // 2, 2)
    until(lambda: sign.area[2] > 200)
    left, top, width, height = sign.area
    screen.move(left + 30, 20)
    screen.press("left")
    time.sleep(0.15)
    assert not clicks
    screen.move(left + width - 10, 20)
    screen.press("left")
    until(lambda: bool(clicks))
    sign.end()


def test_the_hand_moves_presses_and_drags(made: Made, screen: Screen, display: str) -> None:
    air = Air(look({"DISPLAY": display}), signs=False)

    def at(does: Does, x: int, y: int) -> Move:
        return Move(does, x / 639, y / 479)

    air.follow([at("aim", 150, 100)], "en")
    until(lambda: screen.pointer() == (150, 100))
    air.follow([at("press", 150, 100), at("aim", 250, 180), Move("release")], "en")
    seen: list[tuple[int, int, int, int]] = []

    def let_go() -> bool:
        seen.extend(made.everything())
        return any(kind == X.ButtonRelease for kind, *_ in seen)

    until(let_go)
    assert seen[0] == (X.ButtonPress, 50, 50, 1)
    assert seen[-1] == (X.ButtonRelease, 150, 130, 1)
    air.follow([Move("grab"), Move("pull", 0, -0.05), Move("pull", 0, -0.05), Move("drop")], "en")
    until(lambda: any(button == 5 for _, _, button in made.events(X.ButtonPress)))
    air.close()


def test_a_ring_around_the_pointer_lets_everything_through(made: Made, screen: Screen, display: str) -> None:
    ring = Ring(display)
    ring.show((200, 120), 0)

    def shows() -> bool:
        picture = screen.picture()
        return any(picture.getpixel((200 + x, 120)) != (255, 0, 0) for x in range(15, 30))

    until(shows)
    assert screen.picture().getpixel((200, 120)) == (255, 0, 0), "it is hollow"
    assert (found := screen.under(222, 120)) is not None and found.app == "sinov-dasturi"
    screen.move(222, 120)
    screen.press("left")
    until(lambda: bool(made.events(X.ButtonPress)))
    ring.show((200, 120), "pressed")
    until(lambda: screen.picture().getpixel((200, 120)) != (255, 0, 0))
    ring.show((200, 120), None)
    until(lambda: not shows())
    ring.close()


def test_typing_is_seen_but_not_ctrl(made: Made, screen: Screen) -> None:
    def key(name: str, kind: int) -> None:
        xtest.fake_input(made.display, kind, made.display.keysym_to_keycode(XK.string_to_keysym(name)))
        made.display.sync()

    assert not screen.types()
    key("Control_L", X.KeyPress)
    assert screen.held() and not screen.types()
    key("a", X.KeyPress)
    assert screen.types()
    key("a", X.KeyRelease)
    key("Control_L", X.KeyRelease)
    assert not screen.types()


@pytest.fixture
def eye(screen: Screen) -> Eye:
    found = screen.watch()
    # Everything would go on without it, only slower. So nobody would notice that it is missing.
    assert found is not None
    return found


def test_an_answer_is_noticed_as_soon_as_it_is_there(made: Made, screen: Screen, eye: Eye) -> None:
    window = made.window.id
    # That there is a window is nothing new.
    assert eye.last_change(window, 0) < 0
    began = time.monotonic()
    assert not screen.settle(window, began, 0.15)
    assert 0.14 < time.monotonic() - began < 1
    # A cursor that blinks is no answer.
    began = time.monotonic()
    made.window.clear_area(20, 20, 2, 18)
    made.display.sync()
    assert not screen.settle(window, began, 0.15)
    began = time.monotonic()
    made.window.clear_area(0, 0, 200, 100)
    made.display.sync()
    assert screen.settle(window, began, 5, calm=0.1)
    assert time.monotonic() - began < 1


def test_only_what_belongs_to_a_window_is_its_answer(made: Made, screen: Screen, eye: Eye, display: str) -> None:
    window, began = made.window.id, time.monotonic()

    def answers(one: int) -> bool:
        return eye.last_change(one, began) > began

    other = made.root.create_window(420, 50, 200, 200, 0, X.CopyFromParent, background_pixel=1)
    other.set_wm_class("boshqa", "Boshqa")
    other.map()
    made.display.sync()
    # Something new on the desktop may be a question of the program.
    until(lambda: answers(window))
    time.sleep(0.1)
    began = time.monotonic()
    other.clear_area(0, 0, 200, 200)
    made.display.sync()
    until(lambda: answers(other.id))
    assert not answers(window)
    # What the assistant shows by itself says nothing about the programs.
    began = time.monotonic()
    sign = Sign(display, "uz", lambda: None, whose="eye")
    until(lambda: sign.area[2] > 200)
    assert not screen.settle(window, began, 0.3)
    sign.end()
    began = time.monotonic()
    menu = made.root.create_window(120, 80, 140, 90, 0, X.CopyFromParent, override_redirect=True)
    menu.map()
    made.display.sync()
    assert screen.settle(window, began, 5, calm=0.05)
    menu.destroy()
    other.destroy()
    made.display.sync()


def test_that_the_user_does_something_is_noticed(made: Made, screen: Screen, eye: Eye) -> None:
    assert eye.pressed < 0
    screen.move(200, 120)
    time.sleep(0.05)
    assert eye.pressed < 0
    began = time.monotonic()
    screen.press("left")
    until(lambda: eye.pressed > began)
    after_click, began = eye.pause, time.monotonic()
    # Other programs get what it was. The eye only knows that there was something.
    until(lambda: bool(made.events(X.ButtonPress)))
    screen.shortcut([], "a")
    until(lambda: eye.pressed > began)
    assert eye.pause > after_click


def test_nobody_watches_without_a_reason(screen: Screen, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("argus.desktop.eye._TURN", 0.01)
    monkeypatch.setattr("argus.desktop.eye._REST", 0.05)
    first = screen.watch()
    assert first is not None and screen.watch() is first
    until(lambda: not first.is_open)
    second = screen.watch()
    assert second is not None and second is not first
    screen.rest()
    assert not second.is_open


def test_the_session_of_whoever_runs_this_is_only_looked_at() -> None:
    found = look()
    assert found.kind in ("x11", "wayland", "none")
    assert not {name for name in found.environment if "KEY" in name or "TOKEN" in name}
