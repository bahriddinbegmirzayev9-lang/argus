"""Says which buttons, fields and other parts a window has. Runs as a program of its own.

Programs tell this to screen readers, with AT-SPI. The library for it belongs to the Python of the system, not to
Zehn's, so this file uses nothing of Zehn. Each line that it gets is a question, {"pid": …, "title": …, "area": […]},
and is answered with one line of JSON as well. It ends when nobody has asked for a while.

It stays connected in between, and not only to be quick: programs with GTK can fall over if a key is pressed at the
moment when somebody who has asked them leaves again.
"""

import json
import sys
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib  # noqa: E402

#: How long it waits for the next question, in seconds.
REST = 120
MOST = 160
MOST_VISITED = 4000
SECONDS = 2.5
#: How far a window may lie from where the display has it, all four numbers together: frames and shadows differ.
NEAR = 260
#: How much of the text in a field is read, and of the one that has the cursor.
LONG, LONGEST = 400, 6000

ROLES = {
    Atspi.Role.PUSH_BUTTON: "button",
    Atspi.Role.TOGGLE_BUTTON: "button",
    Atspi.Role.CHECK_BOX: "check box",
    Atspi.Role.CHECK_MENU_ITEM: "check box",
    Atspi.Role.RADIO_BUTTON: "choice",
    Atspi.Role.RADIO_MENU_ITEM: "choice",
    Atspi.Role.MENU: "menu",
    Atspi.Role.MENU_ITEM: "menu item",
    Atspi.Role.COMBO_BOX: "list to choose from",
    Atspi.Role.LIST_ITEM: "item",
    Atspi.Role.TREE_ITEM: "item",
    Atspi.Role.TABLE_CELL: "cell",
    Atspi.Role.PAGE_TAB: "tab",
    Atspi.Role.LINK: "link",
    Atspi.Role.SLIDER: "slider",
    Atspi.Role.SPIN_BUTTON: "number field",
    Atspi.Role.ENTRY: "field",
    Atspi.Role.TEXT: "field",
    Atspi.Role.DOCUMENT_TEXT: "field",
    Atspi.Role.PASSWORD_TEXT: "password field",
    Atspi.Role.TERMINAL: "terminal",
    Atspi.Role.HEADING: "heading",
    Atspi.Role.LABEL: "text",
    Atspi.Role.PARAGRAPH: "text",
    Atspi.Role.STATIC: "text",
    Atspi.Role.STATUS_BAR: "text",
}
#: These say something even without a name.
FIELDS = {"field", "password field", "terminal", "number field", "list to choose from"}


def content(item, role, states):
    if role == "slider" and item.is_value():
        now, low, high = (
            one(item)
            for one in (Atspi.Value.get_current_value, Atspi.Value.get_minimum_value, Atspi.Value.get_maximum_value)
        )
        return f"{now:g} ({low:g} to {high:g})"
    if role not in ("field", "number field", "text") or not item.is_text():
        return ""
    most = LONGEST if states.contains(Atspi.StateType.FOCUSED) else LONG
    return Atspi.Text.get_text(item, 0, min(most, Atspi.Text.get_character_count(item)))


def describe(item, role, states):
    area = Atspi.Component.get_extents(item, Atspi.CoordType.SCREEN)
    if area.width <= 0 or area.height <= 0:
        return None
    name = (item.get_name() or item.get_description() or "").strip()
    value = content(item, role, states)
    if not name and not value.strip() and role not in FIELDS:
        return None
    marks = [
        word
        for state, word in (
            (Atspi.StateType.FOCUSED, "focus"),
            (Atspi.StateType.CHECKED, "on"),
            (Atspi.StateType.SELECTED, "selected"),
        )
        if states.contains(state)
    ]
    if role not in ("text", "heading") and not states.contains(Atspi.StateType.ENABLED):
        marks.append("off")
    if value.strip() == name:
        value = ""
    return [role, name[:200], value, marks, area.x, area.y, area.width, area.height]


def windows(pid):
    desktop = Atspi.get_desktop(0)
    # What was said earlier is remembered, but much of it is no longer so.
    desktop.clear_cache()
    found = []
    for number in range(desktop.get_child_count()):
        try:
            app = desktop.get_child_at_index(number)
            if app is None or (pid and app.get_process_id() != pid):
                continue
            found += [app.get_child_at_index(n) for n in range(app.get_child_count())]
        except Exception:  # noqa: S112
            continue  # A program that is ending.
    return [one for one in found if one is not None]


def distance(one, area):
    there = Atspi.Component.get_extents(one, Atspi.CoordType.SCREEN)
    return sum(abs(a - b) for a, b in zip((there.x, there.y, there.width, there.height), area, strict=True))


def window_of(pid, title, area):
    # Of a program in a container, both sides know different numbers.
    own = windows(pid) if pid else []
    named, others = [], []
    for one in own or windows(0):
        try:
            (named if one.get_name() == title else others).append((distance(one, area), len(others), one))
        except Exception:  # noqa: S112
            continue
    if named:
        return min(named)[2]
    # Questions of a program are called something else here than in their title bar, but they lie in the same place.
    if own and others and min(others)[0] < NEAR:
        return min(others)[2]
    return None


def read(pid, title, area):
    until = time.monotonic() + SECONDS
    window = window_of(pid, title, area)
    if window is None:
        return None
    found, waiting, visited = [], [window], 0
    while waiting and len(found) < MOST and visited < MOST_VISITED and time.monotonic() < until:
        item = waiting.pop()
        visited += 1
        try:
            states = item.get_state_set()
            if item is not window and not states.contains(Atspi.StateType.SHOWING):
                continue
            role = ROLES.get(item.get_role())
            if role is not None and (one := describe(item, role, states)) is not None:
                found.append(one)
            children = [item.get_child_at_index(n) for n in range(min(item.get_child_count(), 400))]
            waiting += [child for child in reversed(children) if child is not None]
        except Exception:  # noqa: S112
            continue
    frame = Atspi.Component.get_extents(window, Atspi.CoordType.SCREEN)
    return {"controls": found, "more": bool(waiting), "frame": [frame.x, frame.y, frame.width, frame.height]}


def answer(question):
    try:
        wanted = json.loads(question)
        return read(wanted["pid"], wanted["title"], wanted["area"])
    except Exception:
        return None


def main():
    Atspi.init()
    Atspi.set_timeout(400, 800)
    loop = GLib.MainLoop()
    last = time.monotonic()

    def hear(*_):
        nonlocal last
        question = sys.stdin.readline()
        if not question:
            loop.quit()
            return False
        print(json.dumps(answer(question)), flush=True)
        last = time.monotonic()
        return True

    def rest():
        if time.monotonic() - last > REST:
            loop.quit()
        return True

    GLib.io_add_watch(sys.stdin.fileno(), GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, hear)
    GLib.timeout_add_seconds(10, rest)
    loop.run()


main()
