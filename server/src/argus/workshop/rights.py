"""Which files of the program the assistant may change, and which changes deserve a close look.

A model that changes the program could change what restrains it. So the files that hold protections are fixed: the
permissions, Creator Mode, the journal, the sandbox, the way to the internet and to the desktop, the format of the
data, and this workflow itself, together with their tests and with what the user sees before they agree to something.
Everything else is up to the creator, who sees every line before it is used.
"""

import re
from collections.abc import Iterable

from ..schemas import CodePart, CodeSign
from .tree import BUILT, FILES, belongs

_SERVER, _TESTS, _WEB = "server/src/argus/", "server/tests/", "web/src/"

_FIXED = (
    *(name for name in FILES if name not in ("README.md", "web/index.html")),
    f"{BUILT}/",
    *(
        _SERVER + name
        for name in (
            "__init__.py",
            "__main__.py",
            "supervisor.py",
            "workshop/",
            "api/code.py",
            "migrations/",
            "db.py",
            "backups.py",
            "api/backups.py",
            "config.py",
            "credentials.py",
            "common.py",
            "key.py",
            "logs.py",
            "security.py",
            "sandbox.py",
            "journal.py",
            "creator/mode.py",
            "creator/undo.py",
            "api/creator.py",
            "agent/acting.py",
            "agent/code.py",
            "agent/desk.py",
            "agent/keeping.py",
            "agent/permissions.py",
            "agent/places.py",
            "agent/shell.py",
            "api/agent.py",
            "api/desktop.py",
            "desktop/",
            "links/addresses.py",
            "links/fetch.py",
            "providers/transport.py",
        )
    ),
    *(
        _TESTS + name
        for name in (
            "conftest.py",
            "desktop.py",
            "support.py",
            "test_agent.py",
            "test_backups.py",
            "test_creator.py",
            "test_database.py",
            "test_desktop.py",
            "test_display.py",
            "test_key.py",
            "test_links.py",
            "test_network.py",
            "test_security.py",
            "test_shell.py",
            "test_tools.py",
            "test_workshop.py",
        )
    ),
    *(
        _WEB + name
        for name in (
            "features/computer/",
            "features/security/",
            "features/creator/Journal.tsx",
            "features/creator/Lock.tsx",
            "features/creator/Mode.tsx",
            "features/creator/code/",
            "features/talk/Approval.tsx",
            "state/creator.ts",
        )
    ),
)
#: They put the parts together, or are close to the key, the user's files or the internet.
_CLOSE = (
    *(
        _SERVER + name
        for name in (
            "app.py",
            "services.py",
            "agent/",
            "api/",
            "creator/",
            "files/reading.py",
            "files/worker.py",
            "links/",
            "providers/",
            "skills/trying.py",
        )
    ),
    "web/index.html",
    "web/src/api/client.ts",
)

_SIGNS: dict[CodeSign, re.Pattern[str]] = {
    "programs": re.compile(
        r"\bsubprocess\b|\bos\.(?:system|exec|spawn|popen|fork)|\bcreate_subprocess|\bctypes\b|\bimportlib\b"
        r"|\b__import__\b|(?<![\w.])(?:eval|exec)\(|\bnew Function\b"
        r"|\b(?:dangerouslySetInnerHTML|innerHTML|outerHTML)\b"
    ),
    "internet": re.compile(
        r"\b(?:httpx|urllib|aiohttp|smtplib|ftplib|socket)\b|\b(?:fetch|sendBeacon)\(|\bXMLHttpRequest\b"
        r"|\b(?:WebSocket|EventSource)\b|\bwss?://|https?://(?!127\.0\.0\.1|localhost|www\.w3\.org)"
    ),
    "files": re.compile(
        r"\b(?:rmtree|unlink|rmdir|write_text|write_bytes|chmod|symlink_to)\b|\bos\.(?:remove|rename|replace)\b"
        r"|\bshutil\b|(?<![\w.])open\(|\.open\([\"'][wax]"
    ),
    "secrets": re.compile(r"(?i)api_?key|passphrase|password|\btoken\b|\bcredentials?\b|\benviron\b|\.env\b"),
}


def _in(name: str, places: Iterable[str]) -> bool:
    return any(name == place or (place.endswith("/") and name.startswith(place)) for place in places)


def is_fixed(name: str) -> bool:
    """Whether this file stays as it is. That also holds for places where the program has no files."""
    return not belongs(name) or _in(name, _FIXED)


def part_of(name: str) -> CodePart:
    if name.startswith(_TESTS) or ".test." in name:
        return "tests"
    if name.startswith("server/"):
        return "server"
    return "interface" if name.startswith("web/") else "texts"


def signs_in(name: str, lines: Iterable[str]) -> list[CodeSign]:
    """What stands out in new lines. It is only a hint where to look closely, and no proof of anything."""
    if part_of(name) in ("tests", "texts") or name.startswith("web/src/i18n/"):
        return []
    text = "\n".join(lines)
    return [sign for sign, pattern in _SIGNS.items() if pattern.search(text)]


def is_close(name: str) -> bool:
    return _in(name, _CLOSE)
