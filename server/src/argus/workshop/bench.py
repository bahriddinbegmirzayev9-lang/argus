"""Checks a copy of the program: its style, its types, all of its tests, and whether the interface can be built.

A model has written what is run here. So the copy stands in a sandbox in the place of the project. It sees the tools
that it needs, and neither the user's files, nor the key, nor the internet.
"""

import asyncio
import json
import logging
import re
import shutil
import sys
import time
from collections.abc import Callable, Collection, Coroutine, Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from .. import sandbox
from ..schemas import CheckName, CodeCheck, CodeNeed
from .tree import BUILT, digest_of

log = logging.getLogger(__name__)

_PATIENCE = 420.0
#: The library always leaves 2 GB of a disk free, so its tests need more than that. They use very little of it.
_TEMPORARY = 6 * 1024**3
#: How much of what a program says about its trouble is kept.
_MOST = 6000
_PARTS = 8
_COLORS = re.compile(r"\x1b\[[0-9;]*m")
_API = "web/src/api/openapi.json"
_API_TYPES = "web/src/api/schema.ts"
#: Programs write these anew before each check.
WRITTEN = frozenset({_API, _API_TYPES})

type Told = Callable[[CodeCheck], None]


@dataclass(frozen=True, slots=True)
class _Outcome:
    fine: bool
    text: str
    seconds: float
    tests: int | None = None


