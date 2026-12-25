"""Notices what changes on the screen, at the moment when it does.

The display tells which windows have been drawn anew. So nobody has to guess how long a program needs to answer a
click, and nobody has to take one picture after the other only to find that nothing is different.
"""

import logging
import select
import struct
import threading
import time
from contextlib import suppress
from typing import Any

from Xlib import X, error
from Xlib.display import Display
from Xlib.ext import damage, ge, xinput

log = logging.getLogger(__name__)

#: A cursor that blinks draws something all the time. What is smaller than this, in points, says nothing.
_SMALL = 500
#: A video is drawn all the time as well. It is not asked about more often than this.
_BREATH = 0.02
#: How often it looks whether it is still needed, and after how long without a question it is not.
_TURN, _REST = 0.25, 60.0
_NEVER = float("-inf")
#: The buttons of a mouse. Those after them are its wheel.
_BUTTONS = 3
#: Whoever has clicked waits for what comes. Whoever types or scrolls mostly goes on.
_AFTER_CLICK, _AFTER_KEY = 0.35, 1.2


class Eye:
    """Has a thread and a connection of its own. It may be asked from any thread, and ends if nobody does."""

    def __init__(self, name: str) -> None:
        self._news = threading.Condition()
        #: The windows that lie directly on the desktop, by the number of what tells about them.
        self._told_by: dict[int, int] = {}
        #: When each of them was drawn last, and when it came.
        self._drawn: dict[int, float] = {}
        self._came: dict[int, float] = {}
        #: Menus and hints: what the window manager does not look after.
        self._loose: set[int] = set()
        #: When a window came, went or changed its place among the others.
        self._arranged = _NEVER
        #: When somebody has clicked, scrolled or typed last, and how long to wait after it to see whether they go on.
        self.pressed, self.pause = _NEVER, 0.0
        self._asked = time.monotonic()
        self._ends = threading.Event()
        self._display = Display(name)
        try:
            self._open()
        except BaseException:
            self._display.close()
            raise
        self._thread = threading.Thread(target=self._live, daemon=True, name="eye")
        self._thread.start()

    def _open(self) -> None:
        display = self._display
        display.set_error_handler(lambda *_: None)
        if not display.has_extension("DAMAGE"):
            raise RuntimeError("this display does not tell what is drawn")
        display.damage_query_version()
        atom = display.intern_atom
        self._order = {atom("_NET_ACTIVE_WINDOW"), atom("_NET_CLIENT_LIST_STACKING"), atom("_NET_CURRENT_DESKTOP")}
        root = display.screen().root
        root.change_attributes(event_mask=X.SubstructureNotifyMask | X.PropertyChangeMask)
        with suppress(Exception):
            # That somebody does something is told, but not to whom, and which key it was is not looked at.
            root.xinput_select_events([(xinput.AllMasterDevices, xinput.RawKeyPressMask | xinput.RawButtonPressMask)])
        for window in root.query_tree().children:
            with suppress(error.XError, AttributeError):
                about = window.get_attributes()
                if about.map_state == X.IsViewable:
                    self._meet(window, bool(about.override_redirect), _NEVER)
        display.sync()
        # Every window is reported once as drawn when one begins to watch it. That is no change.
        while display.pending_events():
            self._note(display.next_event(), _NEVER)
        display.sync()

    def close(self) -> None:
        self._ends.set()
        self._thread.join(2)

    # What it is asked

    def settle(self, window: int, since: float, *, patience: float, calm: float, most: float) -> bool:
        """Waits until a window has answered what was done at `since`, and nothing more is drawn there.

        `patience` is how long it waits for the first sign of an answer, `calm` how long nothing may happen after the
        last one, and `most` how long it takes at most. Returns whether anything has happened.
        """
        began = time.monotonic()
        with self._news:
            while True:
                now, last = time.monotonic(), self._last(window, since)
                until = min(last + calm, began + most) if last > since else began + patience
                if now >= until or self._ends.is_set():
                    return last > since
                self._news.wait(until - now)

    def last_change(self, window: int, since: float) -> float:
        """When something of a window was drawn last, or something came up beside it."""
        with self._news:
            return self._last(window, since)

    def _last(self, window: int, since: float) -> float:
        self._asked = time.monotonic()
        # Menus belong to every window, and so does what has only just come up, like a question of the program.
        near = [window, *self._loose, *(one for one, came in self._came.items() if came > since)]
        return max(self._arranged, *(self._drawn.get(one, _NEVER) for one in near))

    # Its thread

    def _live(self) -> None:
        display = self._display
        try:
            while not self._ends.is_set() and time.monotonic() - self._asked < _REST:
                if not display.pending_events():
                    select.select([display], [], [], _TURN)
                    if not display.pending_events():
                        continue
                now = time.monotonic()
                with self._news:
                    while display.pending_events():
                        self._note(display.next_event(), now)
                    self._news.notify_all()
                display.flush()
                time.sleep(_BREATH)
        except Exception:
            if not self._ends.is_set():
                log.exception("The screen is not watched any more")
        finally:
            self._ends.set()
            with self._news:
                self._news.notify_all()
            with suppress(Exception):
                display.close()

    @property
    def is_open(self) -> bool:
        return not self._ends.is_set()

    def _meet(self, window: Any, is_loose: bool, now: float) -> bool:
        """Returns whether it is a window of others."""
        names = window.get_wm_class() or ("",)
        if names[0].startswith("argus-"):
            return False
        if window.id not in self._told_by.values():
            self._told_by[window.damage_create(damage.DamageReportBoundingBox)] = window.id
        self._came[window.id] = now
        (self._loose.add if is_loose else self._loose.discard)(window.id)
        return True

    def _note(self, event: Any, now: float) -> None:
        if event.type == self._display.extension_event.DamageNotify:
            window = self._told_by.get(event.damage)
            self._display.damage_subtract(event.damage)
            if window is not None and event.area.width * event.area.height >= _SMALL:
                self._drawn[window] = now
        elif event.type == ge.GenericEventCode:
            clicks = event.evtype == xinput.RawButtonPress and _button(event.data) <= _BUTTONS
            self.pressed, self.pause = now, _AFTER_CLICK if clicks else _AFTER_KEY
        elif event.type == X.MapNotify:
            with suppress(error.XError, AttributeError):
                if self._meet(event.window, bool(event.override), now):
                    self._arranged = now
        elif event.type in (X.UnmapNotify, X.DestroyNotify):
            window = event.window.id
            if self._came.pop(window, None) is not None:
                self._arranged = now
            self._loose.discard(window)
            if event.type == X.DestroyNotify:
                self._drawn.pop(window, None)
                self._told_by = {told: one for told, one in self._told_by.items() if one != window}
        elif event.type == X.PropertyNotify and event.atom in self._order:
            self._arranged = now


def _button(data: bytes) -> int:
    return int(struct.unpack_from("=HII", data)[2])


def eye_for(name: str) -> Eye | None:
    """Without it, one waits for a while instead."""
    try:
        return Eye(name)
    except Exception as error_:
        log.info("The screen cannot be watched: %s", error_)
        return None
