"""Watching the screen: what changes there, what the assistant sees while the user lets it, and steps in one go."""

import asyncio
import io
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import aclosing
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from argus.desktop import live as living
from argus.desktop import tree
from argus.desktop.bridge import Desktop
from argus.desktop.live import Live
from argus.desktop.tree import Tree
from argus.providers.base import Request
from argus.schemas import LiveState

from .desktop import BROWSER, CALCULATOR, EDITOR, KEYS, FakeScreen, desktop_with, part
from .support import FakeProvider, answer, wants
from .test_agent import allow, finished, send
from .test_desktop import EYES, Api, Start

PAGE = replace(BROWSER, title="Salom · Argus — Mozilla Firefox")


async def _yes() -> bool:
    return True


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, seconds in (("_EVERY", 0.01), ("_OFTEN", 0.0), ("_SELDOM", 0.0), ("_CALM", 0.0), ("_CHECKED", 0.0)):
        monkeypatch.setattr(living, name, seconds)


async def until(is_so: Callable[[], bool]) -> None:
    async with asyncio.timeout(3):
        while not is_so():  # noqa: ASYNC110
            await asyncio.sleep(0.01)


class Watching:
    """Follows what it sees, as the page does."""

    def __init__(self, live: Live, may_see: Callable[[], Awaitable[bool]] = _yes) -> None:
        self.told: list[LiveState] = []
        self._live, self._may_see = live, may_see
        self.task = asyncio.create_task(self._follow())

    async def _follow(self) -> None:
        async with aclosing(self._live.watch("uz", self._may_see)) as states:
            async for state in states:
                if state is not None:
                    self.told.append(state)

    async def end(self) -> None:
        self.task.cancel()
        await asyncio.wait({self.task})


# What it sees


async def test_it_says_what_lies_in_front_of_the_user() -> None:
    desktop, screen = desktop_with(CALCULATOR, EDITOR)
    watching = Watching(desktop.live)
    await until(lambda: bool(watching.told))
    assert desktop.live.is_on
    first = watching.told[0]
    assert (first.on, first.program, first.title, first.hidden) == (True, "Mousepad", EDITOR.title, False)
    # Its own page is no secret, but nothing to be told about either. The keys are.
    screen.windows_now = [CALCULATOR, EDITOR, replace(PAGE, active=True)]
    await asyncio.sleep(0.05)
    assert len(watching.told) == 1
    screen.windows_now = [CALCULATOR, EDITOR, KEYS]
    await until(lambda: len(watching.told) == 2)
    assert (watching.told[1].program, watching.told[1].hidden) == ("Mousepad", True)
    screen.windows_now = [KEYS]
    await until(lambda: len(watching.told) == 3)
    assert (watching.told[2].on, watching.told[2].program) == (True, None)
    await watching.end()
    assert not desktop.live.is_on and desktop.live.state.on is False


async def test_it_keeps_what_was_there_before() -> None:
    desktop, screen = desktop_with(CALCULATOR, EDITOR)
    live = desktop.live
    watching = Watching(live)
    await until(lambda: len(live._moments) == 1)
    screen.colours[EDITOR.id] = "#c03030"
    await until(lambda: len(live._moments) == 2)
    # The same once more is nothing new.
    await asyncio.sleep(0.05)
    assert len(live._moments) == 2
    screen.windows_now = [EDITOR, replace(CALCULATOR, active=True)]
    await until(lambda: len(live._moments) == 3)
    sight = await desktop.look(picture=True)
    assert sight.open is not None
    earlier = live.earlier(sight.open.window.id, sight.shot)
    # Without the one that the user sees now anyway.
    assert [one.open.program for one in earlier] == ["Mousepad", "Mousepad"]
    assert earlier[0].shot.mark != earlier[1].shot.mark
    # Nothing is told twice.
    assert live.earlier(sight.open.window.id, sight.shot) == []
    await watching.end()
    assert not live._moments


