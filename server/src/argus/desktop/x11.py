"""Windows, the mouse, the keyboard and pictures on a desktop that runs with X11.

Everything here blocks, and nothing here asks whether something may be done. `bridge` does.
"""

import time
from collections.abc import Callable, Iterable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, Literal

from PIL import Image, ImageGrab
from Xlib import XK, X, error
from Xlib.display import Display
from Xlib.ext import xtest
from Xlib.protocol import event

from .eye import Eye, eye_for

type WindowKind = Literal["normal", "dialog", "desktop", "panel", "notice"]
type Deed = Literal["show", "close", "minimize", "maximize"]
type Button = Literal["left", "middle", "right", "up", "down", "left_wheel", "right_wheel"]

#: X11 counts the wheel among the buttons.
BUTTONS: dict[Button, int] = {
    "left": 1,
    "middle": 2,
    "right": 3,
    "up": 4,
    "down": 5,
    "left_wheel": 6,
    "right_wheel": 7,
}
_KINDS: dict[str, WindowKind] = {
    "_NET_WM_WINDOW_TYPE_DESKTOP": "desktop",
    "_NET_WM_WINDOW_TYPE_DOCK": "panel",
    "_NET_WM_WINDOW_TYPE_NOTIFICATION": "notice",
    "_KDE_NET_WM_WINDOW_TYPE_ON_SCREEN_DISPLAY": "notice",
    "_NET_WM_WINDOW_TYPE_DIALOG": "dialog",
}
#: Bits in the state of the keyboard: shift, ctrl, alt, and the key with the picture on it.
_HELD = X.ShiftMask | X.ControlMask | X.Mod1Mask | X.Mod4Mask
_PAUSE = 0.012
#: How long the button is down before something is moved, how quickly it is moved, and how long it rests at its goal.
_HOLD, _PACE, _DROP = 0.12, 0.012, 0.25
#: How far the mouse may be from where it was put, all steps together, before that means that the user moves it.
_STRAY = 25
#: What is smaller than this is no menu. Desktops keep small windows of their own.
_MENU = 60, 24
_MOST_PLACES = 12
#: For how long nothing has to be drawn before a program counts as finished, and how long is waited for that at most.
_CALM, _LONGEST = 0.13, 1.8
#: What a program needs where the display does not tell what is drawn.
_PAUSE_FOR_ALL = 0.45


class Interrupted(Exception):
    """The rest was not typed."""

    def __init__(self, typed: int) -> None:
        super().__init__(f"after {typed} characters")
        self.typed = typed


@dataclass(frozen=True, slots=True)
class Window:
    id: int
    title: str
    #: What its program calls itself, in small letters, such as "org.kde.kate".
    app: str
    x: int
    y: int
    width: int
    height: int
    active: bool
    #: Minimised, or on another desktop.
    hidden: bool
    kind: WindowKind
    #: The number of its process, if it says so.
    pid: int = 0
    #: As large as possible.
    large: bool = False

    def holds(self, x: int, y: int) -> bool:
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height


