"""An invented desktop: windows, buttons and what happens when they are used. Nothing here touches a real one."""

from dataclasses import dataclass, field, replace
from types import SimpleNamespace
from typing import Any

from PIL import Image

from argus.desktop.bridge import Desktop
from argus.desktop.programs import Program, Programs
from argus.desktop.session import Session
from argus.desktop.x11 import Deed, Window

EDITOR = Window(11, "eslatma.txt - Mousepad", "org.xfce.mousepad", 100, 80, 600, 400, True, False, "normal", 501)
CALCULATOR = Window(12, "KCalc", "kcalc", 720, 80, 300, 400, False, False, "normal", 502)
TERMINAL = Window(13, "sardor: ~", "konsole", 0, 500, 700, 300, False, False, "normal", 503)
BROWSER = Window(14, "Yangiliklar — Mozilla Firefox", "firefox", 0, 0, 1280, 800, False, False, "normal", 504)
KEYS = Window(15, "Parollar - KeePassXC", "org.keepassxc.keepassxc", 200, 200, 500, 300, False, False, "normal", 505)

type Part = list[Any]


def part(role: str, name: str, x: int, y: int, value: str = "", *marks: str) -> Part:
    return [role, name, value, list(marks), x, y, 80, 24]


@dataclass
class FakeScreen:
    """Keeps windows and what they have, and notes what is done to them."""

    windows_now: list[Window]
    parts: dict[int, list[Part]] = field(default_factory=dict)
    done: list[tuple[Any, ...]] = field(default_factory=list)
    #: How long the pointer was on its way each time.
    glided: list[float] = field(default_factory=list)
    menu_open: bool = False
    place: tuple[int, int] = (5, 5)
    seconds_idle: float = 60.0
    is_held: bool = False
    size: tuple[int, int] = (1280, 800)
    #: Colours of windows, for pictures.
    colours: dict[int, str] = field(default_factory=dict)
    #: What happens after a click on a button of this name.
    after: dict[str, Any] = field(default_factory=dict)
    #: How many characters are typed before the user takes the mouse.
    until_taken: int | None = None
    #: When something was drawn last, and when the user has pressed something. None: this display does not tell.
    drawn: float | None = None
    pressed: float | None = None

    def close(self) -> None:
        self.done.append(("closed",))

    def watch(self) -> Any:
        """It only tells what changes if the test says so."""
        if self.drawn is None and self.pressed is None:
            return None
        return SimpleNamespace(
            last_change=lambda window, since: self.drawn or since, pressed=self.pressed or float("-inf"), pause=0.0
        )

    def frame_of(self, window: int) -> int:
        return window

    def settle(self, window: int, since: float, patience: float, **_: float) -> bool:
        return True

    def windows(self) -> list[Window]:
        return list(self.windows_now)

    def in_front(self) -> Window | None:
        return next((window for window in self.windows_now if window.active), None)

    def under(self, x: int, y: int) -> Window | None:
        return next((w for w in reversed(self.windows_now) if w.holds(x, y) and not w.hidden), None)

    def do(self, number: int, deed: Deed) -> None:
        self.done.append((deed, number))
        chosen = next(window for window in self.windows_now if window.id == number)
        others = [replace(window, active=False) for window in self.windows_now if window.id != number]
        match deed:
            case "show":
                self.windows_now = [*others, replace(chosen, active=True, hidden=False)]
            case "close":
                self.windows_now = others
            case "minimize":
                self.windows_now = [replace(chosen, active=False, hidden=True), *others]
            case "maximize":
                large = replace(chosen, x=0, y=0, width=1280, height=800, active=True, large=True)
                self.windows_now = [*others, large]

    def pointer(self) -> tuple[int, int]:
        return self.place

    def held(self) -> bool:
        return self.is_held

    def idle(self) -> float:
        return self.seconds_idle

    def glide(self, x: int, y: int, seconds: float) -> bool:
        self.move(x, y)
        self.glided.append(seconds)
        return True

    def has_menu_open(self) -> bool:
        return self.menu_open

    def move(self, x: int, y: int) -> None:
        self.place = (x, y)

    def _hit(self) -> Part | None:
        window = self.in_front()
        found = self.parts.get(window.id, []) if window else []
        x, y = self.place
        return next((p for p in found if p[4] <= x < p[4] + p[6] and p[5] <= y < p[5] + p[7]), None)

    def press(self, button: str, times: int = 1) -> None:
        hit = self._hit()
        self.done.append((button, times, hit[1] if hit else self.place))
        if hit is None:
            return
        window = self.in_front()
        assert window is not None
        if hit[0] in ("field", "password field"):
            for one in self.parts[window.id]:
                one[3] = [mark for mark in one[3] if mark != "focus"]
            hit[3].append("focus")
        if (change := self.after.get(hit[1])) is not None:
            change(self)

    def drag(self, start: tuple[int, int], end: tuple[int, int], may_go_on: Any) -> bool:
        self.place = start
        taken = self._hit()
        if self.until_taken is not None or not may_go_on():
            return False
        self.place = end
        onto = self._hit()
        self.done.append(("dragged", taken[1] if taken else start, onto[1] if onto else end))
        if onto is not None and (change := self.after.get(onto[1])) is not None:
            change(self)
        return True

    def shortcut(self, held: list[str], key: str, times: int = 1) -> None:
        self.done.append(("keys", "+".join([*held, key]), times))

    def write(self, text: str, may_go_on: Any) -> None:
        from argus.desktop.x11 import Interrupted

        window = self.in_front()
        assert window is not None
        for typed, character in enumerate(text):
            if self.until_taken is not None and typed >= self.until_taken:
                self.place = (self.place[0] + 200, self.place[1])
            if not may_go_on():
                raise Interrupted(typed)
            focus = next((p for p in self.parts.get(window.id, []) if "focus" in p[3]), None)
            if focus is not None:
                focus[2] += character
        self.done.append(("typed", text))

    def picture(self) -> Image.Image:
        image = Image.new("RGB", self.size, "#202020")
        for window in self.windows_now:
            if not window.hidden:
                image.paste(
                    self.colours.get(window.id, "#808080"),
                    (window.x, window.y, window.x + window.width, window.y + window.height),
                )
        return image

    def picture_of(self, window: Window) -> Image.Image:
        return Image.new("RGB", (window.width, window.height), self.colours.get(window.id, "#808080"))


