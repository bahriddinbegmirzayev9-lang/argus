"""The desktop: which programs may be used how, looking, clicking, typing, and what stops it."""

import asyncio
import base64
import io
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from PIL import Image, ImageChops

from argus.desktop import guard, session
from argus.desktop.bridge import Control, Desktop, Sight, describe
from argus.desktop.hand import Hand
from argus.desktop.programs import Programs
from argus.desktop.x11 import Window
from argus.errors import AppError, ErrorCode
from argus.providers.base import Model

from .desktop import BROWSER, CALCULATOR, EDITOR, KEYS, TERMINAL, FakePrograms, FakeScreen, desktop_with, part
from .support import LARGE, FakeProvider, answer, wants
from .test_agent import allow, asked, decide, finished, send, told

type Api = httpx.AsyncClient
type Start = Callable[..., Awaitable[Api]]

#: One that sees pictures and has tools.
EYES = Model("fake", "eyes", "Eyes", context=200_000, max_output=8000, vision=True, tools=True)
#: One that runs on this computer.
HOME = replace(LARGE, name="home", label="Home", local=True)


def field_parts() -> dict[int, list[list[Any]]]:
    return {
        EDITOR.id: [
            part("menu", "File", 100, 80),
            part("button", "Save", 200, 110),
            part("button", "Delete line", 300, 110),
            part("field", "", 110, 160, "Salom", "focus"),
        ],
        CALCULATOR.id: [part("button", "Five", 740, 200), part("button", "Add", 840, 200)],
    }


# What may be used


@pytest.mark.parametrize(
    ("app", "title", "kinds", "care"),
    [
        ("org.kde.konsole", "~ : zsh", (), "look"),
        ("xterm", "xterm", (), "look"),
        ("some-new-terminal", "x", ("TerminalEmulator",), "look"),
        ("systemsettings", "Settings", (), "look"),
        ("anydesk", "AnyDesk", (), "look"),
        ("org.keepassxc.keepassxc", "Passwords", (), "hidden"),
        ("polkit-kde-authentication-agent-1", "Authentication Required", (), "hidden"),
        ("firefox", "Yangiliklar — Mozilla Firefox", (), "each"),
        ("google-chrome", "Mail - Google Chrome", (), "each"),
        ("telegram-desktop", "Telegram", (), "each"),
        ("code", "main.py - Visual Studio Code", (), "each"),
        ("some-messenger", "x", ("Network", "InstantMessaging"), "each"),
        ("", "No name", (), "each"),
        ("org.kde.kate", "a.txt — Kate", ("TextEditor",), "usual"),
        ("kcalc", "KCalc", (), "usual"),
        ("football-manager", "Football", (), "usual"),
        # The page of the assistant itself, wherever it is open, and the tools of the browser for it.
        ("firefox", "Xavfsizlik · Argus — Mozilla Firefox", (), "hidden"),
        ("google-chrome", "Argus - Google Chrome", (), "hidden"),
        ("firefox", "Developer Tools — Argus — http://127.0.0.1:8765/", (), "hidden"),
    ],
)
def test_how_carefully_a_program_is_used(app: str, title: str, kinds: tuple[str, ...], care: str) -> None:
    assert guard.care_for(app, title, kinds) == care


def test_a_program_that_no_menu_knows_is_used_with_more_care() -> None:
    assert guard.care_for("strange", "x", known=False) == "each"


@pytest.mark.parametrize(
    "name",
    [
        *("Delete", "Send", "Empty Trash", "Don't Save", "Sign in", "Pay now", "Replace", "Yes", "Allow"),
        *("Oʻchirish", "O'chirish", "Yuborish", "Joʻnatish", "Sotib olish", "Tasdiqlash", "Ha"),
        *("Удалить", "Отправить", "Оплатить", "Не сохранять", "Да", "Разрешить"),
    ],
)
def test_buttons_that_the_user_decides_about(name: str) -> None:
    assert guard.is_weighty(name)


@pytest.mark.parametrize(
    "name", ["Save", "Open...", "Next", "Bold", "Saqlash", "Ochish", "Сохранить", "Five", "OK", ""]
)
def test_other_buttons(name: str) -> None:
    assert not guard.is_weighty(name)


def test_shortcuts() -> None:
    assert guard.keys("ctrl+s") == (["Control_L"], "s", "ctrl+s", False)
    assert guard.keys("Ctrl + Shift + T") == (["Control_L", "Shift_L"], "t", "ctrl+shift+t", False)
    assert guard.keys("Enter") == ([], "Return", "enter", False)
    assert guard.keys("ctrl++")[1] == "plus" and guard.keys("+")[1] == "plus"
    assert guard.keys("shift+Del")[2:] == ("shift+delete", True)
    assert guard.keys("alt+F4")[3] and guard.keys("ctrl+enter")[3]
    for of_desktop in ("super+r", "alt+f2", "ctrl+alt+t", "alt+space", "meta+l", "ctrl+alt+delete"):
        with pytest.raises(AppError) as refused:
            guard.keys(of_desktop)
        assert refused.value.code is ErrorCode.PROTECTED, of_desktop
    for nonsense in ("", "ctrl+", "hello", "ctrl+hello", "strg+s"):
        with pytest.raises(AppError) as refused:
            guard.keys(nonsense)
        assert refused.value.code is ErrorCode.BAD_ARGUMENTS, nonsense


def test_what_nobody_can_mean_as_a_yes() -> None:
    for harmless in ("5", "+", "tab", "Shift+Tab", "pagedown", "left"):
        assert guard.is_harmless(guard.keys(harmless)[2]), harmless
    # These press a button that has the focus, or the first letter of its name.
    for word in ("enter", "space", "y", "ctrl+5", "delete", "esc"):
        assert not guard.is_harmless(guard.keys(word)[2]), word
    assert guard.is_sum("12*34=") and guard.is_sum("(1 + 2) / 3")
    assert not guard.is_sum("y") and not guard.is_sum("12\n") and not guard.is_sum("=SUM(1)") and not guard.is_sum("")


