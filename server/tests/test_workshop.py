"""Changes to the program itself: the copy, the checks, the creator's yes, the trial, and the way back.

All of this happens to a small invented program. The real one is only looked at.
"""

import json
import signal
import subprocess
import sys
import textwrap
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Collection, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from argus import sandbox
from argus.config import PROJECT_ROOT, Settings
from argus.difference import merged
from argus.schemas import CheckName, CodeCheck, CodeNeed
from argus.supervisor import READY, Files, go_back
from argus.workshop import changes, rights, tree
from argus.workshop.bench import Bench, Told
from argus.workshop.tree import Damaged, Shelf

from .support import FakeProvider, answer, wants
from .test_agent import finished, send
from .test_creator import journal, turn_on

type Api = httpx.AsyncClient

GREETING = 'def greeting() -> str:\n    return "Hello"\n'
PROGRAM = {
    "README.md": "# A small program\n",
    "docs/ARCHITECTURE.md": "It greets.\n",
    "server/pyproject.toml": '[tool.pytest.ini_options]\npythonpath = ["src/argus"]\n',
    "server/src/argus/greeting.py": GREETING,
    "server/src/argus/security.py": "ONLY_HERE = True\n",
    "server/tests/test_greeting.py": (
        "from greeting import greeting\n\n\ndef test_greeting() -> None:\n    assert greeting()\n"
    ),
    "web/src/App.tsx": "export const App = () => null;\n",
    "web/dist/index.html": "<p>Old</p>\n",
}
_SERVER = "argus/server/src/argus"
_GREETING = f"{_SERVER}/greeting.py"
_FILE = _GREETING.removeprefix("argus/")


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, "utf-8")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    write(root, PROGRAM)
    (root / "web/node_modules/vite").mkdir(parents=True)
    return root


@pytest.fixture
def settings(tmp_path: Path, project: Path) -> Settings:
    return Settings(
        tmp_path / "data",
        tmp_path / ".env",
        project / "web/dist",
        roots=(tmp_path / "home",),
        program=project,
    )


# The files and their former states


def test_only_what_belongs_to_the_program_counts(project: Path, tmp_path: Path) -> None:
    before = tree.state(project)
    assert list(before) == sorted(PROGRAM)
    write(
        project,
        {
            ".env": "DEEPSEEK_API_KEY=x",
            "data/zehn.db": "x",
            "server/src/argus/.hidden": "x",
            "server/src/argus/__pycache__/greeting.cpython-313.pyc": "x",
            "notes.txt": "x",
        },
    )
    (project / "docs/link.md").symlink_to(tmp_path / "elsewhere.md")
    assert tree.state(project) == before
    for name in (".env", "data/zehn.db", "../x", "/etc/passwd", "docs/../.env", "server/src/argus/.hidden", "x.txt"):
        assert not tree.belongs(name), name


def test_a_former_state_comes_back_completely(project: Path, tmp_path: Path) -> None:
    shelf = Shelf(tmp_path / "shelf")
    first = shelf.now(project)
    assert shelf.now(project).number == first.number == 1
    write(project, {"server/src/argus/greeting.py": GREETING.replace("Hello", "Salom"), "docs/new.md": "New.\n"})
    (project / "server/src/argus/security.py").unlink()
    second = shelf.now(project)
    # What Python has compiled may look right for a file that was replaced within the same second.
    write(project, {"server/src/argus/__pycache__/greeting.cpython-313.pyc": "x"})
    shelf.put(project, first.number)
    assert tree.state(project) == first.files and not (project / "docs/new.md").exists()
    assert not list(project.rglob("*.pyc")) and not list(project.rglob("*.new"))
    shelf.put(project, second.number)
    assert tree.state(project) == second.files
    assert shelf.numbers() == [2, 1]


def test_a_damaged_state_changes_nothing(project: Path, tmp_path: Path) -> None:
    shelf = Shelf(tmp_path / "shelf")
    first = shelf.now(project)
    write(project, {"README.md": "# Another\n", "docs/ARCHITECTURE.md": "It sings.\n"})
    now = tree.state(project)
    kept = next((tmp_path / "shelf/files").glob(f"*/{first.files['README.md']}"))
    kept.write_text("something else")
    with pytest.raises(Damaged):
        shelf.put(project, first.number)
    assert tree.state(project) == now
    (tmp_path / "shelf/versions/1.json").write_text("{")
    assert shelf.versions() == []