class Screen:
    """A connection to the display. Not for two threads at the same time."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._display = Display(name)
        # A window may be gone before it is asked about.
        self._display.set_error_handler(lambda *_: None)
        self._root = self._display.screen().root
        self._helpers: frozenset[int] | None = None
        self._eye: Eye | None = None

    def close(self) -> None:
        self.rest()
        with suppress(Exception):
            self._display.close()

    # What changes

    def rest(self) -> None:
        """Nobody needs to know at the moment what changes."""
        eye, self._eye = self._eye, None
        if eye is not None:
            eye.close()

    def watch(self) -> Eye | None:
        """From now on it is known what changes. None if this display does not tell."""
        if self._eye is None or not self._eye.is_open:
            self._eye = eye_for(self.name)
        return self._eye

    def settle(
        self, window: int, since: float, patience: float, *, calm: float = _CALM, most: float = _LONGEST
    ) -> bool:
        """Waits until a window has answered what was done at `since`. False if nothing has changed there."""
        if self._eye is None or not self._eye.is_open:
            time.sleep(min(_PAUSE_FOR_ALL, patience))
            return True
        return self._eye.settle(self.frame_of(window), since, patience=patience, calm=calm, most=max(most, patience))

    def frame_of(self, window: int) -> int:
        """What lies directly on the desktop, and tells what is drawn in the window inside of it."""
        frame = self._frame(window)
        return window if frame is None else int(frame.id)

    @property
    def size(self) -> tuple[int, int]:
        about = self._root.get_geometry()
        return about.width, about.height

    # Windows

    def _atom(self, name: str) -> int:
        return self._display.intern_atom(name)

    def _property(self, window: Any, name: str) -> Any:
        try:
            found = window.get_full_property(self._atom(name), X.AnyPropertyType)
        except (error.XError, AttributeError):
            return None
        return None if found is None else found.value

    def _text(self, window: Any, name: str) -> str:
        value = self._property(window, name)
        if isinstance(value, bytes):
            return value.decode("utf-8", "replace").rstrip("\x00")
        return value or ""

    def _about(self, number: int, active: int, desktop: int | None) -> Window | None:
        window = self._display.create_resource_object("window", number)
        try:
            shape = window.get_geometry()
            corner = self._root.translate_coords(window, 0, 0)
        except error.XError:
            return None
        kinds = [self._display.get_atom_name(one) for one in self._property(window, "_NET_WM_WINDOW_TYPE") or ()]
        states = {self._display.get_atom_name(one) for one in self._property(window, "_NET_WM_STATE") or ()}
        where = self._property(window, "_NET_WM_DESKTOP")
        elsewhere = bool(where) and desktop is not None and where[0] not in (desktop, 0xFFFFFFFF)
        names = self._text(window, "WM_CLASS").split("\x00")
        return Window(
            id=number,
            title=self._text(window, "_NET_WM_NAME") or self._text(window, "WM_NAME"),
            app=(names[1] if len(names) > 1 and names[1] else names[0]).casefold(),
            x=corner.x,
            y=corner.y,
            width=shape.width,
            height=shape.height,
            active=number == active,
            hidden=elsewhere or "_NET_WM_STATE_HIDDEN" in states,
            large={"_NET_WM_STATE_MAXIMIZED_VERT", "_NET_WM_STATE_MAXIMIZED_HORZ"} <= states,
            kind=next((_KINDS[one] for one in kinds if one in _KINDS), "normal"),
            pid=int((self._property(window, "_NET_WM_PID") or [0])[0]),
        )

    def windows(self) -> list[Window]:
        """Those that the window manager knows, from the lowest to the one on top."""
        listed = self._property(self._root, "_NET_CLIENT_LIST_STACKING") or ()
        active = (self._property(self._root, "_NET_ACTIVE_WINDOW") or [0])[0]
        desktop = self._property(self._root, "_NET_CURRENT_DESKTOP")
        found = (self._about(number, active, desktop[0] if desktop else None) for number in listed)
        return [window for window in found if window is not None]

    def in_front(self) -> Window | None:
        """The one that gets what is typed."""
        return next((window for window in self.windows() if window.active), None)

    def under(self, x: int, y: int) -> Window | None:
        """The one that would get a click there. Open menus count too, which no window manager knows."""
        known = {window.id: window for window in self.windows()}
        place = self._root
        with suppress(error.XError):
            for _ in range(_MOST_PLACES):
                child = place.translate_coords(self._root, x, y).child
                if not child:
                    break
                if child.id in known:
                    return known[child.id]
                if self._property(child, "WM_CLASS"):
                    return self._about(child.id, 0, None)
                place = child
        return None

    def has_menu_open(self) -> bool:
        """Whether something has come up that no window manager knows, like a menu. Whoever moves across it, or across
        the names of the other menus, would open something else instead."""
        width, height = self.size
        for window in self._root.query_tree().children:
            with suppress(error.XError):
                about = window.get_attributes()
                if not about.override_redirect or about.map_state != X.IsViewable or about.win_class != X.InputOutput:
                    continue
                area = window.get_geometry()
                is_small = area.width < _MENU[0] or area.height < _MENU[1]
                covers_all = area.width >= width and area.height >= height
                if not is_small and not covers_all and "argus-" not in self._text(window, "WM_CLASS"):
                    return True
        return False

    def _ask_manager(self, window: Any, name: str, data: Sequence[int]) -> None:
        """Window managers do these things. Other programs can only ask for them."""
        message = event.ClientMessage(
            window=window, client_type=self._atom(name), data=(32, [*data, 0, 0, 0, 0, 0][:5])
        )
        mask = X.SubstructureRedirectMask | X.SubstructureNotifyMask
        self._root.send_event(message, event_mask=mask)
        self._display.sync()

    def do(self, number: int, deed: Deed) -> None:
        window = self._display.create_resource_object("window", number)
        asked_by_user = 2
        match deed:
            case "show":
                self._ask_manager(window, "_NET_ACTIVE_WINDOW", [asked_by_user, X.CurrentTime, 0])
            case "close":
                self._ask_manager(window, "_NET_CLOSE_WINDOW", [X.CurrentTime, asked_by_user])
            case "minimize":
                self._ask_manager(window, "WM_CHANGE_STATE", [3])
            case "maximize":
                both = [self._atom(f"_NET_WM_STATE_MAXIMIZED_{way}") for way in ("VERT", "HORZ")]
                self._ask_manager(window, "_NET_WM_STATE", [1, *both, asked_by_user])

    # The mouse

    def pointer(self) -> tuple[int, int]:
        found = self._root.query_pointer()
        return found.root_x, found.root_y

    def held(self) -> bool:
        """Whether somebody holds a mouse button or a key such as ctrl."""
        buttons = X.Button1Mask | X.Button2Mask | X.Button3Mask
        return bool(self._root.query_pointer().mask & (buttons | _HELD))

    def types(self) -> bool:
        """Whether somebody holds a key with which one types. Shift, ctrl and the like are none."""
        if self._helpers is None:
            self._helpers = frozenset(code for codes in self._display.get_modifier_mapping() for code in codes)
        down = self._display.query_keymap()
        return any(
            byte >> bit & 1 and 8 * i + bit not in self._helpers
            for i, byte in enumerate(down)
            if byte
            for bit in range(8)
        )

    def idle(self) -> float:
        """How many seconds ago the mouse or the keyboard was used last, by whomever."""
        try:
            return float(self._root.screensaver_query_info().idle) / 1000
        except (AttributeError, error.XError):
            return float("inf")

    def move(self, x: int, y: int) -> None:
        xtest.fake_input(self._display, X.MotionNotify, x=x, y=y)
        self._display.sync()

    def glide(self, x: int, y: int, seconds: float) -> bool:
        """Moves there so that the user can follow it. Returns whether nobody else has moved the mouse meanwhile."""
        if not seconds:
            self.move(x, y)
            return True
        way = _way(self.pointer(), (x, y))
        for place in way:
            self.move(*place)
            time.sleep(seconds / len(way))
            now = self.pointer()
            if abs(now[0] - place[0]) + abs(now[1] - place[1]) > _STRAY:
                return False
        return True

    def hold(self, button: Button) -> None:
        xtest.fake_input(self._display, X.ButtonPress, BUTTONS[button])
        self._display.sync()

    def let_go(self, button: Button) -> None:
        xtest.fake_input(self._display, X.ButtonRelease, BUTTONS[button])
        self._display.sync()

    def press(self, button: Button, times: int = 1) -> None:
        for _ in range(times):
            self.hold(button)
            self.let_go(button)
            time.sleep(_PAUSE * 4)

    def drag(self, start: tuple[int, int], end: tuple[int, int], may_go_on: Callable[[], bool]) -> bool:
        """Takes hold of something, carries it along and lets go. If it may not go on, or if somebody else moves the
        mouse, it is brought back, and the answer is False."""
        self.move(*start)
        time.sleep(_HOLD / 2)
        self.hold("left")
        try:
            time.sleep(_HOLD)
            strayed = 0
            for x, y in _way(start, end):
                self.move(x, y)
                time.sleep(_PACE)
                now = self.pointer()
                strayed += abs(now[0] - x) + abs(now[1] - y)
                if strayed > _STRAY or not may_go_on():
                    self._carry_back(start)
                    return False
            # What lies there has to notice what is held above it.
            time.sleep(_DROP)
            if may_go_on():
                return True
            self._carry_back(start)
            return False
        finally:
            self.let_go("left")

    def _carry_back(self, start: tuple[int, int]) -> None:
        for place in _way(self.pointer(), start):
            self.move(*place)
            time.sleep(_PAUSE)
        time.sleep(_HOLD)

    # The keyboard

    def _tap(self, keycode: int, held: Iterable[int] = ()) -> None:
        held = list(held)
        for code in held:
            xtest.fake_input(self._display, X.KeyPress, code)
        xtest.fake_input(self._display, X.KeyPress, keycode)
        xtest.fake_input(self._display, X.KeyRelease, keycode)
        for code in reversed(held):
            xtest.fake_input(self._display, X.KeyRelease, code)
        self._display.sync()
        time.sleep(_PAUSE)

    def shortcut(self, held: Sequence[str], key: str, times: int = 1) -> None:
        """Presses a key, as X11 names it, while others are held."""
        sign = XK.string_to_keysym(key)
        if not held and 0x20 < sign < 0x7F:
            self.write(chr(sign) * times)  # As text, because in another layout this key may stand for something else.
            return
        code, level = next((spot for spot in self._display.keysym_to_keycodes(sign) if spot[1] < 2), (0, 0))
        if level == 1 and "Shift_L" not in held:
            held = [*held, "Shift_L"]  # Where a plus is above another sign, for example.
        others = [self._display.keysym_to_keycode(XK.string_to_keysym(name)) for name in held]
        if not all((code, *others)):
            raise KeyError(key)
        for _ in range(times):
            self._tap(code, others)

    def write(self, text: str, may_go_on: Callable[[], bool] = lambda: True) -> None:
        """Types a text, whatever the layout of the keyboard is at the moment.

        `may_go_on` is asked before each character. Those that the first layout does not have are put on keys that
        no keyboard has, all of them at once: programs need a moment to learn of it.
        """
        about = self._display.display.info
        first, count = about.min_keycode, about.max_keycode - about.min_keycode + 1
        layout = self._display.get_keyboard_mapping(first, count)
        free = [first + i for i, row in enumerate(layout) if not any(row)]
        state = self._root.query_pointer().mask
        plain = not (state >> 13) & 3 and not state & X.LockMask
        known: dict[int, tuple[int, bool]] = {}
        if plain:
            for i, row in enumerate(layout):
                for level in (1, 0):
                    if len(row) > level and row[level]:
                        known[row[level]] = (first + i, level == 1)
        shift = self._display.keysym_to_keycode(XK.XK_Shift_L)
        rest, typed = list(text), 0
        while rest:
            borrowed: dict[int, int] = {}
            part = []
            while rest:
                sign = _keysym(rest[0])
                if sign not in known and sign not in borrowed:
                    if len(borrowed) == len(free):
                        break
                    borrowed[sign] = free[len(borrowed)]
                part.append(sign)
                rest.pop(0)
            if not part:
                raise KeyError(rest[0])  # There is no key to borrow.
            self._lend(borrowed)
            try:
                for sign in part:
                    if not may_go_on():
                        raise Interrupted(typed)
                    code, high = (borrowed[sign], False) if sign in borrowed else known[sign]
                    self._tap(code, [shift] if high else [])
                    typed += 1
            finally:
                if borrowed:
                    time.sleep(0.15)
                    self._lend({}, back=borrowed.values())

    def _lend(self, signs: dict[int, int], back: Iterable[int] = ()) -> None:
        """Gives characters to keys, or takes them away again."""
        width = len(self._display.get_keyboard_mapping(self._display.display.info.min_keycode, 1)[0])
        for code in back:
            self._display.change_keyboard_mapping(code, [[0] * width])
        for sign, code in signs.items():
            self._display.change_keyboard_mapping(code, [[sign] * width])
        self._display.sync()
        if signs:
            time.sleep(0.12)

    # Pictures

    def picture(self) -> Image.Image:
        """All that is on the screen now."""
        return ImageGrab.grab(xdisplay=self.name).convert("RGB")

    def picture_of(self, window: Window) -> Image.Image | None:
        """One window, also if others lie on top of it. None if this desktop does not keep such pictures."""
        frame = self._frame(window.id)
        if frame is None or not self._display.has_extension("Composite"):
            return None
        kept = None
        try:
            kept = frame.composite_name_window_pixmap()
            whole = kept.get_geometry()
            corner = frame.translate_coords(self._display.create_resource_object("window", window.id), 0, 0)
            left, top = max(0, corner.x), max(0, corner.y)
            width, height = min(window.width, whole.width - left), min(window.height, whole.height - top)
            if width < 1 or height < 1:
                return None
            image = kept.get_image(left, top, width, height, X.ZPixmap, 0xFFFFFFFF)
            return Image.frombytes("RGB", (width, height), image.data, "raw", "BGRX")
        except (error.XError, ValueError):
            return None
        finally:
            if kept is not None:
                kept.free()

    def _frame(self, number: int) -> Any | None:
        """What the window manager has put around a window: the one that lies directly on the desktop."""
        window = self._display.create_resource_object("window", number)
        with suppress(error.XError):
            for _ in range(_MOST_PLACES):
                parent = window.query_tree().parent
                if not parent or parent.id == self._root.id:
                    return window
                window = parent
        return None


def _way(start: tuple[int, int], end: tuple[int, int]) -> list[tuple[int, int]]:
    """Slow at both ends: a program has to notice what is taken, and above what it is held in the end."""
    far = abs(end[0] - start[0]) + abs(end[1] - start[1])
    steps = min(60, max(12, far // 12))
    parts = [(n / steps) ** 2 * (3 - 2 * n / steps) for n in range(1, steps + 1)]
    return [(round(start[0] + (end[0] - start[0]) * p), round(start[1] + (end[1] - start[1]) * p)) for p in parts]


def _keysym(character: str) -> int:
    if character == "\n":
        return XK.XK_Return
    code = ord(character)
    return code if 0x20 <= code < 0x7F or 0xA0 <= code <= 0xFF else 0x01000000 + code