class Bench:
    def __init__(self, project: Path) -> None:
        self._project = project

    # What it needs

    @cached_property
    def _node(self) -> Path | None:
        found = shutil.which("node")
        if found is None:
            versions = Path.home().glob(".nvm/versions/node/*/bin/node")
            found = max(map(str, versions), default=None, key=lambda path: [int(n) for n in re.findall(r"\d+", path)])
        return Path(found).resolve() if found else None

    @cached_property
    def _type_writer(self) -> Path | None:
        """The program that writes the types of the API for the interface. `npm run api` has fetched it."""
        found = Path.home().glob(".npm/_npx/*/node_modules/openapi-typescript/bin/cli.js")
        return max(found, default=None, key=lambda path: path.stat().st_mtime)

    def missing(self) -> list[CodeNeed]:
        """Without these, nothing could be checked, and so nothing may be changed."""
        tools = Path(sys.prefix) / "bin"
        needs: dict[CodeNeed, bool] = {
            "sandbox": sandbox.available(),
            "python_tools": all((tools / name).is_file() for name in ("ruff", "mypy", "pytest")),
            "node": self._node is not None,
            "node_modules": (self._project / "web/node_modules/vite").is_dir(),
        }
        return [need for need, there in needs.items() if not there]

    # How a program is run

    def _apart(self, copy: Path, command: str) -> list[str]:
        """The command that runs another one where the copy stands in the place of the project."""
        modules = self._project / "web/node_modules"
        caches = [modules / name for name in (".tmp", ".vite", ".vite-temp")]
        for folder in caches:
            folder.mkdir(exist_ok=True)
        see = [path for path in sandbox.python_paths() if not path.is_relative_to(self._project / "server/src")]
        programs = [Path(sys.prefix) / "bin"]
        if self._node is not None:
            programs.append(self._node.parent)
            if not self._node.is_relative_to("/usr"):
                see.append(self._node.parents[1])
        if self._type_writer is not None:
            see.append(self._type_writer.parents[2])
        inner = ["/usr/bin/bash", "-c", f"cd {_quoted(str(self._project))} && export NO_COLOR=1 CI=1 && {command}"]
        return sandbox.low_priority(
            sandbox.apart(
                inner,
                stand_ins={self._project: copy},
                see=[*see, modules],
                empty=caches,
                programs=programs,
                nested=True,
                temporary=_TEMPORARY,
            )
        )

    async def _run(self, copy: Path, command: str) -> _Outcome:
        began = time.monotonic()
        try:
            ended = await sandbox.run(self._apart(copy, f"({command}) 2>&1"), patience=_PATIENCE)
        except sandbox.TookTooLong:
            return _Outcome(False, "It took too long and was ended.", time.monotonic() - began)
        except sandbox.TooMuchOutput:
            return _Outcome(False, "It wrote far too much and was ended.", time.monotonic() - began)
        text = _COLORS.sub("", ended.output.decode("utf-8", "replace")).strip()
        return _Outcome(ended.code == 0, text, time.monotonic() - began)

    # The checks

    async def tidy(self, copy: Path, changed: Collection[str]) -> list[str]:
        """What programs can put right by themselves: the form of the code, and the types of the API.

        Returns the files that this has changed. Trouble shows up in the checks that follow.
        """
        server = [name for name in changed if name.startswith("server/") and name.endswith(".py")]
        present = [name.removeprefix("server/") for name in server if (copy / name).is_file()]
        if not server:
            return []
        _make_places(copy)
        before = {name: _digest(copy / name) for name in (*server, _API, _API_TYPES)}
        if present:
            names = " ".join(map(_quoted, present))
            await self._run(copy, f"cd server && ruff check -q --fix --select I {names}; ruff format -q {names}")
        fresh = copy / f"{_API}.new"
        made = await self._run(copy, f"cd server && python -m argus --openapi > ../{_API}.new")
        if made.fine and _digest(fresh) != before[_API]:
            fresh.replace(copy / _API)
            if self._type_writer is not None:
                writer = _quoted(str(self._type_writer))
                await self._run(copy, f"cd web && node {writer} src/api/openapi.json -o src/api/schema.ts")
        fresh.unlink(missing_ok=True)
        return [name for name, digest in before.items() if _digest(copy / name) != digest]

    async def check(self, copy: Path, changed: Collection[str], told: Told) -> list[CodeCheck]:
        """Everything that a change could have broken. If the style or the types are wrong, the rest can wait."""
        server = any(name.startswith("server/") for name in changed)
        # The interface has to fit what the server says about itself.
        web = any(name.startswith("web/") for name in changed)
        _make_places(copy)
        await asyncio.to_thread(_forget_compiled, copy)
        python, node = "cd server && ", "cd web && node node_modules/"
        first = await asyncio.gather(
            self._together(
                "style",
                [
                    *([python + "ruff check src tests && ruff format --check src tests"] if server else []),
                    *([node + "eslint/bin/eslint.js src"] if web else []),
                ],
                copy,
                told,
            ),
            self._together(
                "types",
                [
                    *([python + "mypy src tests"] if server else []),
                    *([node + "typescript/bin/tsc -b"] if web else []),
                ],
                copy,
                told,
            ),
        )
        results = [result for result in first if result is not None]
        if not all(result.passed for result in results):
            return results
        rest: list[Coroutine[Any, Any, CodeCheck | None]] = []
        if server:
            rest.append(self._server_tests(copy, told))
        if web:
            rest.append(self._web_tests(copy, told))
            rest.append(self._together("build", [node + "vite/bin/vite.js build"], copy, told))
        return results + [result for result in await asyncio.gather(*rest) if result is not None]

    async def _together(self, name: CheckName, commands: Sequence[str], copy: Path, told: Told) -> CodeCheck | None:
        if not commands:
            return None
        return _told(name, await asyncio.gather(*(self._run(copy, command) for command in commands)), told)

    async def _server_tests(self, copy: Path, told: Told) -> CodeCheck:
        files = sorted((copy / "server/tests").glob("test_*.py"), key=lambda path: -path.stat().st_size)
        parts: list[list[str]] = [[] for _ in range(_PARTS)]
        for number, path in enumerate(files):
            row, place = divmod(number, _PARTS)
            # Back and forth, so that no part gets all the long ones.
            parts[place if row % 2 == 0 else _PARTS - 1 - place].append(_quoted(f"tests/{path.name}"))
        command = "cd server && python -m pytest -q -p no:cacheprovider "
        outcomes = await asyncio.gather(*(self._run(copy, command + " ".join(part)) for part in parts if part))
        return _told("server_tests", [_counted(one, r"(\d+) passed") for one in outcomes], told)

    async def _web_tests(self, copy: Path, told: Told) -> CodeCheck:
        report, said = "/tmp/report.json", "/tmp/said"  # noqa: S108
        command = f"node_modules/vitest/vitest.mjs run --maxWorkers=6 --reporter=json --outputFile={report}"
        read = f"code=$?; if [ -s {report} ]; then cat {report}; else cat {said}; fi; exit $code"
        outcome = await self._run(copy, f"cd web && node {command} > {said} 2>&1; {read}")
        return _told("web_tests", [_from_vitest(outcome)], told)

    @staticmethod
    def built(copy: Path) -> dict[str, Path]:
        """The interface as the last check has built it."""
        folder = copy / BUILT
        return {
            path.relative_to(copy).as_posix(): path
            for path in sorted(folder.rglob("*"))
            if path.is_file() and not path.is_symlink() and not path.name.startswith(".")
        }