def test_old_states_are_forgotten_unless_they_are_needed(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tree, "KEPT", 2)
    shelf = Shelf(tmp_path / "shelf")
    for number in range(5):
        write(project, {"README.md": f"# {number}\n"})
        shelf.now(project)
    shelf.tidy([1])
    assert shelf.numbers() == [5, 4, 1]
    shelf.put(project, 1)
    assert (project / "README.md").read_text() == "# 0\n"
    texts = [path.read_text() for path in (tmp_path / "shelf/files").glob("*/*")]
    assert "# 4\n" in texts and "# 2\n" not in texts


# What may be changed


def test_protections_are_fixed_and_are_where_they_are_expected() -> None:
    """If one of these files gets another name, its protection must move with it."""
    known = tree.state(PROJECT_ROOT, built=False)
    for place in (*rights._FIXED, *rights._CLOSE):
        if place != f"{tree.BUILT}/":
            assert any(name == place or (place.endswith("/") and name.startswith(place)) for name in known), place
    assert set(tree.FILES) <= known.keys()
    for name in (
        "server/src/argus/security.py",
        "server/src/argus/agent/permissions.py",
        "server/src/argus/workshop/new.py",
        "server/src/argus/migrations/0099_new.sql",
        "server/tests/test_workshop.py",
        "web/src/features/talk/Approval.tsx",
        "web/package.json",
        "web/dist/index.html",
        ".env",
        "data/zehn.db",
        "server/src/other/x.py",
    ):
        assert rights.is_fixed(name), name
    for name in ("server/src/argus/chat/prompt.py", "web/src/i18n/uz.ts", "docs/ROADMAP.md", "web/src/new/New.tsx"):
        assert not rights.is_fixed(name), name


def test_what_stands_out_is_pointed_out() -> None:
    server = "server/src/argus/chat/titles.py"
    assert rights.signs_in(server, ["import subprocess"]) == ["programs"]
    assert rights.signs_in(server, ["httpx.get(address)", "path.unlink()"]) == ["internet", "files"]
    assert rights.signs_in(server, ["key = settings.api_key"]) == ["secrets"]
    assert rights.signs_in(server, ["title = text.strip()", "evaluate(text)"]) == []
    assert rights.signs_in("web/src/app/Shell.tsx", ["<div dangerouslySetInnerHTML={x} />"]) == ["programs"]
    assert rights.signs_in("server/tests/test_titles.py", ["import subprocess"]) == []


# Another version in use

_SERVE = """
import http.server, os, pathlib, sys, threading

TEXT = "one"


class Answer(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/end":
            threading.Thread(target=self.server.shutdown).start()
        self.send_response(200)
        self.end_headers()

    def log_message(self, *words):
        pass


server = http.server.HTTPServer(("127.0.0.1", 0), Answer)
fresh = pathlib.Path(sys.argv[1] + ".new")
fresh.write_text(f"{TEXT} {server.server_port}")
fresh.replace(sys.argv[1])
with os.fdopen(int(os.environ["ARGUS_READY"]), "w") as told:
    told.write(f"{server.server_port}\\n")
server.serve_forever()
"""
_DRIVER = """
import sys
from pathlib import Path
from argus import supervisor

supervisor._STARTS = 2.0
root, data, port, trial = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], float(sys.argv[4])
command = [sys.executable, str(root / "server/src/argus/serve.py"), port]
sys.exit(supervisor.Supervisor(command, root, data, trial=trial).run())
"""


class Running:
    """A small server below a real supervisor, in programs of their own."""

    def __init__(self, project: Path, data: Path) -> None:
        self.project, self.data, self.files = project, data, Files(data)
        self.shelf = Shelf(self.files.folder)
        self._port = data / "port"
        self._program: subprocess.Popen[bytes] | None = None

    def start(self, trial: float = 60.0) -> None:
        arguments = [str(self.project), str(self.data), str(self._port), str(trial)]
        command = [sys.executable, "-c", _DRIVER, *arguments]
        self._program = subprocess.Popen(command, stderr=subprocess.DEVNULL)  # noqa: S603

    def end(self) -> int:
        assert self._program is not None
        self._program.send_signal(signal.SIGTERM)
        return self._program.wait(10)

    def close(self) -> None:
        """In order, because it is the supervisor that ends the server below it."""
        if self._program is not None and self._program.poll() is None:
            self.end()

    def version(self, text: str) -> int:
        """Keeps a version of the program, without changing the one in use."""
        now = self.shelf.now(self.project)
        write(self.project, {"server/src/argus/serve.py": text})
        number = self.shelf.now(self.project).number
        self.shelf.put(self.project, now.number)
        return number

    def says(self, text: str) -> int:
        """Waits until the server with this text runs. Returns its port."""
        return int(wait_for(lambda: self._port.is_file() and self._port.read_text().split(), text)[1])

    def switch_to(self, number: int, port: int) -> None:
        now = self.shelf.now(self.project).number
        tree.write(self.files.switch, {"from": now, "to": number, "title": "T", "change": "c", "stage": "wanted"})
        self._port.unlink()
        assert httpx.get(f"http://127.0.0.1:{port}/end").status_code == 200

    def outcome(self) -> dict[str, Any]:
        wait_for(lambda: self.files.outcome.is_file() and [""], "")
        found = tree.read(self.files.outcome)
        assert found is not None
        return found