async def test_nothing_of_a_secret_window_is_kept() -> None:
    desktop, _ = desktop_with(KEYS)
    watching = Watching(desktop.live)
    await until(lambda: bool(watching.told))
    await asyncio.sleep(0.05)
    assert not desktop.live._moments
    await watching.end()


async def test_it_knows_where_the_mouse_was() -> None:
    desktop, screen = desktop_with(EDITOR)
    screen.place = (150, 120)
    watching = Watching(desktop.live)
    await until(lambda: desktop.live.pointed(EDITOR.id) == (150, 120))
    # Above its own page, where the user writes the question, the mouse says nothing.
    screen.windows_now, screen.place = [EDITOR, PAGE], (300, 300)
    await asyncio.sleep(0.05)
    assert desktop.live.pointed(EDITOR.id) == (150, 120) and desktop.live.pointed(PAGE.id) is None
    await watching.end()


async def test_it_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    desktop, _ = desktop_with(EDITOR)
    live, allowed = desktop.live, True

    async def may_see() -> bool:
        return allowed

    async def ends_with(watching: Watching, why: str) -> None:
        await asyncio.wait_for(watching.task, 3)
        assert (watching.told[-1].on, watching.told[-1].ended) == (False, why)

    first = Watching(live)
    await until(lambda: bool(first.told))
    second = Watching(live, may_see)
    await ends_with(first, "taken")
    assert live.is_on
    allowed = False
    await ends_with(second, "permission")
    third = Watching(live)
    await until(lambda: bool(third.told))
    live._end("sign")
    await ends_with(third, "sign")
    fourth = Watching(live)
    await until(lambda: bool(fourth.told))
    monkeypatch.setattr(desktop, "is_locked", _yes)
    await ends_with(fourth, "locked")
    monkeypatch.undo()
    monkeypatch.setattr(living, "_REST", -1)
    await ends_with(Watching(live), "rest")
    assert not live.is_on


# In a conversation


def talks(provider: FakeProvider) -> list[Request]:
    """What the model was asked, without the titles for conversations."""
    return [one for one in provider.requests if one.tools]


@pytest.fixture
async def seen(start: Start, provider: FakeProvider) -> AsyncIterator[tuple[Api, Desktop, FakeScreen]]:
    fields = [part("field", "Matn", 110, 140), part("button", "Saqlash", 300, 140), part("button", "Chop", 400, 140)]
    desktop, screen = desktop_with(CALCULATOR, EDITOR, parts={EDITOR.id: fields})
    provider.known = [*provider.known, EYES]
    yield await start(desktop=desktop), desktop, screen


async def test_a_question_comes_with_what_the_user_sees(
    seen: tuple[Api, Desktop, FakeScreen], provider: FakeProvider
) -> None:
    api, desktop, screen = seen
    await allow(api, screen=True)
    screen.place = (310, 150)
    watching = Watching(desktop.live)
    await until(lambda: len(desktop.live._moments) == 1)
    screen.colours[EDITOR.id] = "#c03030"
    await until(lambda: len(desktop.live._moments) == 2)
    provider.scripts = [answer("Bu saqlash tugmasi.")]
    result = await finished(api, await send(api, "Bu nima?", model=EYES.id))
    # Nobody was asked, and the model did not have to ask for it either.
    assert [(step["tool"], step["status"], step["about"]) for step in result["steps"]] == [
        ("look_at_screen", "done", "Mousepad")
    ]
    messages = talks(provider)[-1].messages
    said = "\n".join(message.text for message in messages)
    assert "mouse is on [2] button “Saqlash”" in said and "seconds ago: Mousepad" in said
    assert len(messages[-1].images) == 2
    # The mouse is in the last picture, where the user has it.
    now = Image.open(io.BytesIO(messages[-1].images[-1].data)).convert("RGB")
    x, y = 310 - EDITOR.x, 150 - EDITOR.y
    assert f"at x {x}, y {y} of the picture" in said
    light, beside = (now.getpixel(place) for place in ((x + 4, y + 12), (x - 6, y + 12)))
    assert isinstance(light, tuple) and isinstance(beside, tuple) and min(light) > 200 > max(beside[1:])
    assert "lets you watch" in messages[0].text
    await watching.end()
    provider.scripts = [answer("Salom.")]
    result = await finished(api, await send(api, "Salom", model=EYES.id))
    assert result["steps"] == [] and "lets you watch" not in talks(provider)[-1].messages[0].text


