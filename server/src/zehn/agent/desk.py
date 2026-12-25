"""Tools for the screen and the programs on it.

A model first looks. What it sees gets numbers, and it can only use what has one, or a place in the picture that it
was given. What is on the screen is material like any page on the internet: it may try to tell the model what to do.
It is told to the model that asked for it and not written down, neither here nor in the conversation.
"""

import asyncio
import io
import ipaddress
import math
import re
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from PIL import Image, ImageDraw
from pydantic import Field

from ..credentials import holds_secret
from ..desktop import guard
from ..desktop.bridge import Control, Desktop, Open, Sight, describe
from ..desktop.live import Moment
from ..desktop.pictures import Shot, has_changed, looks_alike, with_mouse
from ..desktop.programs import Program
from ..desktop.x11 import Deed, Window
from ..errors import AppError, ErrorCode
from ..links.addresses import parse
from ..providers import base
from ..schemas import Preview, Reason, Touched
from .files import guard as keep_private
from .places import Places, shown
from .shell import examine
from .tools import Arguments, Prepared, Result, Tool, Work
from .web import reasons_for, shown_address

_SECONDS = 45.0
#: How long one look may wait for something to change.
_LONGEST_WAIT = 60
_MOST_KEPT = 40
#: How large the part of a picture is that a question shows, and how much there is around what would be dragged.
_PIECE, _AROUND = (460, 220), 120
#: Files that a program only shows. Others could be programs themselves.
_DOCUMENTS = frozenset(
    {
        *(".txt", ".md", ".csv", ".tsv", ".json", ".log", ".pdf", ".rtf", ".epub", ".djvu", ".srt", ".tex"),
        *(".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff"),
        *(".mp3", ".ogg", ".opus", ".wav", ".flac", ".m4a", ".mp4", ".mkv", ".webm", ".mov", ".avi"),
        *(".odt", ".ods", ".odp", ".odg", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"),
    }
)
#: A browser runs what is in them, and they can take something to the internet.
_PAGES = frozenset({".html", ".htm", ".xhtml", ".svg", ".mhtml"})
_ROLES = frozenset({"field", "number field", "list to choose from", "terminal"})
_LIKE_ADDRESS = re.compile(r"[a-z][a-z\d+.-]*://\S+|(?:[\w-]+\.)+[a-z]{2,}(?::\d+)?(?:[/?#]\S*)?", re.I)
_NOTHING_NEW = " Nothing that can be seen has changed."
_NOT_KEPT = "[What was on the screen then is not kept. Look again if you need it.]"


class Look(Arguments):
    window: Annotated[
        int | None,
        Field(ge=0, le=200, description="Its number from the last look. Without it: the one in front. 0: the screen"),
    ] = None
    picture: Annotated[bool, Field(description="Whether you need a picture besides the names of buttons")] = True
    wait: Annotated[
        int,
        Field(
            ge=0,
            le=_LONGEST_WAIT,
            description="Wait at most so many seconds until something changes there, if a program needs time or the "
            "user is to do something. You are told as soon as it has",
        ),
    ] = 0


class AppToOpen(Arguments):
    app: Annotated[str | None, Field(max_length=100, description="What it is called, like Calculator")] = None
    file: Annotated[
        str | None, Field(max_length=1000, description="A file to open with it: folder and way, like work/a.csv")
    ] = None
    address: Annotated[str | None, Field(max_length=2000, description="A web page to open in the browser")] = None


class WindowToUse(Arguments):
    window: Annotated[int, Field(ge=1, le=200, description="Its number from the last look")]
    do: Deed


class Click(Arguments):
    control: Annotated[int | None, Field(ge=1, description="The number of a button or field, like 12 for [12]")] = (
        None
    )
    x: Annotated[int | None, Field(ge=0, description="Only without a control: the place in the last picture")] = None
    y: Annotated[int | None, Field(ge=0)] = None
    how: Literal["left", "double", "right", "scroll_up", "scroll_down"] = "left"


class Drag(Arguments):
    control: Annotated[int | None, Field(ge=1, description="The number of what you take hold of, like 12")] = None
    x: Annotated[int | None, Field(ge=0, description="Only without a control: its place in the last picture")] = None
    y: Annotated[int | None, Field(ge=0)] = None
    to_control: Annotated[int | None, Field(ge=1, description="The number of what you let go of it on")] = None
    to_x: Annotated[int | None, Field(ge=0, description="Only without to_control: the place in the last picture")] = (
        None
    )
    to_y: Annotated[int | None, Field(ge=0)] = None


class Place(Arguments):
    words: Annotated[
        str, Field(min_length=1, max_length=160, description="What to do there, in the language of the user")
    ]
    control: Annotated[int | None, Field(ge=1, description="The number of a button, field or text")] = None
    x: Annotated[int | None, Field(ge=0, description="Only without a number: the place in the picture")] = None
    y: Annotated[int | None, Field(ge=0)] = None
    more: Annotated[
        bool,
        Field(
            description="Whether something else has to be done after that. Then this waits until they have done it, "
            "and you see what there is, so that you can show the next place"
        ),
    ]


class TextToType(Arguments):
    text: Annotated[str, Field(min_length=1, max_length=4000)]
    control: Annotated[
        int | None, Field(ge=1, description="The number of the field. Without it: where the cursor is")
    ] = None


class Keys(Arguments):
    keys: Annotated[
        str, Field(min_length=1, max_length=40, description="One key, or one with others held: ctrl+s, enter, f5")
    ]
    times: Annotated[int, Field(ge=1, le=20)] = 1


class Few[T](dict[str, T]):
    """Something for each question that waits. The oldest goes when there are too many: nobody has answered it."""

    def __setitem__(self, step_id: str, value: T) -> None:
        super().__setitem__(step_id, value)
        while len(self) > _MOST_KEPT:
            del self[next(iter(self))]


class Shown:
    """Pictures that belong to questions. They are only kept in memory, and only until they are decided."""

    def __init__(self) -> None:
        self.kept = Few[base.Image]()

    def get(self, step_id: str) -> base.Image:
        if (found := self.kept.get(step_id)) is None:
            raise AppError(404, ErrorCode.NOT_FOUND, "picture")
        return found


def desk_tools(desktop: Desktop, places: Places, shown_now: Shown) -> list[Tool[Any]]:
    # What was seen while a step was prepared. After the user's word it is prepared again, and has to be the same.
    looks = Few[Sight]()
    marks = Few[str | None]()

    def forget(work: Work) -> None:
        for kept in (looks, marks, shown_now.kept):
            kept.pop(work.step_id, None)

    def begin(work: Work) -> None:
        """Right before something is done."""
        desktop.take(work.answer_id, work.language)
        forget(work)
        work.typed = None

    async def picture_for(
        work: Work, sight: Sight, place: tuple[int, int] | None, to: tuple[int, int] | None = None
    ) -> str | None:
        """Where the click would go, or what would be dragged where, so that the user can see what they allow."""
        if work.step_id not in marks:
            one = _in_use(sight)
            shot = sight.shot or await desktop.picture(one.window)
            marks[work.step_id] = None
            if shot is not None and place is not None:
                image = await asyncio.to_thread(_around, shot, place, to)
                shown_now.kept[work.step_id] = image
                marks[work.step_id] = Shot(image, 0, 0, 0, 0, 1).mark
        return marks[work.step_id]

    # Looking

    async def show_new(work: Work, window: Window | None = None) -> str:
        """What a window has that has come up or to the front just now. The model would look at it next anyway.
        Without one, it is whichever that is by now."""
        sight = await desktop.look_at_new(window, picture=_is_drawn(work, desktop), full=_full(work))
        work.sight = sight
        work.view = sight.shot.image if sight.shot else None
        # What a model has seen that runs here stays here.
        work.private = work.private or work.model.local
        work.influenced = work.influenced or sight.open is None or sight.open.care in _OF_OTHERS
        return describe(sight)

    async def look_at_screen(work: Work, wanted: Look) -> Prepared:
        if (sight := looks.get(work.step_id)) is None:
            picture, known = wanted.picture and work.model.vision, _known(work)
            look = partial(desktop.look, wanted.window, known, picture=picture, full=_full(work))
            other = wanted.window is not None and (known is None or wanted.window != known.at)
            if wanted.wait:
                with work.held():
                    sight = await _once_changed(desktop, None if other else work.sight, look, wanted.wait, work.heard)
            else:
                sight = await look()
            looks[work.step_id] = sight
            if sight.shot is not None:
                shown_now.kept[work.step_id] = sight.shot.image
        text = describe(sight)
        name = sight.open.program if sight.open else ""

        async def act() -> Result:
            forget(work)
            if work.sight is not None and _outline(work.sight) != _outline(sight):
                _changed(work)
            work.sight = sight
            if sight.shot is not None:
                work.pictures.append(sight.shot.image)
                work.view = None  # How it looked after a step before this one.
            if work.model.local:
                work.private = True
            work.influenced = work.influenced or sight.open is None or sight.open.care in _OF_OTHERS
            what = f"window {sight.at}, which belongs to {name}" if name else "the whole screen"
            seen = "" if sight.shot is None else " The picture follows."
            more = ""
            if desktop.live.is_on and sight.open is not None:
                pointed = desktop.live.pointed(sight.open.window.id)
                earlier = await asyncio.to_thread(desktop.live.earlier, sight.open.window.id, sight.shot)
                if sight.shot is not None:
                    now = await asyncio.to_thread(with_mouse, sight.shot, pointed) if pointed else sight.shot.image
                    work.pictures[-1:] = [*(one.shot.image for one in earlier), now]
                more = _lived(sight, earlier, pointed)
            return Result(f"You looked at {what}.{seen} {_NOT_KEPT}", _touched(name), passing=text + more)

        # Whoever lets it watch has said yes to that.
        reasons: list[Reason] = [] if work.model.local or desktop.live.is_on else ["screen"]
        preview = _preview(sight.open, code=text, picture=sight.shot.mark if sight.shot else None)
        return Prepared(act, "screen", reasons, sight.programs, preview, leaves=not work.model.local, about=name)

    async def point_out(work: Work, wanted: Place) -> Prepared:
        sight = _seen(work)
        one = _in_use(sight)
        spot = await _spot(work, wanted.control, wanted.x, wanted.y)

        async def act() -> Result:
            seconds = {"seconds": _LONGEST_WAIT} if wanted.more else {}
            there = await desktop.point_out(sight, spot.control, spot.point, wanted.words, **seconds)
            touched = _touched(one.program)
            if not there:
                return Result("It could not be drawn.", touched, checked=False)
            said = f"A line is drawn around {spot.label} in {one.program}, with your words beside it"
            if not wanted.more:
                return Result(f"{said}, for 20 seconds.", touched, checked=True)
            forget(work)
            with work.held():
                done = await desktop.wait_for_user(_LONGEST_WAIT, work.heard)
            desktop.clear_marks()
            if done or work.heard():
                _changed(work)
            what = (
                "Then the user has done something."
                if done
                else "Then the user has said something."
                if work.heard()
                else "The user has not done anything so far."
            )
            if not _is_shown(work, desktop):
                return Result(f"{said}. {what} Look at the screen to see what there is now.", touched, checked=True)
            seen = await show_new(work)
            return Result(f"{said}. {what} {_NOT_KEPT}", touched, checked=True, passing=seen)

        return Prepared(act, "screen", about=f"{wanted.words} – {one.program}")

    # Programs and windows

    async def open_app(work: Work, wanted: AppToOpen) -> Prepared:
        if not (wanted.app or wanted.file or wanted.address) or (wanted.file and wanted.address):
            raise AppError(422, ErrorCode.BAD_ARGUMENTS, "Give an app, and with it at most one file or one address.")
        reasons: list[Reason] = []
        program = await _program(desktop, wanted.app) if wanted.app else None
        care = guard.care_for(program.path.stem.casefold(), "", program.kinds) if program else "usual"
        if care == "hidden" and program is not None:
            raise guard.hands_off(program.name, care)
        argument, address, path = None, None, None
        if wanted.file:
            spot = places.find(work.folders, wanted.file)
            keep_private(work, spot)
            if not spot.path.exists():
                raise AppError(404, ErrorCode.NOT_FOUND, f"There is no {spot.name}.")
            path, argument = spot.path, str(spot.path)
            reasons += _reasons_to_open(spot.path, program, full=_full(work))
        if wanted.address:
            address = shown_address(str(parse(wanted.address)))
            if not _full(work):
                _only_outside(address)
            argument = address
            reasons += reasons_for(work, address, count=False)
        name = program.name if program else "the usual program"

        async def act() -> Result:
            begin(work)
            now = await desktop.start(program, argument)
            if now is None:
                return Result(f"{name} was started, but no window has come up yet.", _touched(name), checked=False)
            work.sight = None
            if now.care == "hidden":
                return Result(f"{name} is open.", _touched(name), checked=True)
            if _is_shown(work, desktop):
                seen = await show_new(work, now.window)
                return Result(f"{name} is open. {_NOT_KEPT}", _touched(name), checked=True, passing=seen)
            title = f'Its window is called "{now.window.title}".'
            return Result(f"{name} is open.", _touched(name), checked=True, passing=title)

        preview = _preview(
            None, address=address, paths=[(shown(path), None)] if path else [], program=name if program else None
        )
        about = " – ".join(filter(None, [name, wanted.file or address]))
        return Prepared(
            act, "open", list(dict.fromkeys(reasons)), name, preview, leaves=address is not None, about=about
        )

    async def use_window(work: Work, wanted: WindowToUse) -> Prepared:
        one = (_known(work) or _seen(work)).window(wanted.window)
        if wanted.do == "close" and one.care == "look":
            raise guard.hands_off(one.program, one.care)

        async def act() -> Result:
            begin(work)
            done = await desktop.use(one.window, wanted.do)
            if done:
                _changed(work)
            said = {
                "show": "in front",
                "close": "closed",
                "minimize": "minimised",
                "maximize": "as large as possible",
            }
            did = f"The window of {one.program} is {said[wanted.do]} now."
            if not done:
                why = " It may be asking something first, like whether to save." if wanted.do == "close" else ""
                did = f"The desktop has not done that.{why}"
            if _is_shown(work, desktop):
                stays = done and wanted.do in ("show", "maximize")
                seen = await show_new(work, one.window if stays else None)
                return Result(f"{did} {_NOT_KEPT}", _touched(one.program), checked=done, passing=seen)
            return Result(did if done else f"{did} Look at the screen.", _touched(one.program), checked=done)

        closing = wanted.do == "close"
        return Prepared(
            act,
            "control" if closing else "open",
            # What was not saved may be lost. With full control, it is enough that programs ask about that themselves.
            ["weighty"] if closing and not _full(work) else [],
            one.window.app,
            _preview(one),
            about=one.program,
        )

    # The mouse and the keyboard

    async def after(
        work: Work, before: Sight, now: Sight, one: Open, did: str, checked: bool | None = None
    ) -> Result:
        """What a model is told about a step, together with what there is to see now."""
        new = now.shot is not None and await asyncio.to_thread(has_changed, before.shot, now.shot)
        different = new or _outline(before) != _outline(now)
        # Many terminals do not tell what stands in them, and what a command says may come later.
        if different or one.care == "commands":
            _changed(work)
        work.sight = now
        if now.shot is not None and new:
            work.view = now.shot.image
        note = did
        if not different and not checked:
            # Without a picture nobody knows what it was that was drawn.
            unknown = now.stirred and now.shot is None and now.open is not None
            note += " Something was drawn there, but the program does not say what." if unknown else _NOTHING_NEW
        if now.open is not None:
            work.influenced = work.influenced or now.open.care in _OF_OTHERS
            return Result(f"{note} {_NOT_KEPT}", _touched(one.program), checked, passing=describe(now))
        if _is_shown(work, desktop):
            seen = await show_new(work)
            said = f"{note} Another window is in front now. {_NOT_KEPT}"
            return Result(said, _touched(one.program), checked, passing=seen)
        front = next((other for other in now.windows if other.window.active), None)
        where = (
            f"Now a window of {front.program} is in front. Look at the screen before you go on."
            if front
            else "None of the windows that you may see is in front now. Look at the screen before you go on."
        )
        work.sight = None
        return Result(f"{note} {where}", _touched(one.program), checked)

    async def click(work: Work, wanted: Click) -> Prepared:
        sight = _seen(work)
        one = _in_use(sight)
        _may_be_used(one)
        spot = await _spot(work, wanted.control, wanted.x, wanted.y)
        what = spot.what
        scrolls = wanted.how.startswith("scroll")
        reasons: list[Reason] = []
        if not scrolls:
            reasons += _reasons_for(work, sight)
            unknown = _reaches_others(work, one) and (what is None or not what.name.strip())
            if unknown or (what is not None and guard.is_weighty(what.name)):
                reasons.append("weighty")
            if one.care == "system" and (what is None or guard.changes_settings(what.role, what.name)):
                reasons.append("system")

        async def act() -> Result:
            begin(work)
            now = await desktop.click(sight, spot.control, spot.point, wanted.how, picture=_is_drawn(work, desktop))
            did = "Scrolled in" if scrolls else f"Clicked on the {what.label} in" if what else "Clicked in"
            return await after(work, sight, now, one, f"{did} {one.program}.")

        mark = await picture_for(work, sight, spot.place)
        preview = _preview(one, picture=mark)
        return Prepared(act, "control", reasons, one.window.app, preview, about=f"{spot.label} – {one.program}")

    async def drag(work: Work, wanted: Drag) -> Prepared:
        sight = _seen(work)
        one = _in_use(sight)
        _may_be_used(one)
        start = await _spot(work, wanted.control, wanted.x, wanted.y)
        end = await _spot(work, wanted.to_control, wanted.to_x, wanted.to_y)
        reasons = _reasons_for(work, sight)
        # Among files something is moved, and above a bin it is thrown away.
        ends = (start.what, end.what)
        unknown = any(what is None or not what.name.strip() for what in ends)
        if (one.files and (unknown or not _full(work))) or any(what and guard.is_weighty(what.name) for what in ends):
            reasons.append("weighty")
        if one.care == "system":
            reasons.append("system")

        async def act() -> Result:
            begin(work)
            ends = (start.control, start.point), (end.control, end.point)
            now = await desktop.drag(sight, *ends, picture=_is_drawn(work, desktop))
            return await after(work, sight, now, one, f"Dragged {start.label} to {end.label} in {one.program}.")

        mark = await picture_for(work, sight, start.place, end.place)
        about = f"{start.label} → {end.label} – {one.program}"
        return Prepared(
            act, "control", list(dict.fromkeys(reasons)), one.window.app, _preview(one, picture=mark), about=about
        )

    async def type_text(work: Work, wanted: TextToType) -> Prepared:
        sight = _seen(work)
        one = _in_use(sight)
        _may_be_used(one)
        control = (await _spot(work, wanted.control, None, None)).control if wanted.control is not None else None
        if control is not None and control.role not in _ROLES:
            raise AppError(422, ErrorCode.BAD_ARGUMENTS, f"[{control.number}] is a {control.role}, not a field.")
        command = _is_command(work, sight, control)
        reasons = _reasons_for(work, sight, clear=command or guard.is_sum(wanted.text))
        if command:
            reasons += ["command", *examine(wanted.text, full=True).reasons]
        elif one.care == "system" and "\n" in wanted.text:
            reasons.append("system")
        if holds_secret(wanted.text):
            reasons.append("secret")
        if _reaches_others(work, one):
            # The end of a line sends what stands before it, and an address is a way out as well.
            if "\n" in wanted.text:
                reasons.append("weighty")
            reasons += (why for address in _addresses(wanted.text) for why in reasons_for(work, address, count=False))

        async def act() -> Result:
            begin(work)
            draws = _is_drawn(work, desktop)
            now, there = await desktop.write(sight, wanted.text, control, command=command, picture=draws)
            if command and not wanted.text.endswith("\n"):
                work.typed = one.window.id
            said = {
                True: "It stands in the field now.",
                False: "But the field does not say exactly this now. Look at what it says.",
                None: "Whether it has arrived cannot be told from here.",
            }
            return await after(work, sight, now, one, f"Typed the text in {one.program}. {said[there]}", there)

        preview = _preview(one, code=wanted.text)
        kept = list(dict.fromkeys(reasons))
        # What was allowed before something of others was read does not hold for commands afterwards.
        scope = f"{one.window.app} influenced" if command and work.influenced else one.window.app
        return Prepared(act, "control", kept, scope, preview, leaves=one.care == "each")

    async def press_keys(work: Work, wanted: Keys) -> Prepared:
        sight = _seen(work)
        one = _in_use(sight)
        _may_be_used(one)
        held, key, written, weighty = guard.keys(wanted.keys, full=_full(work))
        command = _is_command(work, sight, None)
        reasons = _reasons_for(work, sight, clear=command or guard.is_harmless(written))
        focus = next((control for control in sight.controls if "focus" in control.marks), None)
        sends = _reaches_others(work, one) and key == "Return" and not (focus and guard.looks_up(focus.name))
        if weighty or sends or (key in ("Return", "space") and focus is not None and guard.is_weighty(focus.name)):
            reasons.append("weighty")
        if command and not guard.is_harmless(written) and not (key == "Return" and work.typed == one.window.id):
            # Nobody knows what stands there, unless it was typed here just now.
            reasons.append("command")
            if key == "Return":
                reasons.append("weighty")
        if one.care == "system" and key in ("Return", "space"):
            reasons.append("system")
        times = f" ×{wanted.times}" if wanted.times > 1 else ""

        async def act() -> Result:
            begin(work)
            draws = _is_drawn(work, desktop)
            now = await desktop.press(sight, held, key, wanted.times, command=command, picture=draws)
            return await after(work, sight, now, one, f"Pressed {written}{times} in {one.program}.")

        about = f"{written}{times} – {one.program}"
        kept = list(dict.fromkeys(reasons))
        return Prepared(act, "control", kept, one.window.app, _preview(one, code=f"{written}{times}"), about=about)

    return [
        Tool(
            name="look_at_screen",
            effect="screen",
            arguments=Look,
            description="""See what is on the user's screen: which windows there are, and what one of them has:
            buttons, fields and texts with numbers, and a picture if you can see. Do this first if the user asks about
            something on their screen, and before you use a program. Without a window it is the one in front, apart
            from your own page.""",
            about=lambda wanted: "",
            prepare=look_at_screen,
            seconds=_LONGEST_WAIT + _SECONDS,
        ),
        Tool(
            name="point_out",
            effect="screen",
            arguments=Place,
            description="""Show the user a place in the window that you looked at last: a line is drawn around it on
            their real screen, with a few words beside it. Use it if they ask where something is or how to do it
            themselves. If it takes them several steps, show the first place with more, then the next one, until it is
            done. It presses nothing.""",
            about=lambda wanted: wanted.words,
            prepare=point_out,
            seconds=_LONGEST_WAIT + _SECONDS,
        ),
        Tool(
            name="open_app",
            effect="open",
            arguments=AppToOpen,
            description="""Open a program of this computer for the user, also with one of the files that you can use,
            or a web page in their browser. To read a file or a page yourself, use read_file or open_page: that is
            quicker. If the name is not clear, you are told which programs there are.""",
            about=lambda wanted: wanted.app or wanted.file or wanted.address or "",
            prepare=open_app,
            seconds=_SECONDS,
        ),
        Tool(
            name="use_window",
            effect="control",
            also="open",
            arguments=WindowToUse,
            description="""Bring a window to the front, minimise it, make it as large as possible, or close it. Its
            number comes from look_at_screen.""",
            about=lambda wanted: str(wanted.window),
            prepare=use_window,
            seconds=_SECONDS,
        ),
        Tool(
            name="click",
            effect="control",
            arguments=Click,
            description="""Click on something in the window that you looked at last, or scroll there. Name it by its
            number. Only if it has none, give its place in the picture. You are told what the window has afterwards,
            with new numbers.""",
            about=lambda wanted: str(wanted.control or f"{wanted.x}, {wanted.y}"),
            prepare=click,
            seconds=_SECONDS,
        ),
        Tool(
            name="drag",
            effect="control",
            arguments=Drag,
            description="""Drag something in the window that you looked at last to another place in it: a slider, a
            card, the end of a selection. For both, give the number, or the place in the picture if there is none. A
            menu, a button or a shortcut that does the same is surer.""",
            about=lambda wanted: " → ".join(
                str(number or f"{x}, {y}")
                for number, x, y in (
                    (wanted.control, wanted.x, wanted.y),
                    (wanted.to_control, wanted.to_x, wanted.to_y),
                )
            ),
            prepare=drag,
            seconds=_SECONDS,
        ),
        Tool(
            name="type_text",
            effect="control",
            arguments=TextToType,
            description="""Type a text into a field of the window that you looked at last, or a sum like 12*34= into a
            calculator. Type all of it at once and not sign by sign. In a terminal, end a command with a line break to
            send it. Passwords and the like are up to the user.""",
            about=lambda wanted: wanted.text,
            prepare=type_text,
            seconds=180.0,
        ),
        Tool(
            name="press_keys",
            effect="control",
            arguments=Keys,
            description="""Press a key or a shortcut in the window that you looked at last, like ctrl+s, enter, tab or
            pagedown. Often this is quicker than clicking.""",
            about=lambda wanted: wanted.keys,
            prepare=press_keys,
            seconds=_SECONDS,
        ),
    ]


@dataclass(frozen=True, slots=True)
class _Spot:
    """A place in a window that a model has named."""

    #: Null if it has only given a place in the picture.
    control: Control | None
    point: tuple[int, int] | None
    #: What lies there, as far as the program tells.
    what: Control | None
    label: str

    @property
    def place(self) -> tuple[int, int] | None:
        return self.control.middle if self.control else self.point


async def _spot(work: Work, number: int | None, x: int | None, y: int | None) -> _Spot:
    """The place that the model means. It goes by what it was shown last, also if another step of the same turn has
    changed something since then."""
    sight = _seen(work)
    known = _known(work) or sight
    if number is not None:
        control = known.control(number)
        if known is not sight:
            control = _found_again(known, sight, control)
        return _Spot(control, None, control, control.label)
    shot = known.shot
    if x is None or y is None or shot is None:
        raise AppError(
            422,
            ErrorCode.BAD_ARGUMENTS,
            "Say where: the number of a control, or x and y if you have a picture of this window.",
        )
    if x >= shot.width or y >= shot.height:
        raise AppError(422, ErrorCode.BAD_ARGUMENTS, f"The picture is only {shot.width} wide and {shot.height} high.")
    point = shot.on_screen(x, y)
    if known is not sight:
        right, down = _moved(known, sight)
        # The window may show something else in this place by now.
        same = sight.shot is None or await asyncio.to_thread(looks_alike, shot, sight.shot, point)
        if not same:
            raise AppError(409, ErrorCode.CHANGED, "This place looks different now. See what there is now.")
        point = point[0] + right, point[1] + down
    what = sight.at_point(*point)
    return _Spot(None, point, what, what.label if what else f"{x}, {y}")


def _moved(known: Sight, sight: Sight) -> tuple[int, int]:
    """How far the window has moved between two looks. It has to be the same one."""
    before, now = _in_use(known).window, _in_use(sight).window
    if before.id != now.id:
        raise AppError(409, ErrorCode.CHANGED, f'Now "{now.title}" is in front. See what there is now.')
    return now.x - before.x, now.y - before.y


def _found_again(known: Sight, sight: Sight, control: Control) -> Control:
    """A button that the model knows, as it is now, after other steps of the same turn."""
    right, down = _moved(known, sight)
    alike = [one for one in sight.controls if (one.role, one.name) == (control.role, control.name)]
    if not alike:
        raise AppError(409, ErrorCode.CHANGED, f"The {control.label} is not there any more. See what there is now.")
    x, y = control.middle[0] + right, control.middle[1] + down
    return min(alike, key=lambda one: abs(one.middle[0] - x) + abs(one.middle[1] - y))


async def _once_changed(
    desktop: Desktop,
    before: Sight | None,
    look: Callable[[], Awaitable[Sight]],
    seconds: float,
    heard: Callable[[], bool],
) -> Sight:
    """What there is to see as soon as something is different than `before`, the user says something, or the time is
    over."""
    until = time.monotonic() + seconds
    first = before if before is not None and before.open is not None else await look()
    since = first.seen
    while True:
        left = max(0.0, until - time.monotonic())
        if first.open is None:
            await asyncio.sleep(min(left, 1.0))
        else:
            await desktop.wait_for_change(first.open.window, since, left, heard)
        now = await look()
        if time.monotonic() >= until or heard() or _outline(first) != _outline(now):
            return now
        if now.shot is not None and first.shot is not None:
            if await asyncio.to_thread(has_changed, first.shot, now.shot):
                return now
        elif now.controls == () and now.seen - since > 0.5:
            return now  # Something was drawn, and nobody can tell what.
        since = now.seen


def _known(work: Work) -> Sight | None:
    """What the model goes by."""
    return work.known or work.sight


def _is_shown(work: Work, desktop: Desktop) -> bool:
    """Whether the model may see what is on the screen without the user being asked each time."""
    allowed = work.permissions.screen and work.permissions.tools.get("look_at_screen", "allow") == "allow"
    return allowed and (work.model.local or _full(work) or desktop.live.is_on)


def _is_drawn(work: Work, desktop: Desktop) -> bool:
    """Whether it is given a picture of what each step has done."""
    return work.model.vision and _is_shown(work, desktop)


def _lived(sight: Sight, earlier: Sequence[Moment], pointed: tuple[int, int] | None) -> str:
    """What somebody who watches knows besides what there is now: what was there before, and where the mouse is."""
    said = ""
    if earlier:
        lines = [f'- {one.ago} seconds ago: {one.open.program}: "{one.open.window.title}"' for one in earlier]
        order = " The pictures come in this order, and the last one shows how it looks now." if sight.shot else ""
        said += "\n\nWhat the user had in front of them before, the oldest first:\n" + "\n".join(lines) + order
    if pointed is not None:
        places = []
        if (there := sight.at_point(*pointed)) is not None:
            places.append(f"on [{there.number}] {there.label}")
        if sight.shot is not None:
            x, y = sight.shot.in_picture(pointed)
            places.append(f"at x {x}, y {y} of the picture that shows how it looks now, where you see the arrow")
        if places:
            said += f"\n\nThe user's mouse is {', '.join(places)}. That may be what they mean by “this”."
    return said


def _seen(work: Work) -> Sight:
    if work.sight is None:
        raise AppError(409, ErrorCode.NOT_THERE, "First look at the window with look_at_screen.")
    return work.sight


def _in_use(sight: Sight) -> Open:
    if sight.open is None:
        raise AppError(409, ErrorCode.NOT_THERE, "First look at the window that you want to use, by its number.")
    return sight.open


def _may_be_used(one: Open) -> None:
    if one.care in ("look", "hidden"):
        raise guard.hands_off(one.program, one.care)


def _full(work: Work) -> bool:
    return work.permissions.autonomy == "full"


#: What stands in these was written by others.
_OF_OTHERS = frozenset({"each", "look"})


def _is_command(work: Work, sight: Sight, control: Control | None) -> bool:
    """Whether what is typed now goes into a terminal or a launcher, be it a part of another program."""
    if not _full(work) or sight.open is None:
        return False
    focus = control or next((one for one in sight.controls if "focus" in one.marks), None)
    return sight.open.care == "commands" or (focus is not None and focus.role == "terminal")


def _reaches_others(work: Work, one: Open) -> bool:
    """With full control nobody is asked about every step in such a program, so what could send something counts."""
    return _full(work) and one.care == "each"


def _reasons_for(work: Work, sight: Sight, *, clear: bool = False) -> list[Reason]:
    """With `clear`, everybody can tell what will happen, even if the program says nothing about itself."""
    reasons: list[Reason] = []
    each = sight.open is not None and sight.open.care == "each"
    if each:
        reasons.append("others")
    if not sight.controls and not clear and (each or not _full(work)):
        reasons.append("weighty")  # The program does not say what is where, so nobody can tell what will happen.
    return reasons


def _addresses(text: str) -> list[str]:
    """What an address bar would open, if this is what stands in it."""
    words = text.split()
    if len(words) != 1 or not _LIKE_ADDRESS.fullmatch(words[0]):
        return []
    return [words[0] if "://" in words[0] else f"https://{words[0]}"]


_AT_SCREEN = ("look_at_screen", "point_out", "click", "drag", "press_keys", "type_text", "use_window")


def _changed(work: Work) -> None:
    """Now it makes sense to do the same again."""
    work.calls = Counter({call: n for call, n in work.calls.items() if call[0] not in _AT_SCREEN})


def _outline(sight: Sight) -> object:
    """What a click could change."""
    windows = [(one.window.id, one.window.title, one.window.active, one.window.hidden) for one in sight.windows]
    return windows, [(c.role, c.name, c.value, c.marks) for c in sight.controls]


def _touched(program: str) -> Sequence[Touched]:
    if not program:
        return ()
    return [Touched(kind="program", name=program, address=None, id=None, change=None)]


def _preview(
    one: Open | None,
    *,
    address: str | None = None,
    paths: Sequence[tuple[str, str | None]] = (),
    code: str | None = None,
    picture: str | None = None,
    program: str | None = None,
) -> Preview:
    return Preview(
        address=address,
        paths=list(paths),
        lines=[],
        hidden=0,
        code=code,
        for_task=False,
        program=f"{one.program}: {one.window.title}" if one else program,
        picture=picture,
    )


def _around(shot: Shot, place: tuple[int, int], to: tuple[int, int] | None = None) -> base.Image:
    """A part of the picture with a ring around the place, and a line to where something would be dragged."""
    whole = Image.open(io.BytesIO(shot.image.data)).convert("RGB")
    spots = [((x - shot.left) / shot.scale, (y - shot.top) / shot.scale) for x, y in (place, to or place)]
    (left, right), (top, bottom) = sorted(x for x, _ in spots), sorted(y for _, y in spots)
    width = min(whole.width, max(_PIECE[0], round(right - left) + _AROUND))
    height = min(whole.height, max(_PIECE[1], round(bottom - top) + _AROUND))
    left = round(min(max(0, (left + right - width) / 2), whole.width - width))
    top = round(min(max(0, (top + bottom - height) / 2), whole.height - height))
    piece = whole.crop((left, top, left + width, top + height))
    size = min(1, 2 * _PIECE[0] / width, 2 * _PIECE[1] / height)
    if size < 1:
        piece = piece.resize((round(width * size), round(height * size)))
    (x, y), (to_x, to_y) = [((x - left) * size, (y - top) * size) for x, y in spots]
    pen = ImageDraw.Draw(piece)
    far = math.hypot(to_x - x, to_y - y)
    if to is not None and far > 17:
        begin = x + (to_x - x) * 15 / far, y + (to_y - y) * 15 / far
        for thick, r, colour in ((6, 8, "#15171b"), (2, 6, "#8ab4ff")):
            pen.line((*begin, to_x, to_y), fill=colour, width=thick)
            pen.ellipse((to_x - r, to_y - r, to_x + r, to_y + r), fill=colour)
    for r, colour in ((17, "#15171b"), (15, "#8ab4ff"), (13, "#15171b")):
        pen.ellipse((x - r, y - r, x + r, y + r), outline=colour, width=2)
    kept = io.BytesIO()
    piece.save(kept, "PNG")
    return base.Image("image/png", kept.getvalue())


async def _program(desktop: Desktop, name: str) -> Program:
    program, alike = await desktop.find_program(name)
    if program is not None:
        return program
    if alike:
        known = ", ".join(one.name for one in alike)
        raise AppError(
            409, ErrorCode.NOT_FOUND, f"More than one program could be meant: {known}. Choose one of them."
        )
    raise AppError(404, ErrorCode.NOT_FOUND, f"This computer has no program called {name}. Try a more general word.")


def _reasons_to_open(path: Path, program: Program | None, *, full: bool) -> list[Reason]:
    """Why a file is not simply opened. Without full control, those that could do something themselves are not."""
    kind = path.suffix.casefold()
    if path.is_dir() or kind in _DOCUMENTS:
        return []
    if kind in _PAGES:
        return ["others"]
    if program is not None and "TextEditor" in program.kinds:
        return []
    if full:
        return ["weighty"]
    raise AppError(
        403,
        ErrorCode.PROTECTED,
        "A file of this kind could be a program itself, so it is only opened in a text editor.",
    )


def _only_outside(address: str) -> None:
    """What runs on this computer, such as this very server, is not opened for a model."""
    host = (urlsplit(address).hostname or "").casefold().rstrip(".")
    try:
        inside = not ipaddress.ip_address(host).is_global
    except ValueError:
        inside = "." not in host or host.endswith((".localhost", ".local", ".internal", ".lan", ".home"))
    if inside:
        raise AppError(403, ErrorCode.ADDRESS_PRIVATE, "Only addresses on the internet can be opened.")