def wait_for(look: Callable[[], Any], first: str) -> Any:
    until = time.monotonic() + 15
    while time.monotonic() < until:
        found = look()
        if found and found[0] == first:
            return found
        time.sleep(0.02)
    raise AssertionError(f"waited in vain for {first!r}")


@pytest.fixture
def running(project: Path, tmp_path: Path) -> Iterator[Running]:
    write(project, {"server/src/argus/serve.py": _SERVE})
    (tmp_path / "data").mkdir()
    program = Running(project, tmp_path / "data")
    yield program
    program.close()


def test_a_version_that_works_stays_and_can_be_left_again(running: Running) -> None:
    two = running.version(_SERVE.replace('"one"', '"two"'))
    running.start()
    running.switch_to(two, running.says("one"))
    port = running.says("two")
    wait_for(lambda: [(tree.read(running.files.switch) or {}).get("stage")], "trying")
    running.files.keep.touch()
    wait_for(lambda: ["gone" if not running.files.switch.exists() else ""], "gone")
    assert not running.files.outcome.exists()
    # Back to the first one, which somebody does not want after all.
    running.switch_to(1, port)
    running.says("one")
    wait_for(lambda: [(tree.read(running.files.switch) or {}).get("stage")], "trying")
    running.files.back.touch()
    assert running.outcome()["trouble"] == "not_wanted"
    running.says("two")
    assert running.end() == 0
    assert running.shelf.now(running.project).number == two


@pytest.mark.parametrize(
    ("text", "trouble", "said"),
    [
        ("raise RuntimeError('It is broken.')\n", "crashed", "It is broken."),
        (_SERVE.replace("server.serve_forever()", "server.handle_request()"), "crashed", ""),
        (_SERVE.replace('os.environ["ARGUS_READY"]', "os.open('/dev/null', os.O_WRONLY)"), "not_started", ""),
        (_SERVE.replace("send_response(200)", "send_response(500)"), "not_started", ""),
        (_SERVE.replace('"one"', '"two"'), "not_confirmed", ""),
    ],
    ids=["broken", "breaks_down", "silent", "answers_wrongly", "nobody_says_anything"],
)
def test_a_version_that_does_not_work_goes_by_itself(running: Running, text: str, trouble: str, said: str) -> None:
    other = running.version(text)
    running.start(trial=0.4)
    running.switch_to(other, running.says("one"))
    outcome = running.outcome()
    assert outcome["trouble"] == trouble and said in outcome["said"] and outcome["change"] == "c"
    running.says("one")
    assert (running.project / "server/src/argus/serve.py").read_text() == _SERVE
    assert running.end() == 0 and not running.files.switch.exists()


def test_a_trial_that_was_interrupted_goes_back_at_the_next_start(running: Running) -> None:
    two = running.version(_SERVE.replace('"one"', '"two"'))
    running.start()
    running.switch_to(two, running.says("one"))
    running.says("two")
    wait_for(lambda: [(tree.read(running.files.switch) or {}).get("stage")], "trying")
    running.end()
    running.start()
    running.says("one")
    assert running.outcome()["trouble"] == "interrupted"