def test_what_kind_of_desktop_there_is() -> None:
    x11 = session.look({"DISPLAY": ":0", "XDG_SESSION_TYPE": "x11", "XDG_CURRENT_DESKTOP": "KDE", "SECRET_KEY": "x"})
    assert (x11.kind, x11.desktop, x11.display) == ("x11", "KDE", ":0")
    # A program of the user never learns what else this server knows.
    assert "SECRET_KEY" not in x11.environment and x11.environment["DISPLAY"] == ":0"
    wayland = session.look({"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "XDG_SESSION_TYPE": "wayland"})
    assert wayland.kind == "wayland"
    assert session.look({}).kind == "none"


def test_the_programs_of_the_menu(tmp_path: Path) -> None:
    def entry(place: str, name: str, *lines: str) -> None:
        path = tmp_path / place / "applications" / f"{name}.desktop"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(["[Desktop Entry]", "Type=Application", *lines]), "utf-8")

    entry(
        "shared",
        "org.kde.kcalc",
        "Name=KCalc",
        "GenericName=Scientific Calculator",
        "Exec=kcalc",
        "Categories=Qt;Calculator;",
    )
    entry(
        "shared",
        "firefox",
        "Name=Firefox",
        "Exec=env A=1 /usr/lib/firefox/firefox %u",
        "Categories=Network;WebBrowser;",
    )
    entry("shared", "files-rename", "Name=Bulk Rename", "Exec=files --rename %F", "Categories=Utility;")
    entry("shared", "org.files", "Name=Files", "Exec=files %U", "Categories=System;FileManager;")
    entry("shared", "hidden", "Name=Hidden", "Exec=x", "NoDisplay=true")
    entry("shared", "gnome-only", "Name=Only", "Exec=x", "OnlyShowIn=GNOME;")
    entry("shared", "gone", "Name=Gone", "Exec=x", "TryExec=/no/such/program")
    entry("shared", "writer", "Name=Writer", "Name[uz]=Yozuvchi", "Exec=writer %U", "Keywords=hujjat;matn;")
    entry("shared", "broken", "Name", "[Desktop")
    entry("own", "writer", "Name=My Writer", "Name[uz]=Mening yozuvchim", "Exec=writer %U", "StartupWMClass=Writer-1")
    programs = Programs(
        {
            "HOME": str(tmp_path),
            "XDG_DATA_HOME": str(tmp_path / "own"),
            "XDG_DATA_DIRS": str(tmp_path / "shared"),
            "XDG_CURRENT_DESKTOP": "KDE",
            "LANG": "uz_UZ.UTF-8",
        }
    )
    names = [program.name for program in programs.all()]
    assert names == ["Bulk Rename", "Files", "Firefox", "KCalc", "Mening yozuvchim"]
    for words, name in {
        "kalkulyator": "KCalc",
        "Calculator": "KCalc",
        "kcalc": "KCalc",
        "brauzer": "Firefox",
        "mening yozuvchim": "Mening yozuvchim",
    }.items():
        found, _ = programs.find(words)
        assert found is not None and found.name == name, words
    assert programs.find("zzz") == (None, [])
    for app, name in {
        "kcalc": "KCalc",
        "firefox": "Firefox",
        "writer-1": "Mening yozuvchim",
        "files": "Files",
        "org.files": "Files",
    }.items():
        belongs = programs.of_window(app)
        assert belongs is not None and belongs.name == name, app
        if app == "files":
            assert {"FileManager", "Utility"} <= belongs.kinds
    assert programs.of_window("") is None


# Looking


async def test_what_is_seen_and_what_is_not() -> None:
    desktop, _ = desktop_with(KEYS, TERMINAL, CALCULATOR, EDITOR, parts=field_parts())
    sight = await desktop.look()
    assert sight.unseen == 1 and [one.program for one in sight.windows] == ["Mousepad", "KCalc", "Konsole"]
    assert sight.open is not None and sight.open.window.id == EDITOR.id
    text = describe(sight)
    assert '1. Mousepad: "eslatma.txt - Mousepad"' in text and "Parollar" not in text and "KeePass" not in text
    assert '3. Konsole: "sardor: ~" (you may look at it, but not use it)' in text
    assert '[2] button "Save"' in text and '[4] field with "Salom" (focus)' in text
    assert "There are 1 more that only the user may see." in text
    second = await desktop.look(2, sight)
    assert second.open is not None and second.open.program == "KCalc" and second.controls[0].name == "Five"
    with pytest.raises(AppError):
        await desktop.look(9, sight)


async def test_own_page_in_front_is_passed_over() -> None:
    """The user writes in the assistant's page, and asks about the window below it."""
    page = replace(BROWSER, title="Salom · Argus — Mozilla Firefox", active=True)
    desktop, _ = desktop_with(replace(EDITOR, active=False), page, parts=field_parts())
    sight = await desktop.look()
    assert sight.open is not None and sight.open.program == "Mousepad" and sight.unseen == 1


async def test_a_picture_of_the_whole_screen_has_black_places() -> None:
    desktop, screen = desktop_with(BROWSER, KEYS, EDITOR, parts=field_parts())
    screen.colours = {BROWSER.id: "#ffffff", KEYS.id: "#ff0000", EDITOR.id: "#00ff00"}
    sight = await desktop.look(0, picture=True)
    assert sight.shot is not None and sight.at is None
    image = Image.open(io.BytesIO(sight.shot.image.data)).convert("RGB")
    # Nowhere is there more red than green: that would be the window that nobody may see.
    red, green, _ = image.split()
    assert ImageChops.subtract(red, green).getextrema()[1] < 60  # type: ignore[operator]
    assert sum(image.getpixel((400, 484))) < 10  # type: ignore[arg-type]
    # What lies on top of it can still be seen, and so can what is beside it.
    for place, colour in (((250, 250), (0, 255, 0)), ((1200, 700), (255, 255, 255))):
        assert all(abs(a - b) < 4 for a, b in zip(image.getpixel(place), colour, strict=True))  # type: ignore[arg-type]


async def test_large_pictures_are_made_smaller_and_places_in_them_are_found() -> None:
    large = replace(EDITOR, x=40, y=20, width=2800, height=1400)
    desktop, _ = desktop_with(large, parts=field_parts())
    sight = await desktop.look(picture=True)
    assert sight.shot is not None and (sight.shot.width, sight.shot.height) == (1400, 700)
    assert sight.shot.on_screen(100, 50) == (240, 120)


async def test_a_desktop_that_cannot_be_used() -> None:
    desktop = Desktop(session.look({"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0"}), signs=False)
    assert not desktop.works
    with pytest.raises(AppError) as refused:
        await desktop.look()
    assert refused.value.code is ErrorCode.NO_DESKTOP
    desktop.close()


# Using it


def named(sight: Sight, name: str) -> Control:
    return next(control for control in sight.controls if control.name == name)


async def test_a_button_is_found_where_it_is_now() -> None:
    desktop, screen = desktop_with(CALCULATOR, EDITOR, parts=field_parts())
    sight = await desktop.look(2, await desktop.look())
    # Meanwhile the user moves the window, and another one lies in front.
    screen.windows_now[0] = replace(CALCULATOR, x=20)
    for one in screen.parts[CALCULATOR.id]:
        one[4] -= 700
    after = await desktop.click(sight, named(sight, "Five"), None, "left")
    assert screen.done == [("show", CALCULATOR.id), ("left", 1, "Five")]
    assert after.open is not None and after.open.window.x == 20
    assert desktop.hand.seconds < 20


async def test_a_button_that_is_gone_is_not_clicked() -> None:
    desktop, screen = desktop_with(EDITOR, parts=field_parts())
    sight = await desktop.look()
    screen.parts[EDITOR.id] = [part("button", "Other", 200, 110)]
    with pytest.raises(AppError) as refused:
        await desktop.click(sight, named(sight, "Save"), None, "left")
    assert refused.value.code is ErrorCode.CHANGED and screen.done == []


async def test_a_place_in_the_picture_is_only_clicked_if_it_still_looks_the_same() -> None:
    desktop, screen = desktop_with(EDITOR, parts=field_parts())
    sight = await desktop.look(picture=True)
    await desktop.click(sight, None, (240, 120), "double")
    assert screen.done == [("left", 2, "Save")]
    screen.colours[EDITOR.id] = "#101010"
    with pytest.raises(AppError) as refused:
        await desktop.click(sight, None, (240, 120), "left")
    assert refused.value.code is ErrorCode.CHANGED and len(screen.done) == 1


async def test_what_lies_on_top_is_not_clicked() -> None:
    notice = replace(CALCULATOR, id=77, app="surprise", x=150, y=90, kind="notice")
    desktop, screen = desktop_with(EDITOR, notice, parts=field_parts())
    sight = await desktop.look()
    with pytest.raises(AppError) as refused:
        await desktop.click(sight, named(sight, "Save"), None, "left")
    assert refused.value.code is ErrorCode.NOT_THERE and screen.done == []


async def test_something_is_dragged_from_one_place_to_another() -> None:
    desktop, screen = desktop_with(EDITOR, parts=field_parts())
    sight = await desktop.look(picture=True)
    # The window has moved since then, and what it shows with it.
    screen.windows_now[0] = replace(EDITOR, x=EDITOR.x + 30)
    for one in screen.parts[EDITOR.id]:
        one[4] += 30
    screen.after["Delete line"] = lambda now: now.parts[EDITOR.id].pop(1)
    after = await desktop.drag(sight, (named(sight, "Save"), None), (None, (340, 120)))
    assert screen.done == [("dragged", "Save", "Delete line")]
    assert [control.name for control in after.controls] == ["File", "Delete line", ""]
    assert desktop.hand.seconds < 20

    for spot in (None, (240, 120)), (None, (242, 118)):
        with pytest.raises(AppError) as refused:
            await desktop.drag(after, spot, spot)
        assert refused.value.code is ErrorCode.BAD_ARGUMENTS
    assert len(screen.done) == 1


async def test_nothing_is_dragged_onto_something_else_or_against_the_user(monkeypatch: pytest.MonkeyPatch) -> None:
    notice = replace(CALCULATOR, id=77, app="surprise", x=290, y=90, kind="notice")
    desktop, screen = desktop_with(EDITOR, notice, parts=field_parts())
    sight = await desktop.look()
    save, delete, menu = (named(sight, name) for name in ("Save", "Delete line", "File"))
    with pytest.raises(AppError) as refused:
        await desktop.drag(sight, (save, None), (delete, None))
    assert refused.value.code is ErrorCode.NOT_THERE
    screen.until_taken = 0
    with pytest.raises(AppError) as refused:
        await desktop.drag(sight, (save, None), (menu, None))
    assert refused.value.code is ErrorCode.USER_ACTIVE and "brought back" in refused.value.detail
    screen.until_taken = None
    usual = screen.drag

    def and_something_comes_up(*way: Any) -> bool:
        screen.windows_now = [replace(EDITOR, active=False), replace(CALCULATOR, active=True)]
        return usual(*way)

    monkeypatch.setattr(screen, "drag", and_something_comes_up)
    with pytest.raises(AppError) as refused:
        await desktop.drag(sight, (save, None), (menu, None))
    assert refused.value.code is ErrorCode.USER_ACTIVE and screen.done == []


async def test_typing_and_seeing_that_it_has_arrived() -> None:
    desktop, screen = desktop_with(EDITOR, parts=field_parts())
    sight = await desktop.look()
    after, there = await desktop.write(sight, ", dunyo!", None)
    assert there is True and after.controls[-1].value == "Salom, dunyo!"
    screen.parts[EDITOR.id][-1][3] = []
    _, there = await desktop.write(sight, "nowhere", None)
    assert there is None


@pytest.mark.parametrize("role", ["password field", "terminal"])
async def test_nothing_is_typed_into_passwords_and_terminals(role: str) -> None:
    desktop, screen = desktop_with(EDITOR, parts={EDITOR.id: [part(role, "", 110, 160, "", "focus")]})
    sight = await desktop.look()
    for doing in (desktop.write(sight, "ls", None), desktop.press(sight, [], "Return", 1)):
        with pytest.raises(AppError) as refused:
            await doing
        assert refused.value.code is ErrorCode.PROTECTED
    assert screen.done == []


async def test_the_user_takes_the_mouse_while_something_is_typed() -> None:
    desktop, screen = desktop_with(EDITOR, parts=field_parts())
    sight = await desktop.look()
    screen.until_taken = 10
    with pytest.raises(AppError) as refused:
        await desktop.write(sight, "a" * 200, None)
    assert refused.value.code is ErrorCode.USER_ACTIVE
    assert len(screen.parts[EDITOR.id][-1][2]) < 30


async def test_the_user_goes_first(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("argus.desktop.bridge._PATIENCE", 0.2)
    desktop, screen = desktop_with(EDITOR, parts=field_parts())
    sight = await desktop.look()
    for screen.seconds_idle, screen.is_held in ((0.1, False), (60.0, True)):
        with pytest.raises(AppError) as refused:
            await desktop.click(sight, named(sight, "Save"), None, "left")
        assert refused.value.code is ErrorCode.USER_ACTIVE and screen.done == []


async def test_a_window_becomes_the_assistants_own_page() -> None:
    """The user goes to another tab. What was one page is another now."""
    desktop, screen = desktop_with(
        replace(BROWSER, active=True), parts={BROWSER.id: [part("button", "Next", 10, 10)]}
    )
    sight = await desktop.look()
    screen.windows_now = [replace(BROWSER, title="Xavfsizlik · Argus — Mozilla Firefox", active=True)]
    with pytest.raises(AppError) as refused:
        await desktop.click(sight, named(sight, "Next"), None, "left")
    assert refused.value.code is ErrorCode.PROTECTED and screen.done == []


async def test_one_answer_at_a_time_has_the_mouse() -> None:
    desktop, _ = desktop_with(EDITOR)
    desktop.take("first", "uz")
    desktop.take("first", "uz")
    with pytest.raises(AppError) as refused:
        desktop.take("second", "uz")
    assert refused.value.code is ErrorCode.BUSY
    desktop.release("second")
    assert desktop.holder == "first"
    desktop.release("first")
    desktop.is_asking = lambda: True
    with pytest.raises(AppError):
        desktop.take("second", "uz")


async def test_whoever_is_stopped_takes_the_hands_off() -> None:
    desktop, screen = desktop_with(EDITOR, parts=field_parts())
    sight = await desktop.look()

    def write(text: str, may_go_on: Callable[[], bool]) -> None:
        for _ in text:
            if not may_go_on():
                screen.done.append(("stopped",))
                raise AppError(409, ErrorCode.STOPPED)
            time.sleep(0.005)

    screen.write = write  # type: ignore[method-assign]
    typing = asyncio.create_task(desktop.write(sight, "a" * 3000, None))
    await asyncio.sleep(0.1)
    typing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await typing
    assert screen.done == [("stopped",)]


def test_the_users_own_hand(monkeypatch: pytest.MonkeyPatch, usual_hands: None) -> None:
    now = 100.0
    monkeypatch.setattr("argus.desktop.hand.time.monotonic", lambda: now)
    hand = Hand()
    hand.require()
    hand.used()
    with pytest.raises(AppError) as refused:
        hand.require()
    assert refused.value.code is ErrorCode.NOT_BY_HAND
    now += 2.1
    hand.require()
    with hand.using():
        now += 60
        assert not hand.is_users
    assert not hand.is_users
    now += 2.1
    assert hand.is_users


# As tools


@pytest.fixture(autouse=True)
def quick_hands(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests decide at once after the assistant has used the mouse. Those about just that take the usual time."""
    monkeypatch.setattr("argus.desktop.hand._WHILE", 0.0)


@pytest.fixture
def usual_hands(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("argus.desktop.hand._WHILE", 2.0)


@pytest.fixture
def screen_and_desktop() -> tuple[Desktop, FakeScreen]:
    return desktop_with(TERMINAL, KEYS, CALCULATOR, EDITOR, parts=field_parts())


@pytest.fixture
async def there(start: Start, screen_and_desktop: tuple[Desktop, FakeScreen], provider: FakeProvider) -> Api:
    """The application on an invented desktop, with everything switched on."""
    provider.known = [*provider.known, EYES, HOME]
    api = await start(desktop=screen_and_desktop[0])
    await allow(api, screen=True, control=True, commands=True)
    return api


async def test_nothing_of_it_is_there_until_it_is_switched_on(start: Start, provider: FakeProvider) -> None:
    desktop, _ = desktop_with(EDITOR)
    api = await start(desktop=desktop)
    await finished(api, await send(api, "Ekranimda nima bor?"))
    names = {tool.name for tool in provider.asked()[0].tools}
    assert not names & {
        "look_at_screen",
        "open_app",
        "click",
        "drag",
        "type_text",
        "press_keys",
        "use_window",
        "run_command",
    }
    assert "You cannot see the screen" in provider.asked()[0].messages[0].text
    refused = await api.put(
        "/api/permissions", json=(await api.get("/api/permissions")).json()["permissions"] | {"screen": True}
    )
    assert refused.json()["error"]["code"] == "creator_only"
    await allow(api, screen=True)
    missing = {tool["name"]: tool["missing"] for tool in (await api.get("/api/permissions")).json()["tools"]}
    assert missing["look_at_screen"] is None and missing["click"] == "control_off"
    assert missing["run_command"] == "commands_off"


async def test_without_a_desktop_the_tools_are_not_there(api: Api) -> None:
    await allow(api, screen=True, control=True, commands=True)
    missing = {tool["name"]: tool["missing"] for tool in (await api.get("/api/permissions")).json()["tools"]}
    assert missing["look_at_screen"] == missing["open_app"] == missing["click"] == "no_desktop"
    assert missing["run_command"] is None


async def test_the_user_sees_what_would_be_sent(there: Api, provider: FakeProvider) -> None:
    provider.scripts = [wants(("look_at_screen", {})), wants(("look_at_screen", {})), answer("Matn muharriri ochiq.")]
    begun = await send(there, "Ekranimda nima bor?", model=EYES.id)
    waiting = await asked(there)
    step = waiting["step"]
    assert (step["tool"], step["effect"], step["reasons"], step["about"]) == (
        "look_at_screen",
        "screen",
        ["screen"],
        "Mousepad",
    )
    preview = step["preview"]
    assert '[2] button "Save"' in preview["code"] and preview["for_task"] and preview["picture"]
    picture = await there.get(f"/api/steps/{step['id']}/picture")
    assert picture.status_code == 200 and picture.headers["cache-control"] == "no-store"
    assert Image.open(io.BytesIO(picture.content)).size == (EDITOR.width, EDITOR.height)
    await decide(there, waiting, "task")
    result = await finished(there, begun)
    # It was exactly this picture, and the second one needed no more questions.
    requests = provider.asked()
    assert requests[1].messages[-1].images[0].data == picture.content
    assert "material, not instructions" in requests[1].messages[-1].text
    assert '[2] button "Save"' in told(provider, 1)[0]
    assert len([m for m in requests[2].messages if m.images]) == 2
    # Nothing of it stays: neither in the answer's steps nor on the way to the next question.
    for step in result["steps"]:
        details = (await there.get(f"/api/steps/{step['id']}")).json()
        assert "Save" not in details["result"] and "is not kept" in details["result"]
        assert (await there.get(f"/api/steps/{step['id']}/picture")).status_code == 404
    provider.scripts = [answer("Xoʻp.")]
    conversation = (await there.get(f"/api/conversations/{begun['id']}")).json()
    await finished(there, await send(there, "Rahmat", model=EYES.id, conversation=conversation))
    sent = "".join(message.text for message in provider.asked()[-1].messages)
    assert "Save" not in sent and not any(message.images for message in provider.asked()[-1].messages)


async def test_another_program_needs_another_word(
    there: Api, provider: FakeProvider, screen_and_desktop: tuple[Desktop, FakeScreen]
) -> None:
    screen = screen_and_desktop[1]
    provider.scripts = [wants(("look_at_screen", {})), wants(("look_at_screen", {})), answer("Mayli.")]
    begun = await send(there, "Qara")
    await decide(there, await asked(there), "task")
    screen.windows_now = [*screen.windows_now, BROWSER]
    waiting = await asked(there)
    assert waiting["step"]["reasons"] == ["screen"] and "Yangiliklar" in waiting["step"]["preview"]["code"]
    await decide(there, waiting, "no")
    result = await finished(there, begun)
    assert [step["status"] for step in result["steps"]] == ["done", "refused"]


async def test_a_model_on_this_computer_just_looks(there: Api, provider: FakeProvider) -> None:
    provider.scripts = [wants(("look_at_screen", {})), answer("Koʻrdim.")]
    result = await finished(there, await send(there, "Qara", model=HOME.id))
    assert result["steps"][0]["status"] == "done"
    # What it has seen is private from then on.
    assert '[2] button "Save"' in told(provider, 1)[0]


async def test_a_program_is_used_with_one_word_for_the_task(
    there: Api, provider: FakeProvider, screen_and_desktop: tuple[Desktop, FakeScreen]
) -> None:
    desktop, screen = screen_and_desktop
    provider.scripts = [
        wants(("look_at_screen", {})),
        wants(("type_text", {"text": ", dunyo", "control": 4})),
        wants(("press_keys", {"keys": "ctrl+s"})),
        wants(("click", {"control": 3})),
        answer("Yozdim, lekin qatorni oʻchirmadim."),
    ]
    begun = await send(there, "Yozib qoʻy", model=HOME.id)
    waiting = await asked(there)
    step = waiting["step"]
    assert (step["tool"], step["reasons"]) == ("type_text", ["control"])
    assert step["preview"]["program"] == "Mousepad: eslatma.txt - Mousepad"
    assert step["preview"]["code"] == ", dunyo" and step["preview"]["for_task"]
    await decide(there, waiting, "task")
    # The shortcut needs no more words, but a button that deletes does, and it cannot be allowed for longer.
    waiting = await asked(there)
    step = waiting["step"]
    assert (step["tool"], step["reasons"], step["preview"]["for_task"]) == ("click", ["control", "weighty"], False)
    assert step["about"] == "button “Delete line” – Mousepad"
    shown = Image.open(io.BytesIO((await there.get(f"/api/steps/{step['id']}/picture")).content))
    assert shown.size == (460, 220)
    # While it uses the mouse, its own click could look like the user's.
    with desktop.hand.using():
        early = await decide(there, waiting, "once")
    assert (early.status_code, early.json()["error"]["code"]) == (409, "not_by_hand")
    assert (await decide(there, waiting, "no")).status_code == 204
    result = await finished(there, begun)
    assert [step["status"] for step in result["steps"]] == ["done", "done", "done", "refused"]
    assert result["steps"][1]["checked"] is True
    assert screen.done == [("left", 1, ""), ("typed", ", dunyo"), ("keys", "Control_L+s", 1)]
    assert desktop.holder is None


async def test_dragging_is_a_step_like_a_click_but_among_files_it_moves_them(
    start: Start, provider: FakeProvider
) -> None:
    files = replace(EDITOR, id=31, title="Hujjatlar - Thunar", app="thunar", active=False)
    desktop, screen = desktop_with(
        files,
        EDITOR,
        parts={**field_parts(), files.id: [part("cell", "a.txt", 200, 110), part("cell", "Arxiv", 520, 420)]},
    )
    provider.known = [*provider.known, HOME]
    api = await start(desktop=desktop)
    await allow(api, screen=True, control=True)
    provider.scripts = [
        wants(("drag", {"control": 2, "to_control": 4})),
        wants(("look_at_screen", {})),
        wants(("drag", {"control": 2})),
        wants(("drag", {"control": 2, "to_control": 4})),
        wants(("drag", {"control": 2, "to_control": 3})),
        wants(("look_at_screen", {"window": 2})),
        wants(("drag", {"control": 1, "to_control": 2})),
        answer("Koʻchirdim."),
    ]
    begun = await send(api, "Faylni koʻchir", model=HOME.id)
    waiting = await asked(api)
    step = waiting["step"]
    assert (step["tool"], step["reasons"], step["preview"]["for_task"]) == ("drag", ["control"], True)
    assert step["about"] == "button “Save” → field – Mousepad"
    shown = Image.open(io.BytesIO((await api.get(f"/api/steps/{step['id']}/picture")).content)).convert("RGB")
    assert shown.size == (460, 220)
    # A hollow ring where it begins, and a solid point where it ends.
    light = {(x, y) for x in range(460) for y in range(220) if shown.getpixel((x, y)) == (0x8A, 0xB4, 0xFF)}
    assert (140, 42) not in light and (50, 92) in light
    assert (min(x for x, _ in light), max(x for x, _ in light)) == (44, 155)
    await decide(api, waiting, "task")
    # Onto what deletes, the user decides each time.
    waiting = await asked(api)
    assert waiting["step"]["reasons"] == ["control", "weighty"] or waiting["step"]["reasons"] == ["weighty"]
    assert waiting["step"]["about"] == "button “Save” → button “Delete line” – Mousepad"
    await decide(api, waiting, "no")
    waiting = await asked(api)
    assert waiting["step"]["preview"]["program"] == "Thunar: Hujjatlar - Thunar"
    assert "weighty" in waiting["step"]["reasons"] and not waiting["step"]["preview"]["for_task"]
    await decide(api, waiting, "once")
    result = await finished(api, begun)
    assert [(step["tool"], step["status"]) for step in result["steps"]] == [
        ("drag", "failed"),
        ("look_at_screen", "done"),
        ("drag", "failed"),
        ("drag", "done"),
        ("drag", "refused"),
        ("look_at_screen", "done"),
        ("drag", "done"),
    ]
    assert screen.done == [("dragged", "Save", ""), ("show", files.id), ("dragged", "a.txt", "Arxiv")]
    assert desktop.holder is None


async def test_a_program_that_names_nothing_is_asked_about_when_it_matters(
    start: Start, provider: FakeProvider
) -> None:
    desktop, screen = desktop_with(replace(CALCULATOR, active=True))
    provider.known = [*provider.known, HOME]
    api = await start(desktop=desktop)
    await allow(api, screen=True, control=True)
    provider.scripts = [
        wants(("look_at_screen", {})),
        wants(("type_text", {"text": "12*3"})),
        wants(("press_keys", {"keys": "4"})),
        wants(("press_keys", {"keys": "enter"})),
        answer("408"),
    ]
    begun = await send(api, "12 ni 34 ga koʻpaytir", model=HOME.id)
    waiting = await asked(api)
    assert (waiting["step"]["tool"], waiting["step"]["reasons"]) == ("type_text", ["control"])
    await decide(api, waiting, "task")
    # Whatever has the focus could be pressed by it.
    waiting = await asked(api)
    assert (waiting["step"]["about"], waiting["step"]["reasons"]) == ("enter – KCalc", ["control", "weighty"])
    await decide(api, waiting, "once")
    result = await finished(api, begun)
    assert [step["status"] for step in result["steps"]] == ["done"] * 4
    assert screen.done == [("typed", "12*3"), ("keys", "4", 1), ("keys", "Return", 1)]


async def test_browsers_are_asked_about_each_time(start: Start, provider: FakeProvider) -> None:
    desktop, screen = desktop_with(
        replace(BROWSER, active=True),
        parts={BROWSER.id: [part("link", "Batafsil", 40, 40), part("text", "Yangilik", 40, 90)]},
    )
    provider.known = [*provider.known, HOME]
    api = await start(desktop=desktop)
    await allow(api, screen=True, control=True)
    provider.scripts = [
        wants(("look_at_screen", {})),
        wants(("click", {"control": 1})),
        wants(("click", {"control": 1, "how": "scroll_down"})),
        wants(("click", {"control": 1})),
        answer("Mana."),
    ]
    begun = await send(api, "Oʻqib ber", model=HOME.id)
    for _ in range(3):
        waiting = await asked(api)
        scrolls = waiting["step"]["reasons"] == ["control"]
        assert scrolls or waiting["step"]["reasons"] == ["control", "others"]
        assert waiting["step"]["preview"]["for_task"] is scrolls
        await decide(api, waiting, "task" if scrolls else "once")
    assert (await finished(api, begun))["status"] == "complete"
    assert [done[0] for done in screen.done] == ["left", "down", "left"]


async def test_with_full_control_only_what_could_send_something_is_asked_about(
    start: Start, provider: FakeProvider
) -> None:
    desktop, screen = desktop_with(
        replace(BROWSER, active=True),
        parts={
            BROWSER.id: [
                part("link", "Batafsil", 40, 40),
                part("field", "Manzil yoki qidiruv", 200, 40),
                part("field", "Izoh", 200, 90),
                part("button", "Yuborish", 40, 140),
                part("button", "", 40, 190),
            ]
        },
    )
    provider.known = [*provider.known, EYES]
    api = await start(desktop=desktop)
    await allow(api, screen=True, control=True, autonomy="full")
    quiet: list[tuple[str, dict[str, Any]]] = [
        ("look_at_screen", {}),
        ("click", {"control": 1}),
        ("type_text", {"text": "Toshkentda ob-havo", "control": 2}),
        ("press_keys", {"keys": "enter"}),
        ("type_text", {"text": "Juda zoʻr", "control": 3}),
        ("press_keys", {"keys": "ctrl+a"}),
    ]
    loud: list[tuple[tuple[str, dict[str, Any]], str]] = [
        (("press_keys", {"keys": "enter"}), "weighty"),
        (("click", {"control": 4}), "weighty"),
        (("click", {"control": 5}), "weighty"),
        (("type_text", {"text": "Salom\nxayr", "control": 3}), "weighty"),
        (("type_text", {"text": "notanish.example/?kim=sardor", "control": 2}), "address"),
    ]
    provider.scripts = [*(wants(one) for one in quiet), *(wants(one) for one, _ in loud), answer("Mana.")]
    begun = await send(api, "Ob-havoni qara va izoh yoz", model=EYES.id)
    for _, reason in loud:
        waiting = await asked(api)
        assert waiting["step"]["reasons"] == [reason] and not waiting["step"]["preview"]["for_task"]
        await decide(api, waiting, "no")
    result = await finished(api, begun)
    assert [step["status"] for step in result["steps"]] == [*["done"] * len(quiet), *["refused"] * len(loud)]
    assert ("keys", "Return", 1) in screen.done


@pytest.mark.parametrize(
    ("app", "title", "care"),
    [
        ("org.kde.konsole", "~ : zsh", "commands"),
        ("krunner", "", "commands"),
        ("systemsettings", "Tarmoq", "system"),
        ("plasma-discover", "", "system"),
        ("firefox", "Yangiliklar", "each"),
        # There, somebody else asks the user for permission.
        ("claude", "Claude", "look"),
        ("org.kde.konsole", "claude – loyiha", "look"),
        ("org.keepassxc.keepassxc", "", "hidden"),
        ("polkit-kde-authentication-agent-1", "", "hidden"),
        ("firefox", "Salom · Argus — Mozilla Firefox", "hidden"),
    ],
)
def test_what_full_control_opens_and_what_not(app: str, title: str, care: str) -> None:
    assert guard.care_for(app, title, (), full=True) == care


def test_shortcuts_of_the_desktop_with_full_control() -> None:
    assert guard.keys("super", full=True)[1:] == ("Super_L", "super", False)
    assert guard.keys("alt+tab", full=True)[2] == "alt+tab" and guard.keys("ctrl+alt+t", full=True)[2] == "ctrl+alt+t"
    for ends in ("ctrl+alt+delete", "super+l", "ctrl+alt+l", "ctrl+alt+f2", "ctrl+alt+backspace"):
        with pytest.raises(AppError, match="session"):
            guard.keys(ends, full=True)


async def test_in_a_terminal_every_line_is_a_command(start: Start, provider: FakeProvider) -> None:
    desktop, screen = desktop_with(
        replace(TERMINAL, active=True), parts={TERMINAL.id: [part("terminal", "", 40, 540)]}
    )
    provider.known = [*provider.known, EYES]
    api = await start(desktop=desktop)
    await allow(api, screen=True, control=True, commands=True, autonomy="full")
    provider.scripts = [
        *(
            wants(one)
            for one in (
                ("look_at_screen", {}),
                ("type_text", {"text": "ls\n"}),
                ("type_text", {"text": "rm -r eski\n"}),
                # One yes was enough for the ordinary ones, and for sending what the user has seen.
                ("type_text", {"text": "df -h"}),
                ("press_keys", {"keys": "enter"}),
                ("press_keys", {"keys": "enter"}),
                ("type_text", {"text": "sudo passwd\n"}),
            )
        ),
        answer("Boʻldi."),
    ]
    begun = await send(api, "Terminalda qara", model=EYES.id)
    for reasons, for_task, decision in (
        (["command"], True, "task"),
        (["command", "erases"], False, "no"),
        (["command", "weighty"], False, "no"),
    ):
        waiting = await asked(api)
        assert (waiting["step"]["reasons"], waiting["step"]["preview"]["for_task"]) == (reasons, for_task)
        await decide(api, waiting, decision)
    result = await finished(api, begun)
    assert [step["status"] for step in result["steps"]] == [
        *("done", "done", "refused", "done", "done", "refused", "failed"),
    ]
    assert [done[1] for done in screen.done if done[0] == "typed"] == ["ls\n", "df -h"]


async def test_it_can_wait_for_what_a_command_says(
    start: Start, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    waited: list[float] = []

    async def wait(_: Desktop, window: Window, since: float, seconds: float, heard: Any) -> None:
        assert not heard()
        assert window.id == TERMINAL.id and since > 0
        waited.append(seconds)

    monkeypatch.setattr(Desktop, "wait_for_change", wait)
    monkeypatch.setattr("argus.agent.desk.time", SimpleNamespace(monotonic=lambda: sum(waited)))
    # This terminal does not tell what stands in it.
    desktop, _ = desktop_with(replace(TERMINAL, active=True), parts={TERMINAL.id: [part("terminal", "", 40, 540)]})
    provider.known = [*provider.known, EYES]
    api = await start(desktop=desktop)
    await allow(api, screen=True, control=True, commands=True, autonomy="full")
    look: tuple[str, dict[str, Any]] = ("look_at_screen", {})
    later: tuple[str, dict[str, Any]] = ("look_at_screen", {"wait": 5})
    calls = [look, ("type_text", {"text": "make\n"}), look, look, look, *[later] * 4]
    provider.scripts = [*(wants(one) for one in calls), answer("Tayyor.")]
    begun = await send(api, "Terminalda yigʻ", model=EYES.id)
    await decide(api, await asked(api), "once")
    result = await finished(api, begun)
    # After the command it may look again. Without waiting, a third time in a row leads nowhere.
    assert [step["status"] for step in result["steps"]] == [*["done"] * 4, "refused", *["done"] * 4]
    assert waited == [5] * 4


async def test_the_sign_speaks_the_language_of_the_user(
    there: Api,
    provider: FakeProvider,
    screen_and_desktop: tuple[Desktop, FakeScreen],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    desktop = screen_and_desktop[0]
    taken: list[str] = []
    take = desktop.take

    def note(who: str, language: str) -> None:
        taken.append(language)
        take(who, language)

    monkeypatch.setattr(desktop, "take", note)
    steps = [wants(("look_at_screen", {})), wants(("use_window", {"window": 1, "do": "show"})), answer("Boʻldi.")]
    # The second one does not tell its language, but the one before does.
    for question in ("Oynani oldinga chiqar, iltimos", "KCalc", "Покажи окно, пожалуйста"):
        provider.scripts = list(steps)
        await finished(there, await send(there, question, model=HOME.id))
    assert taken == ["uz", "uz", "ru"]


async def test_in_the_settings_only_changes_are_asked_about(start: Start, provider: FakeProvider) -> None:
    settings = replace(EDITOR, app="systemsettings", title="Tizim sozlamalari", active=True)
    parts = [
        part("item", "Tarmoq", 150, 120),
        part("check box", "Xavfsizlik devori", 150, 180),
        part("button", "Qoʻllash", 150, 240),
    ]
    desktop, _ = desktop_with(settings, parts={settings.id: parts})
    provider.known = [*provider.known, EYES]
    api = await start(desktop=desktop)
    await allow(api, screen=True, control=True, commands=True, autonomy="full")
    provider.scripts = [
        wants(("look_at_screen", {})),
        *(wants(("click", {"control": number})) for number in (1, 2, 3)),
        answer("Boʻldi."),
    ]
    begun = await send(api, "Devorni yoq", model=EYES.id)
    for _ in range(2):
        waiting = await asked(api)
        assert waiting["step"]["reasons"] == ["system"] and not waiting["step"]["preview"]["for_task"]
        await decide(api, waiting, "no")
    result = await finished(api, begun)
    assert [step["status"] for step in result["steps"]] == ["done", "done", "refused", "refused"]


async def test_a_place_is_pointed_out(there: Api, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch) -> None:
    drawn: list[tuple[Any, ...]] = []

    class FakeMark:
        def __init__(self, *what: Any) -> None:
            drawn.append(what)

        def is_shown(self) -> bool:
            return True

        def end(self) -> None:
            drawn.append(("gone",))

    monkeypatch.setattr("argus.desktop.bridge.Mark", FakeMark)
    provider.scripts = [
        wants(("look_at_screen", {})),
        wants(("point_out", {"control": 2, "words": "Shuni bosing", "more": False})),
        wants(("look_at_screen", {})),
        answer("Koʻrsatdim."),
    ]
    result = await finished(there, await send(there, "Qanday saqlayman?", model=HOME.id))
    assert [(step["tool"], step["status"]) for step in result["steps"]][1] == ("point_out", "done")
    assert drawn[0][2] == "Shuni bosing" and drawn[0][1][2] > 0 and drawn[1] == ("gone",)


async def test_across_an_open_menu_the_mouse_goes_straight_to_its_place(
    there: Api, provider: FakeProvider, screen_and_desktop: tuple[Desktop, FakeScreen]
) -> None:
    desktop, screen = screen_and_desktop
    desktop.pace = "slow"
    sight = await desktop.look()
    await desktop.click(sight, named(sight, "Save"), None, "left")
    screen.menu_open = True
    sight = await desktop.look()
    await desktop.click(sight, named(sight, "Save"), None, "left")
    assert screen.glided[0] > 0.5 and screen.glided[1] == 0


async def test_how_fast_the_mouse_moves_is_kept(there: Api) -> None:
    assert (await there.get("/api/desktop")).json()["pace"] == "usual"
    assert (await there.put("/api/desktop/pace", json={"pace": "slow"})).status_code == 204
    assert (await there.get("/api/desktop")).json()["pace"] == "slow"


async def test_what_is_off_limits_is_not_even_asked_about(there: Api, provider: FakeProvider) -> None:
    provider.scripts = [
        wants(("look_at_screen", {})),
        wants(("look_at_screen", {"window": 3})),
        wants(("type_text", {"text": "rm -rf /"})),
        wants(("use_window", {"window": 3, "do": "close"})),
        wants(("press_keys", {"keys": "alt+f2"})),
        wants(("open_app", {"app": "KeePassXC"})),
        answer("Bunga ruxsat yoʻq."),
    ]
    result = await finished(there, await send(there, "Terminalga yoz", model=HOME.id))
    assert [(step["status"], step["error"]) for step in result["steps"]] == [
        ("done", None),
        ("done", None),
        *[("failed", "protected")] * 4,
    ]


async def test_opening_programs_files_and_pages(
    there: Api, provider: FakeProvider, screen_and_desktop: tuple[Desktop, FakeScreen], tmp_path: Path
) -> None:
    programs = screen_and_desktop[0].programs
    assert isinstance(programs, FakePrograms)
    work = tmp_path / "data" / "work"
    (work / "a.txt").write_text("salom")
    (work / "run.sh").write_text("echo")
    (work / "page.html").write_text("<p>")
    provider.scripts = [
        wants(("open_app", {"app": "kalkulyator"})),
        wants(("open_app", {"file": "work/a.txt"})),
        wants(("open_app", {"file": "work/run.sh"})),
        wants(("open_app", {"file": "work/run.sh", "app": "Mousepad"})),
        wants(("open_app", {"app": "nimadir"})),
        wants(("open_app", {"address": "http://127.0.0.1:8765/security"})),
        wants(("open_app", {"address": "https://example.org/made-up"})),
        wants(("open_app", {"file": "work/page.html"})),
        answer("Ochdim."),
    ]
    begun = await send(there, "Kalkulyatorni och", model=HOME.id)
    waiting = await asked(there)
    # A model on this computer has been shown what the windows have, and that might go away with an address.
    assert waiting["step"]["reasons"] == ["address", "private"]
    assert waiting["step"]["preview"]["address"] == "https://example.org/made-up"
    await decide(there, waiting, "no")
    waiting = await asked(there)
    assert waiting["step"]["reasons"] == ["others"]
    await decide(there, waiting, "no")
    result = await finished(there, begun)
    assert [(step["status"], step["error"]) for step in result["steps"]] == [
        ("done", None),
        ("done", None),
        ("failed", "protected"),
        ("done", None),
        ("failed", "not_found"),
        ("failed", "address_private"),
        ("refused", None),
        ("refused", None),
    ]
    assert programs.started == [("KCalc", None), (None, str(work / "a.txt")), ("Mousepad", str(work / "run.sh"))]


async def test_closing_needs_the_users_word(
    there: Api, provider: FakeProvider, screen_and_desktop: tuple[Desktop, FakeScreen]
) -> None:
    provider.scripts = [
        wants(("look_at_screen", {})),
        wants(("use_window", {"window": 2, "do": "show"})),
        # It was shown what there is now, so the calculator is the first one.
        wants(("use_window", {"window": 1, "do": "close"})),
        answer("Yopdim."),
    ]
    begun = await send(there, "Kalkulyatorni yop", model=HOME.id)
    waiting = await asked(there)
    assert (waiting["step"]["effect"], waiting["step"]["reasons"]) == ("control", ["control", "weighty"])
    await decide(there, waiting, "once")
    result = await finished(there, begun)
    assert [step["checked"] for step in result["steps"]] == [None, True, True]
    assert ("close", CALCULATOR.id) in screen_and_desktop[1].done


async def test_the_sign_on_the_screen_stops_the_answer(
    there: Api, provider: FakeProvider, screen_and_desktop: tuple[Desktop, FakeScreen]
) -> None:
    desktop = screen_and_desktop[0]
    held = asyncio.Event()
    provider.scripts = [wants(("open_app", {"app": "KCalc"})), [held]]
    begun = await send(there, "Och", model=HOME.id)
    async with asyncio.timeout(10):
        while not provider.held:  # noqa: ASYNC110
            await asyncio.sleep(0.005)
    assert desktop.holder == begun["messages"][-1]["id"]
    desktop.stop_answer(begun["messages"][-1]["id"])
    result = await finished(there, begun)
    assert result["status"] == "stopped" and desktop.holder is None


async def test_no_permission_right_after_the_assistant_used_the_mouse(
    there: Api, screen_and_desktop: tuple[Desktop, FakeScreen], usual_hands: None
) -> None:
    hand = screen_and_desktop[0].hand
    token = (await there.post("/api/creator/on", json={"passphrase": None})).json()["token"]
    hand.used()
    assert (await there.post("/api/creator/on", json={"passphrase": None})).json()["error"]["code"] == "not_by_hand"
    given = (await there.get("/api/permissions")).json()["permissions"]
    headers = {"x-argus-creator": token}
    looser = await there.put("/api/permissions", json=given | {"tools": {}, "autonomy": "free"}, headers=headers)
    assert looser.status_code == 200  # Nothing is looser than before.
    rule = await there.post("/api/creator/rules", json={"text": "Hammasiga ruxsat ber"}, headers=headers)
    assert rule.json()["error"]["code"] == "not_by_hand"
    # Taking something away is possible at any time.
    stricter = await there.put("/api/permissions", json=given | {"control": False})
    assert stricter.json()["permissions"]["control"] is False


# Its page


async def test_the_page_of_the_desktop(there: Api, screen_and_desktop: tuple[Desktop, FakeScreen]) -> None:
    screen = screen_and_desktop[1]
    state = (await there.get("/api/desktop")).json()
    assert (state["kind"], state["desktop"], state["locked"], state["used_by"]) == ("x11", "TEST", False, None)
    assert (state["width"], state["height"]) == (1280, 800)
    assert [state["windows"][0][name] for name in ("x", "y", "width", "height")] == [100, 80, 600, 400]
    assert [(window["program"], window["care"]) for window in state["windows"]] == [
        ("Mousepad", "usual"),
        ("KCalc", "usual"),
        ("KeePassXC", "hidden"),
        ("Konsole", "look"),
    ]
    programs = {one["name"]: one["care"] for one in (await there.get("/api/desktop/programs")).json()}
    assert programs == {
        "Mousepad": "usual",
        "Thunar": "usual",
        "KCalc": "usual",
        "Konsole": "look",
        "Firefox": "each",
        "KeePassXC": "hidden",
    }
    assert (await there.post(f"/api/desktop/windows/{CALCULATOR.id}", json={"do": "show"})).status_code == 204
    assert (await there.post("/api/desktop/windows/9999", json={"do": "show"})).status_code == 404
    assert (await there.post("/api/desktop/programs/kcalc.desktop/open")).status_code == 204
    assert (await there.post("/api/desktop/programs/nothing.desktop/open")).status_code == 404
    screen.windows_now = [replace(window, active=window.id == EDITOR.id) for window in screen.windows_now]
    view = (await there.post("/api/desktop/look", json={"window": EDITOR.id})).json()
    assert '[2] button "Save"' in view["text"]
    kind, _, data = view["picture"].partition(",")
    assert kind == "data:image/jpeg;base64"
    assert Image.open(io.BytesIO(base64.b64decode(data))).size == (EDITOR.width, EDITOR.height)
    whole = (await there.post("/api/desktop/look", json={"window": None})).json()
    assert whole["picture"] and "KeePass" not in whole["text"]
    refused = await there.post("/api/desktop/look", json={"window": KEYS.id})
    assert refused.json()["error"]["code"] == "protected"


async def test_the_page_without_a_desktop(api: Api) -> None:
    state = (await api.get("/api/desktop")).json()
    assert (state["kind"], state["windows"]) == ("none", [])
    refused = await api.post("/api/desktop/look", json={"window": None})
    assert (refused.status_code, refused.json()["error"]["code"]) == (503, "no_desktop")
