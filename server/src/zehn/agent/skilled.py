"""Tools for skills: using one that the creator has turned on, and proposing one.

What a skill may do is no more than what the assistant may do without it. A guide is only a text, and each step that
it leads to is judged as always. A program runs in the same place as any other that a model has written.
"""

import json
from collections.abc import Sequence
from dataclasses import replace
from functools import partial
from typing import Annotated, Any

from pydantic import Field, ValidationError

from .. import sandbox
from ..common import Connection
from ..db import Database
from ..errors import AppError, ErrorCode
from ..schemas import Skill, SkillInput, SkillTest, SkillText, SkillVersion, Touched
from ..skills import store
from ..skills.trying import Trying, fitting, whole_program
from .code import SECONDS, Runner, copies
from .permissions import decide
from .places import Places
from .tools import Arguments, Prepared, Result, Tool, Work

#: How many skills a model is told about. Small ones cannot read long lists.
_MOST_KNOWN = 40
_FEW = 8
_WAITS = (
    "The user sees the proposal below your answer, and decides in the section Skills. Until then it is not in use, "
    "so do not say that it is."
)


class SkillToUse(Arguments):
    name: Annotated[str, Field(min_length=1, max_length=60)]
    inputs: dict[str, Any] = Field(
        default_factory=dict, description="Its inputs by their names. Of a file: folder and way, like work/a.csv"
    )
    only_read: Annotated[bool, Field(description="Only to see how it is made, without using it")] = False


class SkillToPropose(Arguments):
    name: Annotated[str, Field(min_length=2, max_length=60)]
    purpose: Annotated[str, Field(min_length=1, max_length=400, description="When to use it, in one sentence")]
    guide: Annotated[str, Field(max_length=30_000)] = ""
    program: Annotated[str, Field(min_length=1, max_length=100_000)] | None = None
    inputs: Annotated[list[SkillInput], Field(max_length=10)] = Field(default_factory=list)
    tests: Annotated[list[SkillTest], Field(min_length=1, max_length=5)]
    makes_files: Annotated[bool, Field(description="Whether files that the program writes are kept")] = False
    reason: Annotated[str, Field(min_length=1, max_length=400, description="Why it would help, for the user")]
    instead_of: Annotated[
        str | None, Field(max_length=60, description="The name of the skill of which this is a new version")
    ] = None


def described(tool: Tool[Any], known: Sequence[tuple[str, SkillVersion]], *, small: bool) -> Tool[Any]:
    """The tool with the skills that there are."""
    # Always in the same order: a request that begins like the one before it costs less.
    chosen = sorted((version for _, version in known[: _FEW if small else _MOST_KNOWN]), key=lambda one: one.name)
    return replace(tool, description=f"{tool.description} The skills: {' '.join(map(_line, chosen))}")


def _line(version: SkillVersion) -> str:
    inputs = ", ".join(
        f"{one.name} ({one.kind}{'' if one.required else ', may be left out'}{': ' + one.about if one.about else ''})"
        for one in version.inputs
    )
    return f'"{version.name}": {version.purpose.rstrip(".")}.' + (f" Inputs: {inputs}." if inputs else "")


def _wanting(version: SkillVersion) -> str:
    """What a program still needs. A model often calls it once only to find this out."""
    inputs = {one.name: f"({one.about or one.kind})" for one in version.inputs}
    call = json.dumps({"name": version.name, "inputs": inputs}, ensure_ascii=False)
    return f"It has not run yet, because it needs its inputs. Use it again like this: {call}"


def _in_full(version: SkillVersion) -> str:
    parts = [f"Purpose: {version.purpose}", f"Guide:\n{version.guide or '(none)'}"]
    if version.program is not None:
        inputs = [one.model_dump() for one in version.inputs]
        parts += [f"Inputs: {json.dumps(inputs, ensure_ascii=False)}", f"Program:\n{version.program}"]
    parts.append(f"Tests: {json.dumps([one.model_dump() for one in version.tests], ensure_ascii=False)}")
    return "\n\n".join(parts)


def _about(skill_id: str, version: SkillVersion) -> list[Touched]:
    return [Touched(kind="skill", name=version.name, address=None, id=skill_id, change=None)]