def program(name: str, *kinds: str, window: str = "", words: str = "") -> Program:
    from pathlib import Path

    identity = name.casefold()
    return Program(
        id=f"{identity}.desktop",
        name=name,
        words=(identity, *words.split()),
        about="",
        kinds=frozenset(kinds),
        path=Path(f"/usr/share/applications/{identity}.desktop"),
        windows=frozenset({window or identity}),
    )


class FakePrograms(Programs):
    """Some programs. Starting one brings its window up."""

    def __init__(self, screen: FakeScreen) -> None:
        super().__init__({})
        self.screen = screen
        self.started: list[tuple[str | None, str | None]] = []
        self.known = [
            program("Mousepad", "TextEditor", window="org.xfce.mousepad", words="text editor muharrir"),
            program("KCalc", "Calculator", words="calculator kalkulyator"),
            program("Konsole", "TerminalEmulator", words="terminal"),
            program("Firefox", "WebBrowser", words="browser brauzer"),
            program("Thunar", "FileManager"),
            program("KeePassXC", window="org.keepassxc.keepassxc", words="password"),
        ]

    def all(self) -> list[Program]:
        return self.known

    def start(self, program: Program | None, argument: str | None) -> None:
        self.started.append((program.name if program else None, argument))
        former = [replace(window, active=False) for window in self.screen.windows_now]
        app = next(iter(program.windows)) if program else "org.xfce.mousepad"
        self.screen.windows_now = [
            *former,
            Window(90 + len(self.started), "New", app, 50, 50, 400, 300, True, False, "normal"),
        ]


def desktop_with(*windows: Window, parts: dict[int, list[Part]] | None = None) -> tuple[Desktop, FakeScreen]:
    """A desktop with these windows, the last one on top."""
    screen = FakeScreen(list(windows), parts or {})

    def read(window: Window) -> dict[str, Any] | None:
        found = screen.parts.get(window.id)
        return None if found is None else {"controls": found, "more": False, "frame": [0, 0, 0, 0]}

    desktop = Desktop(
        Session("x11", "TEST", ":99", {}, names=True),
        open_screen=lambda _: screen,  # type: ignore[arg-type, return-value]
        read_tree=read,
        programs=FakePrograms(screen),
        signs=False,
    )
    return desktop, screen
