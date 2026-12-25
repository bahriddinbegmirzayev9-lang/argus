"""The desktop as the assistant and its page use it: one thing after the other, and only what `guard` allows.

Everything that touches the display runs in a thread of its own. Before anything is clicked or typed, the window is
looked for again: it may have moved, it may show something else by now, or the user may be using the mouse themselves.
"""

import asyncio
import logging
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from functools import partial
from typing import Any, Literal

from PIL import Image, ImageDraw

from ..errors import AppError, ErrorCode
from ..schemas import Care, Pace
from . import guard
from .hand import Hand
from .live import Live
from .pictures import Shot, looks_alike, shot_of
from .pointing import Mark
from .programs import Program, Programs
from .session import Session
from .sign import Sign
from .tree import SYSTEM_PYTHON, Tree
from .x11 import Deed, Interrupted, Screen, Window

log = logging.getLogger(__name__)

type How = Literal["left", "double", "right", "scroll_up", "scroll_down"]
type Names = Literal["on", "off", "missing"]
#: A button or the like, or a place on the screen.
type Spot = tuple[Control | None, tuple[int, int] | None]
type ReadTree = Callable[[Window], dict[str, Any] | None]

#: The user has to rest for this long before the mouse is taken, and for at most this long that is waited for.
_REST, _PATIENCE = 0.7, 8.0
#: How long a program has to show the first sign that it has noticed a click, and what was typed.
_ANSWERS, _WRITES = 0.6, 0.3
#: A command has said what it has to say once nothing new has come for so long.
_SILENT = 0.9
#: How long the desktop may take to bring the next window to the front after one has gone.
_NEXT = 0.5
#: How far the mouse may be from where it was left before that means that the user has taken it.
_NUDGE = 25
_OPENING = 15.0
#: How long a new window has to be there to count.
_STAYS = 0.6
_ROLES_TO_WRITE = frozenset({"field", "number field", "list to choose from"})


@dataclass(frozen=True, slots=True)
class Control:
    """A button, a field or a text in a window."""

    number: int
    role: str
    name: str
    value: str
    marks: tuple[str, ...]
    x: int
    y: int
    width: int
    height: int

    @property
    def middle(self) -> tuple[int, int]:
        return self.x + self.width // 2, self.y + self.height // 2

    @property
    def label(self) -> str:
        return f"{self.role} “{self.name}”" if self.name else self.role


@dataclass(frozen=True, slots=True)
class Open:
    """A window, and what may be done with it."""

    window: Window
    care: Care
    #: As the menu calls it, or as it calls itself.
    program: str
    #: Whether it shows files. What is dragged there is moved.
    files: bool = False

    @property
    def is_own(self) -> bool:
        """Whether it is the page of the assistant itself."""
        return guard.is_own_page(self.window.title)


@dataclass(frozen=True, slots=True)
class Sight:
    """What there was to see. A model names windows and buttons by the numbers that they have here."""

    size: tuple[int, int]
    #: From the one in front to the lowest.
    windows: tuple[Open, ...]
    #: How many there are that nobody but the user may see.
    unseen: int = 0
    #: The one that was looked at. None: the whole screen.
    at: int | None = None
    controls: tuple[Control, ...] = ()
    more: bool = False
    shot: Shot | None = None
    #: Whether the user had given full control.
    full: bool = False
    #: When that was, and whether something was drawn after the step before it.
    seen: float = 0.0
    stirred: bool = False

    @property
    def open(self) -> Open | None:
        return None if self.at is None else self.windows[self.at - 1]

    def window(self, number: int) -> Open:
        if not 1 <= number <= len(self.windows):
            raise AppError(404, ErrorCode.NOT_FOUND, f"There is no window {number}. Look at the screen again.")
        return self.windows[number - 1]

    def control(self, number: int) -> Control:
        found = next((control for control in self.controls if control.number == number), None)
        if found is None:
            raise AppError(404, ErrorCode.NOT_FOUND, f"There is no [{number}] in this window. Look at it again.")
        return found

    def at_point(self, x: int, y: int) -> Control | None:
        """The smallest part of the window that lies there."""
        holding = [c for c in self.controls if c.x <= x < c.x + c.width and c.y <= y < c.y + c.height]
        return min(holding, key=lambda c: c.width * c.height, default=None)

    @property
    def programs(self) -> str:
        """Whose windows can be seen. A "yes" to looking at these does not cover others."""
        seen = {one.window.app for one in self.windows if not one.window.hidden}
        return "|".join(sorted(seen))