def _make_places(copy: Path) -> None:
    """Where the sandbox puts the tools that do not belong to the program."""
    for name in ("server/.venv", "web/node_modules"):
        (copy / name).mkdir(parents=True, exist_ok=True)


def _forget_compiled(copy: Path) -> None:
    """Python knows a changed file by its time in seconds and its size. Two quick changes can look the same to it."""
    for name in ("server/src", "server/tests"):
        for folder in list((copy / name).rglob("__pycache__")):
            shutil.rmtree(folder, ignore_errors=True)


def _digest(path: Path) -> str | None:
    return digest_of(path) if path.is_file() else None


def _quoted(name: str) -> str:
    return "'" + name.replace("'", "'\\''") + "'"


def _told(name: CheckName, outcomes: Sequence[_Outcome], told: Told) -> CodeCheck:
    counts = [outcome.tests for outcome in outcomes if outcome.tests is not None]
    result = CodeCheck(
        name=name,
        passed=all(outcome.fine for outcome in outcomes),
        seconds=round(max(outcome.seconds for outcome in outcomes), 1),
        tests=sum(counts) if counts else None,
        output=_shortened("\n\n".join(outcome.text for outcome in outcomes if not outcome.fine)),
    )
    told(result)
    return result


def _shortened(text: str) -> str:
    """What a program says first and last. In between, it mostly repeats itself."""
    if len(text) <= _MOST:
        return text
    half = _MOST // 2
    return f"{text[:half]}\n[…]\n{text[-half:]}"


def _counted(outcome: _Outcome, pattern: str) -> _Outcome:
    found = re.findall(pattern, outcome.text[-400:])
    text = outcome.text
    if not outcome.fine and "= FAILURES =" in text:
        text = text[text.index("= FAILURES =") - 2 :]
    # Without a single test that ran, nothing has been checked.
    return _Outcome(outcome.fine and bool(found), text, outcome.seconds, int(found[-1]) if found else 0)


def _from_vitest(outcome: _Outcome) -> _Outcome:
    try:
        report = json.loads(outcome.text)
        failed = [
            f"{Path(file['name']).name}: {test['fullName']}\n" + "\n".join(test["failureMessages"])[:1500]
            for file in report["testResults"]
            for test in file["assertionResults"]
            if test["status"] == "failed"
        ]
        broken = [
            f"{Path(file['name']).name}: {file['message'][:1500]}"
            for file in report["testResults"]
            if file["status"] == "failed" and not file["assertionResults"]
        ]
        passed = int(report["numPassedTests"])
    except (ValueError, KeyError, TypeError):
        return _Outcome(False, outcome.text[-_MOST:] or "The tests did not run.", outcome.seconds)
    return _Outcome(outcome.fine and passed > 0, "\n\n".join([*broken, *failed]), outcome.seconds, passed)