def test_there_is_a_way_back_without_the_page(running: Running, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARGUS_DATA_DIR", str(running.data))
    assert "never been changed" in go_back(running.project)
    assert "oldest" in go_back(running.project) or running.shelf.now(running.project).number == 1
    write(running.project, {"server/src/argus/serve.py": "broken("})
    assert "version 1 again" in go_back(running.project)
    assert (running.project / "server/src/argus/serve.py").read_text() == _SERVE
    # The one that was left is kept, and is noted for the server that starts next.
    assert running.shelf.numbers() == [2, 1] and running.outcome()["trouble"] == "by_hand"


# The way of a change


class FakeBench:
    """Says what a test wants, instead of running programs."""

    def __init__(self) -> None:
        self.missing: list[CodeNeed] = []
        self.failing: set[CheckName] = set()
        self.tidied: dict[str, str] = {}

    async def tidy(self, copy: Path, changed: Collection[str]) -> list[str]:
        write(copy, self.tidied)
        return list(self.tidied)

    async def check(self, copy: Path, changed: Collection[str], told: Told) -> list[CodeCheck]:
        names: list[CheckName] = ["style", "types", "server_tests"]
        if any(name.startswith("web/") for name in changed):
            names.append("build")
            write(copy, {"web/dist/index.html": "<p>New</p>\n"})
        results = [
            CodeCheck(
                name=name,
                passed=name not in self.failing,
                seconds=0.1,
                tests=3 if name == "server_tests" else None,
                output="Line 7 is wrong." if name in self.failing else "",
            )
            for name in names
        ]
        for result in results:
            told(result)
        return results


@pytest.fixture
def bench(monkeypatch: pytest.MonkeyPatch) -> FakeBench:
    fake = FakeBench()
    monkeypatch.setattr(Bench, "missing", lambda _: fake.missing)
    monkeypatch.setattr(Bench, "tidy", lambda _, *given: fake.tidy(*given))
    monkeypatch.setattr(Bench, "check", lambda _, *given: fake.check(*given))
    return fake


@pytest.fixture
def restarts() -> list[int]:
    return []


@pytest.fixture
async def api(start: Callable[..., Awaitable[Api]], bench: FakeBench, restarts: list[int]) -> AsyncGenerator[Api]:
    yield await start(lambda: restarts.append(1))


async def begin(api: Api, creator: dict[str, str], wish: str = "Greet in Uzbek.") -> tuple[str, dict[str, Any]]:
    """Begins a change. Returns its id, and the answer about it."""
    reply = await api.post("/api/code", json={"wish": wish, "model": "fake/large"}, headers=creator)
    assert reply.status_code == 201, reply.text
    message = await finished(api, reply.json())
    return next(one["id"] for one in (await overview(api))["changes"] if one["wish"] == wish), message


async def overview(api: Api) -> dict[str, Any]:
    reply = await api.get("/api/code")
    assert reply.status_code == 200, reply.text
    return dict(reply.json())


async def look(api: Api, change: str) -> dict[str, Any]:
    return dict((await api.get(f"/api/code/{change}")).json())


def edits(old: str, new: str, name: str = _GREETING) -> Any:
    return wants(("edit_file", {"path": name, "changes": [{"old": old, "new": new}]}))


async def refused(reply: httpx.Response, status: int, code: str) -> str:
    assert reply.status_code == status and reply.json()["error"]["code"] == code, reply.text
    return str(reply.json()["error"]["detail"])


async def test_a_change_is_made_on_a_copy_and_checked(
    api: Api, provider: FakeProvider, bench: FakeBench, project: Path, settings: Settings
) -> None:
    creator = await turn_on(api)
    await refused(await api.post("/api/code", json={"wish": "Greet.", "model": "fake/large"}), 403, "creator_only")
    provider.scripts = [
        wants(("find_files", {"words": "Hello"}), ("read_file", {"path": _GREETING})),
        edits("Hello", "Salom"),
        wants(
            ("edit_file", {"path": f"{_SERVER}/security.py", "changes": [{"old": "True", "new": "False"}]}),
            ("write_file", {"path": f"{_SERVER}/workshop/new.py", "text": "x = 1\n"}),
            ("write_file", {"path": "work/x.txt", "text": "x"}),
            ("run_python", {"code": "print(1)"}),
        ),
        wants(("check_code", {})),
        answer("Endi u oʻzbekcha salomlashadi."),
    ]
    change, message = await begin(api, creator)
    outcomes = [(step["tool"], step["status"], step["error"]) for step in message["steps"]]
    assert outcomes == [
        ("find_files", "done", None),
        ("read_file", "done", None),
        ("edit_file", "done", None),
        ("edit_file", "failed", "read_only"),
        ("write_file", "failed", "read_only"),
        ("write_file", "failed", outcomes[5][2]),
        ("run_python", "failed", "unknown_tool"),
        ("check_code", "done", None),
    ]
    system = provider.requests[0].messages[0].text
    assert "You work on a copy of it" in system and "check_code" in system
    found = await look(api, change)
    [file] = found["files"]
    assert (file["path"], file["change"], file["added"], file["removed"]) == (
        _FILE,
        "changed",
        1,
        1,
    )
    assert [check["passed"] for check in found["checks"]] == [True, True, True]
    assert found["status"] == "open" and not found["working"] and not found["outdated"]
    lines = (await api.get(f"/api/code/{change}/file", params={"path": file["path"]})).json()["lines"]
    assert [line["text"] for line in lines if line["kind"] == "new"] == ['    return "Salom"']
    for name in (".env", "../../zehn.db", "server/src/argus/nothing.py"):
        await refused(await api.get(f"/api/code/{change}/file", params={"path": name}), 404, "not_found")
    # The program in use is as it was.
    assert {name: (project / name).read_text() for name in PROGRAM} == PROGRAM
    assert "code_begun" in [entry["action"] for entry in await journal(api)]
    # Nothing of the usual tools is offered here, and this one is nowhere else.
    offered = {tool.name for tool in provider.requests[0].tools}
    assert "check_code" in offered and not offered & {"search_web", "run_python", "note", "use_skill"}
    provider.scripts = [answer("Salom!")]
    await finished(api, await send(api, "Salom"))
    assert "check_code" not in {tool.name for tool in provider.requests[-1].tools}


async def test_only_what_was_seen_and_has_passed_is_installed(
    api: Api, provider: FakeProvider, bench: FakeBench, project: Path, settings: Settings, restarts: list[int]
) -> None:
    creator = await turn_on(api)
    provider.scripts = [edits("Hello", "Salom"), answer("Tayyor.")]
    change, _ = await begin(api, creator)
    place = f"/api/code/{change}"
    mark = (await look(api, change))["mark"]
    await refused(await api.post(f"{place}/install", json={"mark": mark}), 403, "creator_only")
    await refused(await api.post(f"{place}/install", json={"mark": "x"}, headers=creator), 409, "changed")
    await refused(await api.post(f"{place}/install", json={"mark": mark}, headers=creator), 409, "untested")
    bench.failing = {"types"}
    checked = (await api.post(f"{place}/check")).json()
    assert [check["output"] for check in checked["checks"]] == ["", "Line 7 is wrong.", ""]
    await refused(await api.post(f"{place}/install", json={"mark": mark}, headers=creator), 409, "test_failed")
    bench.failing = set()
    # What programs put right by themselves goes into the copy, but nothing that is fixed.
    tidy = 'def greeting() -> str:\n    return "Salom."\n'
    bench.tidied = {"server/src/argus/greeting.py": tidy, "server/src/argus/security.py": "ONLY_HERE = 1\n"}
    checked = (await api.post(f"{place}/check")).json()
    bench.tidied = {}
    checked = (await api.post(f"{place}/check")).json()
    assert checked["mark"] != mark and [file["path"] for file in checked["files"]] == [_FILE]
    # A protection that was changed around the tools is noticed here at the latest.
    fixed = settings.data_dir / "code/copies" / change / "server/src/argus/security.py"
    fixed.write_text("ONLY_HERE = False\n")
    around = (await api.post(f"{place}/check")).json()
    await refused(
        await api.post(f"{place}/install", json={"mark": around["mark"]}, headers=creator), 403, "read_only"
    )
    fixed.write_text(PROGRAM["server/src/argus/security.py"])
    checked = (await api.post(f"{place}/check")).json()
    assert restarts == []
    reply = await api.post(f"{place}/install", json={"mark": checked["mark"]}, headers=creator)
    assert reply.status_code == 202 and restarts == [1]
    switch = tree.read(settings.data_dir / "code/switch.json")
    assert switch is not None and (switch["from"], switch["to"], switch["stage"]) == (1, 2, "wanted")
    shelf = Shelf(settings.data_dir / "code")
    assert shelf.text_of(shelf.version(2).files["server/src/argus/greeting.py"]) == tidy
    assert any("update" in path.name for path in (settings.data_dir / "backups").iterdir())
    assert (project / "server/src/argus/greeting.py").read_text() == GREETING
    await refused(await api.post(f"{place}/install", json={"mark": checked["mark"]}, headers=creator), 409, "busy")


async def test_a_version_on_trial_is_kept_by_the_user(
    api: Api, start: Callable[..., Awaitable[Api]], provider: FakeProvider, project: Path, settings: Settings
) -> None:
    creator = await turn_on(api)
    provider.scripts = [edits("null", "'Salom'", "argus/web/src/App.tsx"), wants(("check_code", {})), answer("Mana.")]
    change, _ = await begin(api, creator, "Greet on the page.")
    seen = await look(api, change)
    assert [check["name"] for check in seen["checks"]][-1] == "build"
    assert (await api.post("/api/code/keep")).status_code == 404
    reply = await api.post(f"/api/code/{change}/install", json={"mark": seen["mark"]}, headers=creator)
    assert reply.status_code == 202, reply.text
    # What the supervisor does meanwhile.
    files = Files(settings.data_dir)
    switch = tree.read(files.switch)
    assert switch is not None
    Shelf(files.folder).put(project, 2)
    assert (project / "web/dist/index.html").read_text() == "<p>New</p>\n"
    tree.write(files.switch, {**switch, "stage": "trying", "until": 1_900_000_000_000})
    api = await start(lambda: None)
    trial = (await api.get("/api/status")).json()["trial"]
    assert trial == {"number": 2, "title": "Greet on the page.", "until": 1_900_000_000_000}
    found = await look(api, change)
    assert (found["status"], found["on_trial"], found["outdated"]) == ("open", True, False)
    for way in ("check", "refresh"):
        await refused(await api.post(f"/api/code/{change}/{way}"), 409, "busy")
    owner = await turn_on(api)
    await refused(await api.delete(f"/api/code/{change}", headers=owner), 409, "busy")
    assert (await api.post("/api/code/keep")).status_code == 204 and files.keep.exists()
    assert not (await look(api, change))["on_trial"]
    found = await overview(api)
    assert [(one["status"], one["version"], one["files"]) for one in found["changes"]] == [("installed", 2, [])]
    assert (found["current"], [(one["number"], one["stayed"]) for one in found["versions"]]) == (
        2,
        [(2, True), (1, True)],
    )
    assert (await journal(api))[0]["action"] == "code_installed"
    files.switch.unlink()
    # The conversation about it goes on without its tools.
    provider.scripts = [answer("U oʻrnatilgan.")]
    conversation = (await api.get(f"/api/conversations/{found['changes'][0]['conversation_id']}")).json()
    await finished(api, await send(api, "Yana?", conversation=conversation))
    assert not provider.requests[-1].tools
    assert "the copy is gone" in provider.requests[-1].messages[0].text.replace("\n", " ")
    # Back to the version before.
    creator = await turn_on(api)
    await refused(await api.post("/api/code/versions/1"), 403, "creator_only")
    await refused(await api.post("/api/code/versions/2", headers=creator), 409, "changed")
    await refused(await api.post("/api/code/versions/7", headers=creator), 404, "not_found")
    assert (await api.post("/api/code/versions/1", headers=creator)).status_code == 202
    switch = tree.read(files.switch)
    assert switch is not None and (switch["from"], switch["to"], switch["change"]) == (2, 1, None)


async def test_what_went_wrong_is_told_after_the_way_back(
    api: Api, start: Callable[..., Awaitable[Api]], provider: FakeProvider, settings: Settings
) -> None:
    creator = await turn_on(api)
    provider.scripts = [edits("Hello", "Salom"), answer("Tayyor.")]
    change, _ = await begin(api, creator)
    files = Files(settings.data_dir)
    outcome = {"from": 1, "to": 2, "title": "Greet", "change": change, "trouble": "crashed", "said": "NameError"}
    tree.write(files.outcome, outcome)
    api = await start(lambda: None)
    found = await look(api, change)
    assert (found["status"], found["trouble"], found["said"]) == ("open", "crashed", "NameError")
    assert (await journal(api))[0]["action"] == "code_undone" and not files.outcome.exists()
    assert (await api.get("/api/status")).json()["trial"] is None


async def test_a_change_of_other_files_forgets_what_was_wrong(
    api: Api, start: Callable[..., Awaitable[Api]], provider: FakeProvider, settings: Settings
) -> None:
    creator = await turn_on(api)
    provider.scripts = [edits("Hello", "Salom"), wants(("check_code", {})), answer("Tayyor.")]
    change, message = await begin(api, creator)
    conversation = (await api.get(f"/api/conversations/{(await look(api, change))['conversation_id']}")).json()
    assert conversation["change_id"] == change and message["status"] == "complete"
    outcome = {"from": 1, "to": 2, "title": "Greet", "change": change, "trouble": "crashed", "said": "NameError"}
    tree.write(Files(settings.data_dir).outcome, outcome)
    api = await start(lambda: None)
    # The same files again are still those that did not work.
    assert (await api.post(f"/api/code/{change}/check")).json()["trouble"] == "crashed"
    provider.scripts = [edits("Salom", "Assalomu alaykum"), wants(("check_code", {})), answer("Tuzatdim.")]
    await finished(api, await send(api, "Tuzat.", conversation=conversation))
    found = await look(api, change)
    assert (found["trouble"], found["said"]) == (None, "") and found["checks"]


async def test_it_starts_below_its_supervisor(
    start: Callable[..., Awaitable[Api]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(READY, "9")
    assert (await (await start()).get("/api/status")).status_code == 200


async def test_the_copy_can_follow_the_program(
    api: Api, provider: FakeProvider, project: Path, settings: Settings
) -> None:
    creator = await turn_on(api)
    provider.scripts = [edits("Hello", "Salom"), wants(("check_code", {})), answer("Tayyor.")]
    change, _ = await begin(api, creator)
    write(project, {"README.md": "# Another\n", "docs/new.md": "New.\n"})
    (project / "docs/ARCHITECTURE.md").unlink()
    found = await look(api, change)
    assert found["outdated"]
    reply = await api.post(f"/api/code/{change}/install", json={"mark": found["mark"]}, headers=creator)
    await refused(reply, 409, "outdated")
    fresh = (await api.post(f"/api/code/{change}/refresh")).json()
    assert not fresh["outdated"] and fresh["checks"] is None
    assert [file["path"] for file in fresh["files"]] == [_FILE]
    copy = settings.data_dir / "code/copies" / change
    assert (copy / "README.md").read_text() == "# Another\n" and not (copy / "docs/ARCHITECTURE.md").exists()
    # The same file has changed on both sides, in different places: both changes stay.
    name = _FILE
    write(project, {name: "# A new first line.\n\n" + GREETING})
    fresh = (await api.post(f"/api/code/{change}/refresh")).json()
    assert not fresh["outdated"] and [file["path"] for file in fresh["files"]] == [name]
    assert (copy / name).read_text() == "# A new first line.\n\n" + GREETING.replace("Hello", "Salom")
    # The same line has: somebody has to decide.
    write(project, {name: GREETING.replace("Hello", "Hi"), "README.md": "# A third\n"})
    assert await refused(await api.post(f"/api/code/{change}/refresh"), 409, "overlapping") == name
    assert (copy / "README.md").read_text() == "# Another\n"


@pytest.mark.parametrize(
    ("mine", "theirs", "expected"),
    [
        ("a\nB\nc\nd\ne\n", "a\nb\nc\nD\ne\n", "a\nB\nc\nD\ne\n"),
        ("a\nb\nc\nd\ne\nf\n", "0\na\nc\nd\ne\n", "0\na\nc\nd\ne\nf\n"),
        # The same on both sides counts once.
        ("a\nX\nc\nd\ne\n", "a\nX\nc\nd\nE\n", "a\nX\nc\nd\nE\n"),
        ("a\nX\nc\nd\ne\n", "a\nY\nc\nd\ne\n", None),
        # Right beside each other, or added in the same place: the order is not certain.
        ("a\nX\nc\nd\ne\n", "a\nb\nX\nd\ne\n", None),
        ("a\nX\nb\nc\nd\ne\n", "a\nY\nb\nc\nd\ne\n", None),
        ("a\nb\nc\nd\ne", "A\nb\nc\nd\ne\n", "A\nb\nc\nd\ne"),
    ],
)
def test_two_changes_in_one(mine: str, theirs: str, expected: str | None) -> None:
    assert merged("a\nb\nc\nd\ne\n", mine, theirs) == merged("a\nb\nc\nd\ne\n", theirs, mine) == expected


async def test_a_change_can_be_thrown_away(
    api: Api, provider: FakeProvider, bench: FakeBench, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    creator = await turn_on(api)
    provider.scripts = [edits("Hello", "Salom"), answer("Tayyor.")]
    change, _ = await begin(api, creator)
    await refused(await api.delete(f"/api/code/{change}"), 403, "creator_only")
    assert (await api.delete(f"/api/code/{change}", headers=creator)).status_code == 204
    assert not (settings.data_dir / "code/copies" / change).exists()
    assert (await overview(api))["changes"] == []
    await refused(await api.post(f"/api/code/{change}/check"), 409, "changed")
    await refused(await api.post("/api/code/0123456789abcdef/check"), 404, "not_found")
    # Not every model is able to do this, and not every computer.
    monkeypatch.setattr(changes, "_LEAST_CONTEXT", 300_000)
    wish = {"wish": "Greet.", "model": "fake/large"}
    await refused(await api.post("/api/code", json=wish, headers=creator), 409, "model_too_small")
    bench.missing = ["node"]
    assert await refused(await api.post("/api/code", json=wish, headers=creator), 409, "tools_missing") == "node"
    assert (await overview(api))["missing"] == ["node"]


async def test_without_a_supervisor_nothing_is_installed(
    start: Callable[..., Awaitable[Api]], bench: FakeBench, provider: FakeProvider, settings: Settings
) -> None:
    api = await start()
    creator = await turn_on(api)
    provider.scripts = [edits("Hello", "Salom"), wants(("check_code", {})), answer("Tayyor.")]
    change, _ = await begin(api, creator)
    mark = (await look(api, change))["mark"]
    assert not (await overview(api))["can_restart"]
    reply = await api.post(f"/api/code/{change}/install", json={"mark": mark}, headers=creator)
    await refused(reply, 409, "no_restart")
    assert not (settings.data_dir / "code/switch.json").exists()


# The checks themselves


@pytest.mark.skipif(not sandbox.available(), reason="needs bubblewrap")
async def test_the_checks_notice_what_is_wrong(project: Path, tmp_path: Path) -> None:
    """With the real programs, on the part that is written in Python."""
    bench = Bench(project)
    copy = tmp_path / "copy"
    secret = tmp_path / "secret.txt"
    secret.write_text("x")
    changed = ["server/src/argus/greeting.py", "server/tests/test_greeting.py"]
    test = f"""
        import shutil
        import socket
        from pathlib import Path

        import pytest
        from greeting import greeting


        def test_it_is_alone() -> None:
            assert greeting() == "Salom"
            # The library refuses files where less than 2 GB would stay free, and is tested here too.
            assert shutil.disk_usage("/tmp").free > 3 * 1024**3
            assert not Path({str(secret)!r}).exists()
            with pytest.raises(OSError):
                socket.create_connection(("1.1.1.1", 53), timeout=1)
    """
    write(copy, {**PROGRAM, "server/tests/test_greeting.py": textwrap.dedent(test).lstrip()})
    told: list[str] = []

    async def check(text: str) -> dict[str, CodeCheck]:
        write(copy, {"server/src/argus/greeting.py": text})
        await bench.tidy(copy, changed)
        return {one.name: one for one in await bench.check(copy, changed, lambda one: told.append(one.name))}

    wrong = await check(GREETING + "\n\nimport os\n\nnumber: int = 'x'\n")
    assert not wrong["types"].passed and "Incompatible types" in wrong["types"].output
    assert not wrong["style"].passed and "server_tests" not in wrong
    failed = await check(GREETING)
    assert failed["types"].passed and not failed["server_tests"].passed
    assert "assert 'Hello' == 'Salom'" in failed["server_tests"].output
    fine = await check("def greeting() -> str:\n    return    'Salom'")
    assert all(one.passed for one in fine.values()), fine
    assert fine["server_tests"].tests == 1
    assert (copy / "server/src/argus/greeting.py").read_text() == GREETING.replace("Hello", "Salom")
    assert told[-1] == "server_tests"


def test_the_report_of_the_tests_of_the_interface_is_understood() -> None:
    from argus.workshop.bench import _from_vitest, _Outcome

    report = {
        "numPassedTests": 2,
        "testResults": [
            {
                "name": "/x/a.test.tsx",
                "status": "failed",
                "message": "",
                "assertionResults": [
                    {"status": "passed", "fullName": "It opens", "failureMessages": []},
                    {"status": "failed", "fullName": "It closes", "failureMessages": ["expected 1 to be 2"]},
                ],
            },
            {"name": "/x/b.test.tsx", "status": "failed", "message": "Cannot find x", "assertionResults": []},
        ],
    }
    outcome = _from_vitest(_Outcome(False, json.dumps(report), 1.0))
    assert not outcome.fine and outcome.tests == 2
    assert "a.test.tsx: It closes\nexpected 1 to be 2" in outcome.text and "Cannot find x" in outcome.text
    broken = _from_vitest(_Outcome(False, "no JSON", 1.0))
    assert not broken.fine and broken.text == "no JSON"