@dataclass(frozen=True, slots=True)
class Glance:
    """What lies in front of the user at this moment, without a closer look."""

    #: The first window that others may see, and the first one of all. The assistant's own page may lie above.
    front: Open | None
    top: Open | None
    changed: float
    pointer: tuple[int, int]


#: How many seconds the pointer takes to where it clicks.
_PACES: dict[Pace, float] = {"quick": 0.0, "usual": 0.25, "slow": 0.9}
#: For how many seconds a place is shown.
_MARKED = 20.0


@dataclass(slots=True)
class _Holder:
    who: str
    sign: Sign | None = None


def describe(sight: Sight) -> str:
    """For a model, and for the user before it is sent to one."""
    lines = [f"The screen is {sight.size[0]}x{sight.size[1]}. Its windows, the one in front first:"]
    for number, one in enumerate(sight.windows, 1):
        marks = [
            *(["minimised"] if one.window.hidden else []),
            *(["you may look at it, but not use it"] if one.care == "look" else []),
            *(["what you type there is a command"] if one.care == "commands" else []),
        ]
        said = f" ({'; '.join(marks)})" if marks else ""
        lines.append(f'{number}. {one.program}: "{one.window.title}"{said}')
    if not sight.windows:
        lines.append("none")
    if sight.unseen:
        lines.append(f"There are {sight.unseen} more that only the user may see.")
    if sight.at is None:
        return "\n".join(lines)
    lines.append(f"\nWindow {sight.at} has:")
    for control in sight.controls:
        value = f' with "{control.value}"' if control.value else ""
        marks = [f" ({', '.join(control.marks)})"] if control.marks else []
        name = f' "{control.name}"' if control.name else ""
        lines.append(f"[{control.number}] {control.role}{name}{value}{''.join(marks)}")
    if not sight.controls:
        lines.append("nothing that it tells other programs about")
    if sight.more:
        lines.append("and more, which is not listed")
    return "\n".join(lines)