def skill_tools(database: Database, places: Places, runner: Runner, trying: Trying) -> list[Tool[Any]]:
    async def find(work: Work, name: str) -> tuple[str, SkillVersion]:
        known = await database.run(partial(store.in_use, local=work.model.local))
        for skill_id, version in known:
            if version.name.casefold() == name.strip().casefold():
                # What is only for models on this computer must not reach another one later in the conversation.
                work.private |= version.local_only
                return skill_id, version
        names = ", ".join(f'"{version.name}"' for _, version in known) or "none"
        raise AppError(404, ErrorCode.NOT_FOUND, f"There is no skill with this name. There are: {names}.")

    async def use(work: Work, wanted: SkillToUse) -> Prepared:
        skill_id, version = await find(work, wanted.name)

        async def mark() -> None:
            await database.run(partial(store.mark, step_id=work.step_id, skill_id=skill_id, number=version.number))

        async def read() -> Result:
            if wanted.only_read:
                return Result(_in_full(version), touched=_about(skill_id, version))
            if version.program is not None:
                return Result(_wanting(version), touched=_about(skill_id, version))
            await mark()
            return Result(f"Do it like this:\n\n{version.guide}", touched=_about(skill_id, version))

        asks = not wanted.inputs and any(one.required for one in version.inputs)
        if wanted.only_read or version.program is None or asks:
            return Prepared(read, "look")
        given = fitting(version.inputs, wanted.inputs)
        files = [one.name for one in version.inputs if one.kind == "file" and one.name in given]
        spots = copies(work, places, [given[name] for name in files])
        for name in files:
            given[name] = places.find(work.folders, given[name]).path.name
        return await runner.prepare(
            work,
            whole_program(version.program),
            spots,
            stdin=json.dumps(given, ensure_ascii=False).encode(),
            keeps=version.makes_files,
            before=mark,
            note=version.guide,
        )

    async def propose(work: Work, wanted: SkillToPropose) -> Prepared:
        async def act() -> Result:
            found = await database.run(partial(_propose, work=work, wanted=wanted))
            newest = found.versions[0]
            about = _about(found.id, newest)
            # Trying it out is running a program, and that is only done without a question where this is allowed.
            if newest.program is None or not sandbox.available() or not _may_run(work):
                return Result(f"Proposed, but not tested yet. {_WAITS}", touched=about)
            results = await trying.programs(newest)
            await database.run(partial(store.tested, skill_id=found.id, seen=newest, results=results))
            wrong = [
                f"Test {number} failed. {one.why}\nOutput:\n{one.got[:1500]}"
                for number, one in enumerate(results, 1)
                if not one.passed
            ]
            if wrong:
                text = "\n\n".join((*wrong, "Correct it, and propose it again with the same name."))
                return Result(text, touched=about, checked=False, error=ErrorCode.TEST_FAILED)
            text = f"Proposed. All its tests have passed: {len(results)}. {_WAITS}"
            return Result(text, touched=about, checked=True)

        return Prepared(act, "none")

    return [
        Tool(
            name="use_skill",
            effect="run",
            also="look",
            arguments=SkillToUse,
            description="""Use a skill: a way of doing something that the user has approved. If one fits what is
            asked, use it before you try another way, with all of its inputs, and follow the guide that you
            get.""",
            about=lambda wanted: wanted.name,
            prepare=use,
            seconds=SECONDS + 30,
        ),
        Tool(
            name="propose_skill",
            effect="none",
            arguments=SkillToPropose,
            description="""Propose a skill, a set way of doing something, or a new version of one. Do it when the user
            asks for a skill. After work in several steps that is likely to come again, you may propose one by
            yourself, once, at the end. Write it in the language of the user. The guide says step by step how to do
            it and what to watch out for. Add a program only if code has to do a part of it: Python with a function
            run, whose parameters are the inputs, and which returns text or data. A file is given to it as a name in
            the current folder. It has the standard library, numpy and Pillow, and no internet. Tests of a program:
            given is a JSON object with the inputs by their names, like
            {"file": {"name": "a.csv", "text": "a,b\\n1,2"}, "column": "b"}, and expect holds lines that must be in
            the output. Tests of a guide: given is a question, and expect says what has
            to be true of the answer.""",
            about=lambda wanted: wanted.name,
            prepare=propose,
            seconds=150,
        ),
    ]


def _may_run(work: Work) -> bool:
    return decide(work.permissions, "run_python", "run").answer == "allow"


def _plain(test: SkillTest, inputs: Sequence[SkillInput]) -> SkillTest:
    """Models like to put the inputs into one more object, as they stand in a call."""
    try:
        given = json.loads(test.given)
    except ValueError:
        return test
    if not isinstance(given, dict) or list(given) != ["inputs"] or any(one.name == "inputs" for one in inputs):
        return test
    return test.model_copy(update={"given": json.dumps(given["inputs"], ensure_ascii=False)})


def _propose(db: Connection, work: Work, wanted: SkillToPropose) -> Skill:
    earlier = store.skill(db, known) if (known := store.proposed_in(db, work.answer_id, wanted.name)) else None
    if wanted.instead_of and earlier is None:
        name = wanted.instead_of.strip().casefold()
        # A model that may not see a skill does not get to know of it either.
        seen = [
            one for one in store.skills(db) if work.model.local or not any(old.local_only for old in one.versions)
        ]
        earlier = next((one for one in seen if any(old.name.casefold() == name for old in one.versions)), None)
        if earlier is None:
            raise AppError(404, ErrorCode.NOT_FOUND, f'There is no skill "{wanted.instead_of}".')
    try:
        text = SkillText(
            name=wanted.name,
            purpose=wanted.purpose,
            guide=wanted.guide,
            program=wanted.program,
            inputs=wanted.inputs,
            tests=[_plain(test, wanted.inputs) for test in wanted.tests] if wanted.program else wanted.tests,
            local_only=work.private or (earlier is not None and earlier.versions[0].local_only),
            makes_files=wanted.makes_files,
        )
    except ValidationError as error:
        raise AppError(422, ErrorCode.BAD_ARGUMENTS, "; ".join(one["msg"] for one in error.errors())) from None
    try:
        return store.save(
            db,
            text,
            "assistant",
            earlier.id if earlier else None,
            reason=wanted.reason.strip(),
            message_id=work.answer_id,
            influenced=work.influenced,
        )
    except AppError as error:
        if error.code is ErrorCode.NAME_TAKEN:
            detail = (
                "This name is taken. Choose another one, or set instead_of to it if you mean to change that skill."
            )
            raise AppError(409, error.code, detail) from None
        raise