async def test_the_page_can_let_it_watch(seen: tuple[Api, Desktop, FakeScreen]) -> None:
    api, desktop, _ = seen
    refused = await api.post("/api/desktop/live", json={"language": "uz"})
    assert refused.status_code == 403 and not desktop.live.is_on
    assert (await api.post("/api/desktop/live", json={"language": "xx"})).status_code == 422
    await allow(api, screen=True)
    asking = asyncio.create_task(api.post("/api/desktop/live", json={"language": "uz"}))
    await until(lambda: desktop.live.state.on)
    desktop.live._end("sign")
    lines = [json.loads(line) for line in (await asking).text.splitlines() if line]
    assert lines[0]["program"] == "Mousepad" and lines[-1] == {
        **{"on": False, "ended": "sign", "program": None, "title": None, "hidden": False}
    }


# Several steps in one go


async def test_steps_in_one_go_mean_what_was_shown_last(
    seen: tuple[Api, Desktop, FakeScreen], provider: FakeProvider
) -> None:
    api, _, screen = seen
    await allow(api, screen=True, control=True, autonomy="full")

    def new_button(there: FakeScreen) -> None:
        there.parts[EDITOR.id].insert(0, part("button", "Yangi", 200, 300))

    screen.after = {"Matn": new_button}
    provider.scripts = [
        wants(("look_at_screen", {})),
        # After the first click there is one button more, and every number is another one.
        wants(("click", {"control": 1}), ("type_text", {"text": "salom"}), ("click", {"control": 2})),
        answer("Tayyor."),
    ]
    result = await finished(api, await send(api, "Yoz va saqla", model=EYES.id))
    assert [step["status"] for step in result["steps"]] == ["done"] * 4
    assert [done[2] for done in screen.done if done[0] == "left"] == ["Matn", "Saqlash"]
    # One picture for all of it: how it looks at the end.
    assert len(talks(provider)[-1].messages[-1].images) <= 1


async def test_a_row_of_steps_is_done_one_by_one(
    seen: tuple[Api, Desktop, FakeScreen], provider: FakeProvider
) -> None:
    api, _, screen = seen
    await allow(api, screen=True, control=True, autonomy="full")
    row = [
        {"tool": "click", "control": 1, "x": None},
        {"tool": "type_text", "text": "salom"},
        {"tool": "press_keys", "keys": "ctrl+s"},
    ]
    provider.scripts = [
        wants(("look_at_screen", {})),
        wants(("do_steps", {"steps": row})),
        # Written down as a text, as some models do.
        wants(("do_steps", {"steps": json.dumps(row[2:])})),
        # What makes no sense is told to the model, and nothing of it is done.
        wants(("do_steps", {"steps": [{"control": 1}]}), ("do_steps", {})),
        answer("Tayyor."),
    ]
    result = await finished(api, await send(api, "Yoz va saqla", model=EYES.id))
    assert [(step["tool"], step["status"]) for step in result["steps"]] == [
        ("look_at_screen", "done"),
        ("click", "done"),
        ("type_text", "done"),
        ("press_keys", "done"),
        ("press_keys", "done"),
        (None, "failed"),
        (None, "failed"),
    ]
    assert [done[1] for done in screen.done if done[0] in ("typed", "keys")] == [
        "salom",
        "Control_L+s",
        "Control_L+s",
    ]
    asked_for = talks(provider)
    [offered] = [tool for tool in asked_for[0].tools if tool.name == "do_steps"]
    step = offered.parameters["properties"]["steps"]["items"]
    assert step["required"] == ["tool"] and {"control", "text", "keys", "to_control", "do"} <= set(step["properties"])
    # The model sees what it has asked for as the single calls, each with its answer.
    after = asked_for[2].messages
    calls = next(message.tool_calls for message in reversed(after) if message.tool_calls)
    assert [call.name for call in calls] == ["click", "type_text", "press_keys"]
    assert {call.id for call in calls} == {message.tool_call_id for message in after[-4:] if message.role == "tool"}


