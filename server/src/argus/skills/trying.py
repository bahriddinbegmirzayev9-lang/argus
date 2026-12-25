"""Tests of skills, before they are used.

A program runs in the sandbox with made-up inputs, and its output has to hold certain lines. A guide is given to a
model together with a question, without any tools, and another request judges the answer. The creator sees both.
"""

import asyncio
import json
import shutil
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from ..agent.code import run_apart
from ..agent.places import is_proper
from ..chat.store import add_usage
from ..common import Connection, new_id, shorten
from ..db import Database
from ..errors import AppError, ErrorCode, ProviderError
from ..providers.base import Message, Model, Provider, Request
from ..providers.registry import Registry
from ..providers.structured import ask, receive
from ..schemas import Skill, SkillInput, SkillResult, SkillTest, SkillVersion
from . import store

SECONDS = 20
#: For one test of a guide: writing the answer, and judging it.
_PATIENCE = 150
_SHOWN = 4000

_FOLLOW = """\
You are trying out a guide before it is used. Do what the user asks, and follow the guide while you do it. You have \
no tools here. Where the guide wants you to use one, say in one line which you would use and with what, and go on as \
if it had worked. Answer in the language of the question.

<guide>
{guide}
</guide>"""
_JUDGE = """\
You check whether an answer is as it should be. Be strict: what is missing, is missing. Do not judge anything else \
about it. Give the reason in one short sentence, in the language of the expectation."""

#: Calls the function of a skill with its inputs, and writes down what it gives back.
_CALL = """

if __name__ == "__main__":
    import json as _json, sys as _sys

    _given = _json.load(_sys.stdin)
    _made = run(**_given)
    if _made is not None:
        print(_made if isinstance(_made, str) else _json.dumps(_made, ensure_ascii=False, indent=1, default=str))
"""


class _Verdict(BaseModel):
    reason: str = Field(description="What is right or what is missing, in one short sentence")
    fulfilled: bool


def whole_program(program: str) -> str:
    return program.rstrip() + "\n" + _CALL


def fitting(inputs: Sequence[SkillInput], given: dict[str, Any]) -> dict[str, Any]:
    """The inputs, if they are what the program wants. Raises `AppError` with what is wrong."""
    wrong = [f"There is no input {name!r}." for name in given if name not in {one.name for one in inputs}]
    kinds: dict[str, tuple[type, ...]] = {"text": (str,), "number": (int, float), "yes_no": (bool,), "file": (str,)}
    for one in inputs:
        value = given.get(one.name)
        if value is None:
            if one.required:
                wrong.append(f"{one.name} is missing: {one.about}")
        elif not isinstance(value, kinds[one.kind]) or (one.kind == "number" and isinstance(value, bool)):
            wrong.append(f"{one.name} has to be of the kind {one.kind}.")
    if wrong:
        raise AppError(422, ErrorCode.BAD_ARGUMENTS, " ".join(wrong))
    return {name: value for name, value in given.items() if value is not None}


