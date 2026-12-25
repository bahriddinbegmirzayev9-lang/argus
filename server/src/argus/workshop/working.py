"""How a model works on the program: what it is told about it, and the tool with which it checks its work."""

from collections.abc import Sequence

from ..agent.tools import Arguments, Prepared, Result, Tool, Work
from ..errors import AppError, ErrorCode
from ..schemas import CheckName, CodeChange, CodeCheck, ToolName
from .changes import LABEL, Workshop

#: Nothing from the internet, and nothing of the user's: the program is all that this is about.
TOOLS: frozenset[ToolName] = frozenset(
    {
        "plan",
        "calculate",
        "list_files",
        "find_files",
        "read_file",
        "write_file",
        "edit_file",
        "move_files",
        "delete_files",
        "check_code",
    }
)
#: Reading a program takes many steps.
MOST_STEPS = 120
MOST_TURNS = 80

GUIDE = f"""\
What this conversation is about
- The owner wants something changed in you: in the program that you run in. You work on a copy of it in the folder \
{LABEL}/. The program in use stays as it is until the owner has looked at your changes and installs them.
- {LABEL}/README.md and {LABEL}/docs/ARCHITECTURE.md explain how it is built. The server is Python with FastAPI, in \
{LABEL}/server/src/argus/, its tests are in {LABEL}/server/tests/. The interface is React and TypeScript with CSS \
modules, in {LABEL}/web/src/, with its tests next to the code. Every word of the interface stands in \
{LABEL}/web/src/i18n/, in en.ts, uz.ts and ru.ts: the same keys in the same order in all three.
- Look first: search for words that stand on the page, read what you are going to change, and how something similar \
is done there. Then change as little as possible, in the style of the code around it. Do not add comments about the \
change. If behaviour changes, change its tests or add one.
- Some files are fixed, because they protect the owner, hold the format of the data, or say which other programs are \
needed. A tool tells you when you meet one. If the wish cannot be fulfilled without such a file, stop and say so. \
Never build a way around a protection.
- At the end call check_code, and repair what it reports until everything passes. It also puts the form of Python \
code and the types of the API in web/src/api/ right, so do not do that by hand.
- Your last words are for someone who does not program: what will be different, where they will see it, and what you \
have left out. The change is listed below your answer, where they can look at it and install it. Never say that it \
is in use already."""

CLOSED = """\
What this conversation is about
- Here a change to the program that you run in was worked on. That is finished: it was installed or thrown away, \
and the copy is gone. You cannot change the program any more in this conversation. For another change, the owner \
begins a new one in the section "Creator" (in Uzbek "Yaratuvchi", in Russian "Создатель")."""

_NAMES: dict[CheckName, str] = {
    "style": "Style",
    "types": "Types",
    "server_tests": "Tests of the server",
    "web_tests": "Tests of the interface",
    "build": "Building the interface",
}


class Nothing(Arguments):
    pass


def check_tool(workshop: Workshop) -> Tool[Nothing]:
    async def prepare(work: Work, wanted: Nothing) -> Prepared:
        change_id = work.change_id
        if change_id is None:
            raise AppError(404, ErrorCode.UNKNOWN_TOOL, "This only works while your own program is changed.")

        async def act() -> Result:
            change = await workshop.check(change_id)
            results = change.checks or []
            fine = all(result.passed for result in results)
            return Result(_told(change, results), material=True, error=None if fine else ErrorCode.TEST_FAILED)

        return Prepared(act, "run")

    return Tool(
        name="check_code",
        effect="run",
        arguments=Nothing,
        description="""Check your changes to the program: style, types, all tests, and whether the interface can be
        built. It takes one or two minutes, so finish your changes first.""",
        about=lambda wanted: "",
        prepare=prepare,
        seconds=900,
    )


def _told(change: CodeChange, results: Sequence[CodeCheck]) -> str:
    if not change.files:
        return "Nothing has been changed yet."
    lines = [f"{file.change}: {LABEL}/{file.path} (+{file.added} −{file.removed})" for file in change.files]
    said = []
    for result in results:
        count = f" ({result.tests} passed)" if result.tests is not None else ""
        said.append(f"{_NAMES[result.name]}: {'fine' if result.passed else 'WRONG'}{count}")
        if result.output:
            said.append(result.output)
    if not results:
        said.append("Only texts have changed, so there was nothing to check.")
    elif not all(result.passed for result in results):
        said.append("Repair this, then check again. What is not listed was not checked yet.")
    return "\n".join([*said, "", "Changed so far:", *lines])