async def test_a_row_needs_what_it_is_made_of(seen: tuple[Api, Desktop, FakeScreen], provider: FakeProvider) -> None:
    api, _, _ = seen
    await allow(api, screen=True)
    provider.scripts = [answer("Salom.")]
    await finished(api, await send(api, "Salom", model=EYES.id))
    assert "do_steps" not in {tool.name for tool in talks(provider)[0].tools}


async def test_after_a_step_that_fails_the_others_are_not_done(
    seen: tuple[Api, Desktop, FakeScreen], provider: FakeProvider
) -> None:
    api, _, screen = seen
    await allow(api, screen=True, control=True, autonomy="full")
    screen.after = {"Matn": lambda there: there.parts[EDITOR.id].pop(1)}
    provider.scripts = [
        wants(("look_at_screen", {})),
        wants(("click", {"control": 1}), ("click", {"control": 2}), ("press_keys", {"keys": "enter"}), ("clock", {})),
        wants(("press_keys", {"keys": "escape"})),
        answer("Boʻlmadi."),
    ]
    result = await finished(api, await send(api, "Saqla", model=EYES.id))
    steps = [(step["tool"], step["status"], step["reasons"]) for step in result["steps"]]
    assert steps[1:] == [
        ("click", "done", []),
        ("click", "failed", []),
        ("press_keys", "refused", ["before"]),
        ("clock", "done", []),
        # In the next go it can begin anew.
        ("press_keys", "done", []),
    ]
    assert [done[1] for done in screen.done if done[0] == "keys"] == ["Escape"]


async def test_every_step_brings_a_new_picture(seen: tuple[Api, Desktop, FakeScreen], provider: FakeProvider) -> None:
    api, _, screen = seen
    await allow(api, screen=True, control=True, autonomy="full")
    screen.after = {"Saqlash": lambda there: there.colours.update({EDITOR.id: "#30c030"})}
    provider.scripts = [
        wants(("look_at_screen", {})),
        wants(("click", {"control": 2})),
        wants(("click", {"control": 3})),
        answer("Tayyor."),
    ]
    await finished(api, await send(api, "Saqla", model=EYES.id))
    _, looked, saved, printed = talks(provider)
    assert len(looked.messages[-1].images) == 1 and len(saved.messages[-1].images) == 1
    assert saved.messages[-1].images != looked.messages[-1].images
    # Nothing was different after the last one.
    assert printed.messages[-1].images == () and "Nothing that can be seen has changed" in printed.messages[-1].text


async def test_after_a_window_has_gone_the_next_one_is_shown(
    seen: tuple[Api, Desktop, FakeScreen], provider: FakeProvider
) -> None:
    api, _, screen = seen
    await allow(api, screen=True, control=True, autonomy="full")
    screen.after = {"Saqlash": lambda there: there.do(CALCULATOR.id, "show")}
    provider.scripts = [
        wants(("look_at_screen", {})),
        wants(("click", {"control": 2})),
        wants(("use_window", {"window": 1, "do": "close"})),
        answer("Tayyor."),
    ]
    await finished(api, await send(api, "Kalkulyatorni yop", model=EYES.id))
    _, _, clicked, closed = talks(provider)
    assert "Another window is in front now" in clicked.messages[-2].text and "KCalc" in clicked.messages[-2].text
    assert "is closed now" in closed.messages[-2].text and "Mousepad" in closed.messages[-2].text
    assert len(clicked.messages[-1].images) == len(closed.messages[-1].images) == 1