class Trying:
    def __init__(self, database: Database, registry: Registry, rooms: Path) -> None:
        self._database = database
        self._registry = registry
        self._rooms = rooms

    async def test(self, skill_id: str, number: int, model_id: str | None) -> Skill:
        found = await self._database.run(lambda db: store.skill(db, skill_id))
        version = store.version_of(found, number)
        if not version.tests:
            raise AppError(422, ErrorCode.NO_TESTS, "a skill needs at least one test")
        if version.program is not None:
            results = await self.programs(version)
        else:
            provider, model = await self._registry.find(model_id)
            if version.local_only and not model.local:
                raise AppError(422, ErrorCode.LOCAL_ONLY, "only models on this computer may see this skill")
            results = [await self._guide(provider, model, version.guide, test) for test in version.tests]
        return await self._database.run(lambda db: store.tested(db, skill_id, version, results))

    async def programs(self, version: SkillVersion) -> list[SkillResult]:
        return [await self._program(version, test) for test in version.tests]

    async def _program(self, version: SkillVersion, test: SkillTest) -> SkillResult:
        began = time.monotonic()

        def result(got: str, why: str = "") -> SkillResult:
            took = round((time.monotonic() - began) * 1000)
            return SkillResult(passed=not why, got=got[:_SHOWN], why=why, model=None, took_ms=took)

        room = self._rooms / new_id()
        await asyncio.to_thread(room.mkdir, parents=True, mode=0o700)
        try:
            given = await asyncio.to_thread(_lay_out, room, version.inputs, test.given)
            ran = await run_apart(
                room, whole_program(version.program or ""), seconds=SECONDS, stdin=json.dumps(given).encode()
            )
        except AppError as error:
            if error.code is ErrorCode.NO_SANDBOX:
                raise
            return result("", error.detail)
        finally:
            await asyncio.to_thread(shutil.rmtree, room, ignore_errors=True)
        if ran.late:
            return result(ran.output, f"It took longer than {SECONDS} seconds.")
        if ran.code:
            return result(ran.output, ran.errors[-1500:] or f"It ended with code {ran.code}.")
        missing = [line for line in map(str.strip, test.expect.splitlines()) if line and line not in ran.output]
        return result(ran.output, "Not in the output: " + " | ".join(missing) if missing else "")

    async def _guide(self, provider: Provider, model: Model, guide: str, test: SkillTest) -> SkillResult:
        began = time.monotonic()
        messages = [Message("system", _FOLLOW.format(guide=guide)), Message("user", test.given)]
        try:
            async with asyncio.timeout(_PATIENCE):
                text, ended = await receive(provider, Request(model=model, messages=messages, max_output=4000))
                question = (
                    f"What was asked:\n{test.given}\n\nThe answer:\n<answer>\n{text}\n</answer>\n\n"
                    f"The answer has to fulfil this:\n{test.expect}"
                )
                verdict, used = await ask(
                    provider, model, [Message("system", _JUDGE), Message("user", question)], _Verdict, max_output=600
                )
        except TimeoutError:
            raise ProviderError(ErrorCode.TIMEOUT) from None
        took = round((time.monotonic() - began) * 1000)

        def count(db: Connection) -> None:
            for usage in (ended.usage, *used):
                add_usage(
                    db,
                    conversation_id=None,
                    provider=provider.id,
                    model=model.name,
                    purpose="skill",
                    usage=usage,
                    duration_ms=took,
                )

        await self._database.run(count)
        return SkillResult(
            passed=verdict.fulfilled,
            got=text[:_SHOWN],
            why=shorten(verdict.reason, 300),
            model=model.label,
            took_ms=took,
        )


def _lay_out(room: Path, inputs: Sequence[SkillInput], given: str) -> dict[str, Any]:
    """Puts the files of a test into the folder of a program, and returns its inputs."""
    try:
        values = json.loads(given)
    except ValueError as error:
        raise AppError(422, ErrorCode.BAD_ARGUMENTS, f"The inputs of this test are no JSON: {error}") from None
    if not isinstance(values, dict):
        raise AppError(422, ErrorCode.BAD_ARGUMENTS, "The inputs of a test are a JSON object.")
    for one in inputs:
        file = values.get(one.name)
        if one.kind != "file" or file is None:
            continue
        if (
            not isinstance(file, dict)
            or not isinstance(file.get("name"), str)
            or not isinstance(file.get("text"), str)
        ):
            raise AppError(422, ErrorCode.BAD_ARGUMENTS, f'{one.name} has to be {{"name": "a.csv", "text": "…"}}.')
        name = Path(file["name"])
        if name.name != file["name"] or not is_proper(name) or name.name == "main.py":
            raise AppError(422, ErrorCode.BAD_ARGUMENTS, f"{file['name']} is no name for a file.")
        (room / name).write_text(file["text"], "utf-8")
        values[one.name] = name.name
    return fitting(inputs, values)