class Desktop:
    def __init__(
        self,
        session: Session,
        *,
        open_screen: Callable[[str], Screen] = Screen,
        read_tree: ReadTree | None = None,
        programs: Programs | None = None,
        signs: bool = True,
    ) -> None:
        self.session = session
        self.programs = programs or Programs(session.environment)
        self.hand = Hand()
        #: Whether a question waits for the user. While it does, nothing here may press anything.
        self.is_asking: Callable[[], bool] = lambda: False
        #: Ends the work on an answer, because the user has clicked on the sign.
        self.stop_answer: Callable[[str], None] = lambda _: None
        self._open_screen = open_screen
        self._tree = Tree(session.environment)
        self._read_tree = read_tree or self._tree.read
        self._signs = signs
        self._screen: Screen | None = None
        self._thread = ThreadPoolExecutor(1, thread_name_prefix="desktop")
        self._stopped = threading.Event()
        self._holder: _Holder | None = None
        self._mark: Mark | None = None
        self.pace: Pace = "usual"
        #: Whether the user lets it watch, and what it has seen then.
        self.live = Live(self, signs=signs)
        #: Whether the system has what it takes to ask programs for their buttons.
        self._can_read = False

    # What there is

    @property
    def works(self) -> bool:
        return self.session.kind == "x11"

    def _display(self) -> Screen:
        if not self.works:
            raise AppError(503, ErrorCode.NO_DESKTOP, "Argus can only see and use a desktop that runs with X11.")
        if self._screen is None:
            try:
                self._screen = self._open_screen(self.session.display)
            except Exception as error:
                log.warning("The display could not be opened: %s", error)
                raise AppError(503, ErrorCode.NO_DESKTOP, "The display cannot be reached.") from None
        return self._screen

    async def _do[T](self, work: Callable[[], T]) -> T:
        """In the thread of the display. Whoever is stopped meanwhile takes the hands off at once."""
        waiting = asyncio.get_running_loop().run_in_executor(self._thread, work)
        try:
            return await asyncio.shield(waiting)
        except asyncio.CancelledError:
            self._stopped.set()
            try:
                await asyncio.wait({waiting})
            finally:
                self._stopped.clear()
            raise
        except (OSError, EOFError) as error:
            log.warning("The connection to the display is lost: %s", error)
            self._screen = None
            raise AppError(503, ErrorCode.NO_DESKTOP, "The connection to the display was lost.") from None
        except AppError:
            raise
        except Exception as error:
            if type(error).__module__.startswith("Xlib"):
                self._screen = None
                raise AppError(503, ErrorCode.NO_DESKTOP, "The display did not answer.") from None
            raise

    def close(self) -> None:
        self.release()
        self._thread.submit(self._forget)
        self._thread.shutdown()

    def _forget(self) -> None:
        self._tree.close()
        if self._screen is not None:
            self._screen.close()
            self._screen = None

    def _run(self, *command: str) -> str | None:
        """A question to the system. None if there is no answer."""
        if shutil.which(command[0]) is None:
            return None
        try:
            done = subprocess.run(  # noqa: S603
                command,
                env=dict(self.session.environment),
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout.strip() if done.returncode == 0 else None

    def _is_locked(self) -> bool:
        number = self.session.environment.get("XDG_SESSION_ID")
        if not number:
            return False
        return self._run("loginctl", "show-session", number, "-p", "LockedHint", "--value") == "yes"

    async def is_locked(self) -> bool:
        return self.works and await asyncio.to_thread(self._is_locked)

    _STATUS = ("--user", "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Status", "IsEnabled")

    async def names(self) -> Names:
        """Whether programs tell others what their buttons are called."""

        def look() -> Names:
            check = "import gi; gi.require_version('Atspi', '2.0'); from gi.repository import Atspi"
            self._can_read = self._can_read or self._run(SYSTEM_PYTHON, "-I", "-c", check) is not None
            if not self._can_read:
                return "missing"
            bus, *where = self._STATUS
            return "on" if self._run("busctl", bus, "get-property", *where) == "b true" else "off"

        return await asyncio.to_thread(look)

    async def turn_names_on(self) -> None:
        """The switch that screen readers use too. The desktop remembers it."""
        bus, *where = self._STATUS
        done = await asyncio.to_thread(self._run, "busctl", bus, "set-property", *where, "b", "true")
        if done is None:
            raise AppError(503, ErrorCode.NO_DESKTOP, "the desktop has not taken it")

    # Windows

    def _windows(self, *, full: bool = False) -> list[Open]:
        """From the one in front to the lowest, without the parts of the desktop itself."""
        return [
            self._known(window, full=full)
            for window in reversed(self._display().windows())
            if window.kind in ("normal", "dialog")
        ]

    def _known(self, window: Window, *, full: bool = False) -> Open:
        program = self.programs.of_window(window.app)
        kinds = program.kinds if program else ()
        care = guard.care_for(window.app, window.title, kinds, known=program is not None, full=full)
        files = program is not None and "FileManager" in program.kinds
        return Open(window, care, program.name if program else window.app or "a program", files)

    async def windows(self, *, full: bool = False) -> list[Open]:
        return await self._do(partial(self._windows, full=full))

    def opens_twice(self, window: Window) -> bool:
        """Whether things in it are usually opened with two clicks: files, and what lies on the desktop."""
        return window.kind == "desktop" or self._known(window).files

    async def size(self) -> tuple[int, int]:
        return await self._do(lambda: self._display().size)

    def _again(self, window: Window, *, full: bool = False) -> Open:
        """The same window as it is now."""
        found = next((one for one in self._windows(full=full) if one.window.id == window.id), None)
        if found is None:
            raise AppError(404, ErrorCode.NOT_FOUND, "This window is not there any more. Look at the screen again.")
        return found

    # Looking

    def _controls(self, window: Window) -> tuple[tuple[Control, ...], bool]:
        found = self._read_tree(window)
        if found is None:
            return (), False
        # Some programs count in larger points than the display.
        frame = found.get("frame") or [0, 0, 0, 0]
        scale = window.width / frame[2] if frame[2] else 1.0
        scale = scale if 1.2 < scale < 4 else 1.0
        controls = tuple(
            Control(number, role, name, value, tuple(marks), *(round(part * scale) for part in area))
            for number, (role, name, value, marks, *area) in enumerate(found["controls"], 1)
        )
        return controls, bool(found.get("more"))

    def _look(
        self, number: int | None, before: Sight | None, *, picture: bool, full: bool, wanted: Window | None = None
    ) -> Sight:
        """At one of the windows of `before`, at the whole screen (0), or at what the user has in front of them."""
        if self._is_locked():
            raise AppError(409, ErrorCode.LOCKED, "The screen is locked.")
        self.clear_marks()
        # From now on it is known what changes.
        self._display().watch()
        wanted = before.window(number).window if number and before else wanted
        now, everything = time.monotonic(), self._windows(full=full)
        seen = tuple(one for one in everything if one.care != "hidden")
        sight = Sight(self._display().size, seen, len(everything) - len(seen), full=full, seen=now)
        if number == 0:
            return replace(sight, shot=self._whole(everything) if picture else None)
        if number and wanted is None:
            wanted = sight.window(number).window
        at = next(
            (
                place
                for place, one in enumerate(seen, 1)
                if (one.window.id == wanted.id if wanted else not one.window.hidden)
            ),
            None,
        )
        if at is None:
            if wanted is not None:
                raise AppError(404, ErrorCode.NOT_FOUND, "This window is not there any more. Look again.")
            return sight
        window = seen[at - 1].window
        if window.hidden:
            raise AppError(409, ErrorCode.NOT_THERE, "This window is minimised. First show it with use_window.")
        controls, more = self._controls(window)
        return replace(sight, at=at, controls=controls, more=more, shot=self._of(window) if picture else None)

    async def look(
        self, number: int | None = None, before: Sight | None = None, *, picture: bool = False, full: bool = False
    ) -> Sight:
        """`full`: the user has given full control, so more of what is seen can be used afterwards."""
        return await self._do(partial(self._look, number, before, picture=picture, full=full))

    def _look_at_new(self, window: Window | None, *, picture: bool, full: bool) -> Sight:
        screen, began = self._display(), time.monotonic()
        screen.watch()
        # If a window has gone, it takes a moment until the next one is in front.
        while (new := window or screen.in_front()) is None and time.monotonic() - began < _NEXT:
            time.sleep(0.03)
        if new is not None:
            screen.settle(new.id, began, _WRITES)
        return self._look(None, None, picture=picture, full=full, wanted=window)

    async def look_at_new(self, window: Window | None, *, picture: bool = False, full: bool = False) -> Sight:
        """At one that has just come up or to the front, as soon as it has drawn what it has. None: whichever is."""
        return await self._do(partial(self._look_at_new, window, picture=picture, full=full))

    def _glance(self, since: float) -> Glance:
        screen, now = self._display(), time.monotonic()
        eye = screen.watch()
        there = [one for one in self._windows(full=True) if not one.window.hidden]
        front = next((one for one in there if one.care != "hidden"), None)
        changed = now if eye is None or front is None else eye.last_change(screen.frame_of(front.window.id), since)
        return Glance(front, there[0] if there else None, changed, screen.pointer())

    async def glance(self, since: float) -> Glance:
        """What the user has in front of them, and when something was drawn there last."""
        return await self._do(partial(self._glance, since))

    def _is_silent(self, window: Window, since: float) -> bool:
        eye = self._display().watch()
        if eye is None:
            return False
        last = eye.last_change(self._display().frame_of(window.id), since)
        return last > since and time.monotonic() - last >= _SILENT

    def _has_acted(self, since: float) -> bool | None:
        """Whether the user has done something since then and does not go on. None: it was in the assistant's page."""
        eye = self._display().watch()
        if eye is None or eye.pressed <= since or time.monotonic() - eye.pressed < eye.pause:
            return False
        front = next((one for one in self._windows(full=True) if one.window.active), None)
        return None if front is not None and front.is_own else True

    async def wait_for_user(self, seconds: float, heard: Callable[[], bool]) -> bool:
        """Until the user has clicked or typed something, or `heard` says that they talk. Whether they have acted."""
        began = since = time.monotonic()
        while time.monotonic() - began < seconds and not heard():
            now = time.monotonic()
            acted = await self._do(partial(self._has_acted, since))
            if acted:
                return True
            if acted is None:
                since = now
            await asyncio.sleep(0.1)
        return False

    async def wait_for_change(
        self, window: Window, since: float, seconds: float, heard: Callable[[], bool] = lambda: False
    ) -> None:
        """Until a window has shown something new and then stays as it is for a moment, or until the time is over."""
        until = time.monotonic() + seconds
        while (left := until - time.monotonic()) > 0 and not heard():
            if await self._do(partial(self._is_silent, window, since)):
                return
            await asyncio.sleep(min(left, 0.1))

    def _of(self, window: Window) -> Shot | None:
        image = self._display().picture_of(window)
        if image is None and self._is_free(window):
            left, top = max(0, window.x), max(0, window.y)
            image = self._everything().crop((left, top, window.x + window.width, window.y + window.height))
        return None if image is None else shot_of(image, max(0, window.x), max(0, window.y))

    def _is_free(self, window: Window) -> bool:
        """Whether no other window covers a part of this one, and all of it is on the screen."""
        width, height = self._display().size
        if window.x + window.width > width or window.y + window.height > height:
            return False
        above = []
        for one in self._windows():
            if one.window.id == window.id:
                break
            above.append(one.window)
        return not any(
            not other.hidden
            and other.x < window.x + window.width
            and window.x < other.x + other.width
            and other.y < window.y + window.height
            and window.y < other.y + other.height
            for other in above
        )

    def _point_out(
        self, sight: Sight, control: Control | None, point: tuple[int, int] | None, words: str, seconds: float
    ) -> bool:
        now = self._again(_looked_at(sight).window, full=sight.full)
        x, y = self._place(sight, now, control, point)
        width, height = (control.width, control.height) if control else (0, 0)
        self.clear_marks()
        self._mark = Mark(self.session.display, (x - width // 2, y - height // 2, width, height), words, seconds)
        return self._mark.is_shown()

    async def point_out(
        self,
        sight: Sight,
        control: Control | None,
        point: tuple[int, int] | None,
        words: str,
        seconds: float = _MARKED,
    ) -> bool:
        """Shows the user a place in a window, for a while. Returns whether it can be seen."""
        return await self._do(partial(self._point_out, sight, control, point, words, seconds))

    def clear_marks(self) -> None:
        if self._mark is not None:
            self._mark.end()
            self._mark = None

    async def picture(self, window: Window) -> Shot | None:
        return await self._do(lambda: self._of(self._again(window).window))

    def _everything(self) -> Image.Image:
        """All that is on the screen now but the sign."""
        sign = self._holder.sign if self._holder else None
        if sign is not None:
            sign.hide(True)
            time.sleep(0.12)
        try:
            return self._display().picture()
        finally:
            if sign is not None:
                sign.hide(False)

    def _whole(self, windows: Sequence[Open]) -> Shot:
        """Everything, with black where a window lies that only the user may see."""
        image = self._everything()
        covered = Image.new("1", image.size)
        pen = ImageDraw.Draw(covered)
        for one in reversed(windows):
            window = one.window
            if not window.hidden:
                area = (window.x, window.y, window.x + window.width - 1, window.y + window.height - 1)
                pen.rectangle(area, fill=int(one.care == "hidden"))
        image.paste("#000000", mask=covered)
        return shot_of(image, 0, 0)

    # Using it

    def take(self, who: str, language: str) -> None:
        """One answer at a time has the mouse, until it ends."""
        if self._holder is not None and self._holder.who != who:
            raise AppError(409, ErrorCode.BUSY, "Another answer is using the mouse and the keyboard at the moment.")
        if self.is_asking():
            raise AppError(409, ErrorCode.BUSY, "The user is just deciding about something. Try again afterwards.")
        if self._holder is None:
            self._holder = _Holder(who)
            if self._signs:
                loop = asyncio.get_running_loop()

                def stop() -> None:
                    loop.call_soon_threadsafe(self.stop_answer, who)

                self._holder.sign = Sign(self.session.display, language, stop)

    def release(self, who: str | None = None) -> None:
        if self._holder is not None and who in (None, self._holder.who):
            holder, self._holder = self._holder, None
            if holder.sign is not None:
                holder.sign.end()

    @property
    def holder(self) -> str | None:
        """The answer that has the mouse now."""
        return self._holder.who if self._holder else None

    def _wait_for_rest(self) -> None:
        """The user goes first."""
        screen, until = self._display(), time.monotonic() + _PATIENCE
        while True:
            idle, own = screen.idle(), self.hand.seconds
            if not screen.held() and (idle >= _REST or idle >= own - 0.05):
                return
            if time.monotonic() > until or self._stopped.is_set():
                raise AppError(
                    409,
                    ErrorCode.USER_ACTIVE,
                    "The user is using the mouse or the keyboard themselves. Do not go on with this now. Say what is "
                    "left to do.",
                )
            time.sleep(0.1)

    def _ready(self, sight: Sight) -> Open:
        """The window that was looked at, in front of all others, and nothing in the way."""
        self.clear_marks()
        self._display().watch()
        target = _looked_at(sight).window
        if self._is_locked():
            raise AppError(409, ErrorCode.LOCKED, "The screen is locked.")
        self._wait_for_rest()
        now = self._again(target, full=sight.full)
        if now.care in ("look", "hidden"):
            raise guard.hands_off(now.program, now.care)
        screen = self._display()
        if not now.window.active or now.window.hidden:
            self.hand.used()
            screen.do(target.id, "show")
            until = time.monotonic() + 2
            while not (now := self._again(target, full=sight.full)).window.active:
                if time.monotonic() > until:
                    raise AppError(409, ErrorCode.NOT_THERE, "The window could not be brought to the front.")
                time.sleep(0.05)
            time.sleep(0.15)
        return now

    @contextmanager
    def _nothing_on_top(self, now: Open, *places: tuple[int, int]) -> Iterator[None]:
        """Neither the sign nor another program is in the way at these places."""
        screen = self._display()
        sign = self._holder.sign if self._holder else None
        hides = sign is not None and any(sign.covers(*place) for place in places)
        if sign is not None and hides:
            sign.hide(True)
            time.sleep(0.12)
        try:
            for place in places:
                under = screen.under(*place)
                if under is None or (under.id != now.window.id and under.app != now.window.app):
                    raise AppError(409, ErrorCode.NOT_THERE, "Something else lies on top of this place. Look again.")
            self.hand.used()
            yield
            self.hand.used()
        finally:
            if sign is not None and hides:
                sign.hide(False)

    def _press_at(self, now: Open, place: tuple[int, int], how: How) -> float:
        """Returns the moment right before it was pressed."""
        screen = self._display()
        with self._nothing_on_top(now, place):
            if not screen.glide(*place, 0 if screen.has_menu_open() else _PACES[self.pace]):
                raise AppError(409, ErrorCode.USER_ACTIVE, "The user has taken the mouse. Look before you go on.")
            time.sleep(0.06)
            pressed = time.monotonic()
            match how:
                case "scroll_up":
                    screen.press("up", times=5)
                case "scroll_down":
                    screen.press("down", times=5)
                case "double":
                    screen.press("left", times=2)
                case _:
                    screen.press(how)
        return pressed

    def _place(
        self, sight: Sight, now: Open, control: Control | None, point: tuple[int, int] | None
    ) -> tuple[int, int]:
        """Where to click. A button is looked for again: the window may have moved, or show something else."""
        former = sight.windows[(sight.at or 1) - 1].window
        moved = now.window.x - former.x, now.window.y - former.y
        if control is None:
            assert point is not None  # noqa: S101
            if (now.window.width, now.window.height) != (former.width, former.height):
                raise AppError(409, ErrorCode.CHANGED, "The window has another size now. Look at it again.")
            fresh = self._of(now.window)
            if sight.shot is not None and fresh is not None and not looks_alike(sight.shot, fresh, point):
                raise AppError(409, ErrorCode.CHANGED, "This place looks different now. Look at the window again.")
            return point[0] + moved[0], point[1] + moved[1]
        alike = [c for c in self._controls(now.window)[0] if (c.role, c.name) == (control.role, control.name)]
        if not alike:
            raise AppError(409, ErrorCode.CHANGED, f"The {control.label} is not there any more. Look again.")
        x, y = control.middle[0] + moved[0], control.middle[1] + moved[1]
        nearest = min(alike, key=lambda c: abs(c.middle[0] - x) + abs(c.middle[1] - y))
        if "off" in nearest.marks:
            raise AppError(409, ErrorCode.NOT_THERE, f"The {control.label} cannot be used at the moment.")
        return nearest.middle

    def _click(
        self, sight: Sight, control: Control | None, point: tuple[int, int] | None, how: How, *, picture: bool
    ) -> Sight:
        now = self._ready(sight)
        pressed = self._press_at(now, self._place(sight, now, control, point), how)
        return self._afterwards(now, pressed, full=sight.full, picture=picture)

    async def click(
        self,
        sight: Sight,
        control: Control | None,
        point: tuple[int, int] | None,
        how: How,
        *,
        picture: bool = False,
    ) -> Sight:
        """`picture`: whether what is seen afterwards is to have one, here and below."""
        return await self._do(partial(self._click, sight, control, point, how, picture=picture))

    def _drag(self, sight: Sight, start: Spot, end: Spot, *, picture: bool) -> Sight:
        now = self._ready(sight)
        taken, goal = self._place(sight, now, *start), self._place(sight, now, *end)
        if taken == goal:
            raise AppError(422, ErrorCode.BAD_ARGUMENTS, "Both are the same place.")
        screen = self._display()

        def may_go_on() -> bool:
            self.hand.used()
            if self._stopped.is_set():
                return False
            front = screen.in_front()
            return front is None or front.app == now.window.app

        with self._nothing_on_top(now, taken, goal):
            arrived = screen.drag(taken, goal, may_go_on)
        if not arrived:
            raise AppError(
                409,
                ErrorCode.USER_ACTIVE,
                "It was brought back: the user has taken the mouse, or something else has come to the front. Look "
                "before you go on.",
            )
        return self._afterwards(now, time.monotonic(), full=sight.full, picture=picture, patience=_WRITES)

    async def drag(self, sight: Sight, start: Spot, end: Spot, *, picture: bool = False) -> Sight:
        return await self._do(partial(self._drag, sight, start, end, picture=picture))

    def _write(
        self, sight: Sight, text: str, control: Control | None, *, command: bool, picture: bool
    ) -> tuple[Sight, bool | None]:
        now = self._ready(sight)
        if control is not None:
            pressed = self._press_at(now, self._place(sight, now, control, None), "left")
            self._display().settle(now.window.id, pressed, _WRITES)
        self._check_cursor(now, command=command)
        screen = self._display()
        start, count = screen.pointer(), 0

        def may_go_on() -> bool:
            nonlocal count
            self.hand.used()
            count += 1
            if self._stopped.is_set():
                return False
            if count % 8:
                return True
            # Something may have come up in front, and the user may have taken the mouse.
            x, y = screen.pointer()
            front = screen.in_front()
            still = front is not None and front.id == now.window.id
            return still and abs(x - start[0]) + abs(y - start[1]) <= _NUDGE

        try:
            screen.write(text, may_go_on)
        except Interrupted as error:
            raise AppError(
                409,
                ErrorCode.USER_ACTIVE,
                f"Only the first {error.typed} characters were typed: the user has taken the mouse, or something "
                "else has come to the front. Look before you go on.",
            ) from None
        except KeyError:
            raise AppError(422, ErrorCode.BAD_ARGUMENTS, "Some of these characters cannot be typed.") from None
        # What a command says may take longer than what a field shows.
        sent = command and text.endswith("\n")
        after = self._afterwards(
            now,
            time.monotonic(),
            full=sight.full,
            picture=picture,
            patience=_ANSWERS if sent else _WRITES,
            calm=_SILENT if sent else None,
        )
        field_now = _focused(after.controls)
        if field_now is None or field_now.role not in _ROLES_TO_WRITE:
            return after, None
        return after, " ".join(text.split()) in " ".join(f"{field_now.name} {field_now.value}".split())

    async def write(
        self, sight: Sight, text: str, control: Control | None, *, command: bool = False, picture: bool = False
    ) -> tuple[Sight, bool | None]:
        """`command`: it was treated as one, so it may be typed into a terminal."""
        return await self._do(partial(self._write, sight, text, control, command=command, picture=picture))

    def _check_cursor(self, now: Open, *, command: bool) -> None:
        focus = _focused(self._controls(now.window)[0])
        if focus is not None and focus.role in ("password field", *(() if command else ("terminal",))):
            raise AppError(
                403,
                ErrorCode.PROTECTED,
                f"The cursor is in a {focus.role}. "
                + (
                    "Look at the window again: what is typed there is a command."
                    if now.care != "look" and focus.role == "terminal"
                    else "Nothing may be typed there but by the user themselves."
                ),
            )

    def _press(
        self, sight: Sight, held: Sequence[str], key: str, times: int, *, command: bool, picture: bool
    ) -> Sight:
        now = self._ready(sight)
        self._check_cursor(now, command=command)
        self.hand.used()
        pressed = time.monotonic()
        try:
            self._display().shortcut(held, key, times)
        except KeyError:
            raise AppError(422, ErrorCode.BAD_ARGUMENTS, "This keyboard has no such key.") from None
        self.hand.used()
        return self._afterwards(
            now,
            pressed,
            full=sight.full,
            picture=picture,
            calm=_SILENT if command and key == "Return" else None,
        )

    async def press(
        self,
        sight: Sight,
        held: Sequence[str],
        key: str,
        times: int,
        *,
        command: bool = False,
        picture: bool = False,
    ) -> Sight:
        return await self._do(partial(self._press, sight, held, key, times, command=command, picture=picture))

    def _afterwards(
        self,
        before: Open,
        since: float,
        *,
        full: bool,
        picture: bool,
        patience: float = _ANSWERS,
        calm: float | None = None,
    ) -> Sight:
        """What there is to see as soon as the program has answered. Other programs' windows are only named."""
        screen, number = self._display(), before.window.id
        stirred = (
            screen.settle(number, since, patience)
            if calm is None
            else screen.settle(number, since, patience, calm=calm)
        )
        now, everything = time.monotonic(), self._windows(full=full)
        seen = tuple(one for one in everything if one.care != "hidden")
        sight = Sight(screen.size, seen, len(everything) - len(seen), full=full, seen=now, stirred=stirred)
        front = next((n for n, one in enumerate(seen, 1) if one.window.active), None)
        if front is None or seen[front - 1].window.app != before.window.app:
            return sight
        window = seen[front - 1].window
        controls, more = self._controls(window)
        return replace(sight, at=front, controls=controls, more=more, shot=self._of(window) if picture else None)

    def _use(self, window: Window, deed: Deed) -> bool:
        """Returns whether the desktop has done it."""
        self._again(window)
        self.hand.used()
        self._display().do(window.id, deed)
        until = time.monotonic() + 3
        while time.monotonic() < until:
            time.sleep(0.1)
            there = next((one.window for one in self._windows() if one.window.id == window.id), None)
            match deed:
                case "close" if there is None:
                    return True
                case "show" if there is not None and there.active:
                    return True
                case "minimize" if there is not None and there.hidden:
                    return True
                case "maximize" if there is not None and there.large:
                    return True
        return False

    async def use(self, window: Window, deed: Deed) -> bool:
        return await self._do(partial(self._use, window, deed))

    def _start(self, program: Program | None, argument: str | None) -> Open | None:
        """Returns the window that has come up. None if there is none after a while."""
        former = self._windows()
        before = {one.window.id: one.window.title for one in former}
        names = program.windows if program else frozenset[str]()
        self.hand.used()
        try:
            self.programs.start(program, argument)
        except OSError:
            raise AppError(503, ErrorCode.NO_DESKTOP, "Programs cannot be started: “gio” is missing.") from None
        until, seen = time.monotonic() + _OPENING, dict[int, float]()
        while time.monotonic() < until and not self._stopped.is_set():
            time.sleep(0.15)
            windows = self._windows()
            for one in windows:
                seen.setdefault(one.window.id, time.monotonic())
            # Some programs first show a picture of themselves, which goes again.
            new = [
                one
                for one in windows
                if one.window.id not in before and one.window.app and time.monotonic() - seen[one.window.id] >= _STAYS
            ]
            # Some programs open another tab in the window that they have, and bring it to the front.
            again = [
                one
                for one in windows
                if one.window.active
                and (one.window.app in names if names else before.get(one.window.id) != one.window.title)
            ]
            if found := [one for one in new if one.window.app in names] or new or again:
                self.hand.used()
                return found[0]
        return None

    async def start(self, program: Program | None, argument: str | None = None) -> Open | None:
        """Without a program it is the usual one for the file or the address."""
        return await self._do(partial(self._start, program, argument))

    async def find_program(self, name: str) -> tuple[Program | None, list[Program]]:
        return await asyncio.to_thread(self.programs.find, name)

    async def all_programs(self) -> list[Program]:
        return await asyncio.to_thread(self.programs.all)

    async def show_own_page(self) -> None:
        """Brings the page of the assistant to the front, because it has a question. Its page may not be open."""

        def show() -> None:
            own = next((one.window for one in self._windows() if guard.is_own_page(one.window.title)), None)
            if own is not None:
                # Whoever was about to click on something else must not agree by accident.
                self.hand.used()
                self._display().do(own.id, "show")

        if self.works:
            await self._do(show)


def _looked_at(sight: Sight) -> Open:
    if sight.open is None:
        raise AppError(409, ErrorCode.NOT_THERE, "First look at the window that you want to use.")
    return sight.open


def _focused(controls: Sequence[Control]) -> Control | None:
    return next((control for control in controls if "focus" in control.marks), None)