async def test_the_next_place_is_shown_once_the_user_has_done_the_first(
    seen: tuple[Api, Desktop, FakeScreen], provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    api, desktop, screen = seen
    await allow(api, screen=True, autonomy="full")
    marks: list[tuple[str, float]] = []

    async def point(_: Any, control: Any, place: Any, words: str, seconds: float = 20) -> bool:
        marks.append((words, seconds))
        return True

    monkeypatch.setattr(desktop, "point_out", point)
    monkeypatch.setattr("argus.agent.desk._LONGEST_WAIT", 1)
    screen.pressed = 0.0
    shown = {"control": 2, "words": "Shuni bosing"}
    provider.scripts = [
        wants(("look_at_screen", {})),
        *[wants(("point_out", shown | {"more": True}))] * 3,
        wants(("point_out", shown | {"more": False})),
        answer("Boʻldi."),
    ]
    begun = await send(api, "Oʻzim saqlamoqchiman", model=EYES.id)

    async def has_shown(count: int) -> None:
        await until(lambda: len(marks) == count)
        await asyncio.sleep(0.15)

    await has_shown(1)
    # A click on the page of the assistant itself is not what it waits for.
    here = replace(EDITOR, active=False), replace(PAGE, active=True)
    screen.windows_now, before = [*here], screen.windows_now
    screen.pressed = time.monotonic()
    await asyncio.sleep(0.3)
    assert len(marks) == 1
    screen.windows_now, screen.pressed = before, time.monotonic()
    await has_shown(2)
    # Whoever talks is heard at once.
    assert (
        await api.post(f"/api/runs/{begun['messages'][-1]['id']}/tell", json={"text": "Keyin-chi?"})
    ).status_code < 300
    result = await finished(api, begun)
    assert [step["status"] for step in result["steps"] if step["tool"] == "point_out"] == ["done"] * 4
    said = [message.text for message in talks(provider)[-1].messages if message.role == "tool"]
    assert "Then the user has done something." in said[1] and "Saqlash" in said[1]
    assert "Then the user has said something." in said[2]
    assert "The user has not done anything so far." in said[3] and "for 20 seconds" in said[4]
    assert marks[0] == ("Shuni bosing", 1) and marks[-1] == ("Shuni bosing", 20)


async def test_without_full_control_pictures_are_not_sent_unasked(
    seen: tuple[Api, Desktop, FakeScreen], provider: FakeProvider
) -> None:
    api, _, _ = seen
    await allow(api, screen=True, control=True)
    provider.scripts = [wants(("open_app", {"app": "KCalc"})), answer("Ochdim.")]
    await finished(api, await send(api, "Kalkulyatorni och", model=EYES.id))
    assert not any(message.images for message in talks(provider)[-1].messages)
    assert (await api.get("/api/waiting")).json() == []


# The helper that reads buttons


def helper(folder: Path, body: str, monkeypatch: pytest.MonkeyPatch) -> Tree:
    program = folder / "helper.py"
    program.write_text(f"import sys, time, os\n{body}\n")
    monkeypatch.setattr(tree, "_HELPER", program)
    return Tree({"PATH": "/usr/bin:/bin"})


def test_the_helper_stays_for_the_next_question(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    body = "for line in sys.stdin:\n    print('{\"pid\": %d}' % os.getpid(), flush=True)"
    reader = helper(tmp_path, body, monkeypatch)
    first, second = reader.read(EDITOR), reader.read(EDITOR)
    assert first is not None and first == second
    reader.close()
    third = reader.read(EDITOR)
    assert third is not None and third != first
    reader.close()


def test_a_helper_that_is_gone_is_started_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    reader = helper(tmp_path, "sys.stdin.readline()\nprint('{}', flush=True)", monkeypatch)
    assert reader.read(EDITOR) == {}
    time.sleep(0.1)
    assert reader.read(EDITOR) == {}
    reader.close()


def test_a_helper_that_says_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tree, "_PATIENCE", 0.2)
    reader = helper(tmp_path, "time.sleep(30)", monkeypatch)
    began = time.monotonic()
    assert reader.read(EDITOR) is None and time.monotonic() - began < 2
    assert reader._helper is None
