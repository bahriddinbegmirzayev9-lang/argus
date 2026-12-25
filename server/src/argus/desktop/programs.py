"""The programs that this computer has in its menu, and starting one of them."""

import configparser
import os
import re
import shutil
import subprocess
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from ..search import simplify

_READ_AGAIN = 60.0
_MOST_ALIKE = 12
#: What people call programs that have other names. The words are those of the entries' own categories.
_CALLED = {
    "WebBrowser": "browser brauzer браузер web internet",
    "Calculator": "calculator kalkulyator калькулятор hisoblagich",
    "TextEditor": "editor muharrir редактор text matn",
    "FileManager": "files fayl файлы papka folder",
    "Email": "mail pochta почта",
    "WordProcessor": "writer word hujjat документ document",
    "Spreadsheet": "spreadsheet excel jadval таблица",
    "Presentation": "presentation powerpoint taqdimot презентация",
    "TerminalEmulator": "terminal konsol терминал",
    "Player": "player pleyer плеер music musiqa video",
    "Viewer": "viewer pdf rasm image",
}


@dataclass(frozen=True, slots=True)
class Program:
    id: str
    #: In the language of the desktop.
    name: str
    #: All names and words by which it can be found, simplified.
    words: tuple[str, ...]
    about: str
    kinds: frozenset[str]
    path: Path
    #: How its windows may call themselves.
    windows: frozenset[str]


class Programs:
    """Reads the entries of the menu. Blocks."""

    def __init__(self, environment: Mapping[str, str]) -> None:
        self._environment = environment
        self._found: list[Program] = []
        self._read_at = float("-inf")

    def all(self) -> list[Program]:
        if time.monotonic() - self._read_at > _READ_AGAIN:
            self._found = sorted(self._read(), key=lambda program: program.name.casefold())
            self._read_at = time.monotonic()
        return self._found

    def _folders(self) -> list[Path]:
        env = self._environment
        own = env.get("XDG_DATA_HOME") or f"{env.get('HOME', Path.home())}/.local/share"
        shared = env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
        return [Path(place, "applications") for place in (own, *shared.split(":")) if place]

    def _read(self) -> Iterable[Program]:
        desktops = set(self._environment.get("XDG_CURRENT_DESKTOP", "").split(":"))
        language = re.split(r"[_.@]", self._environment.get("LC_MESSAGES") or self._environment.get("LANG") or "")[0]
        seen: set[str] = set()
        for folder in self._folders():
            if not folder.is_dir():
                continue
            for path in sorted(folder.rglob("*.desktop")):
                name = "-".join(path.relative_to(folder).parts)
                if name in seen:
                    continue  # The user's own entries stand in for those of the system.
                seen.add(name)
                if (program := _entry(name, path, desktops, language)) is not None:
                    yield program

    def find(self, wanted: str) -> tuple[Program | None, list[Program]]:
        """The one that is meant, or none and those that could be meant."""
        text = simplify(wanted).strip()
        if not text:
            return None, []
        programs = self.all()
        exact = [p for p in programs if text in (simplify(p.name), p.id.removesuffix(".desktop").casefold())]
        if exact:
            return exact[0], []
        alike = [p for p in programs if any(word.startswith(text) for word in p.words)]
        if not alike:
            parts = text.split()
            alike = [p for p in programs if all(any(part in word for word in p.words) for part in parts)]
        if len(alike) == 1:
            return alike[0], []
        return None, alike[:_MOST_ALIKE]

    def of_window(self, app: str) -> Program | None:
        """The program to which a window belongs, by what the window calls itself. If the menu has several, it gets
        the name of the one that is called the same, and as much care as all of them together."""
        found = [program for program in self.all() if app in program.windows] if app else []
        if not found:
            return None
        called = app.rpartition(".")[2]
        same = (one for one in found if one.id.removesuffix(".desktop").rpartition(".")[2].casefold() == called)
        return replace(next(same, found[0]), kinds=frozenset[str]().union(*(one.kinds for one in found)))

    def start(self, program: Program | None, argument: str | None) -> None:
        """Starts it the way the menu does. It goes on when the server ends."""
        command = _starter(program, argument)
        apart = shutil.which("systemd-run")
        runtime = self._environment.get("XDG_RUNTIME_DIR")
        if apart and runtime and Path(runtime, "systemd").is_dir():
            command = [apart, "--user", "--scope", "--collect", "--quiet", "--", *command]
        subprocess.Popen(  # noqa: S603
            command,
            env=dict(self._environment),
            cwd=self._environment.get("HOME") or "/",
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


def _starter(program: Program | None, argument: str | None) -> list[str]:
    given = [argument] if argument else []
    if gio := shutil.which("gio"):
        return [gio, "open", *given] if program is None else [gio, "launch", str(program.path), *given]
    raise FileNotFoundError("gio")


def _entry(name: str, path: Path, desktops: set[str], language: str) -> Program | None:
    parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",), comment_prefixes=("#",))
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    try:
        parser.read_string(path.read_text("utf-8", "replace"))
        entry = parser["Desktop Entry"]
    except (OSError, KeyError, configparser.Error):
        return None
    if entry.get("Type", "Application") != "Application" or not (entry.get("Exec") or entry.get("DBusActivatable")):
        return None
    if any(entry.get(key, "").casefold() == "true" for key in ("NoDisplay", "Hidden")):
        return None
    only, never = (set(_listed(entry.get(key))) for key in ("OnlyShowIn", "NotShowIn"))
    if (only and not only & desktops) or never & desktops:
        return None
    if (needed := entry.get("TryExec")) and shutil.which(needed) is None:
        return None

    def said(key: str) -> str:
        return entry.get(f"{key}[{language}]") or entry.get(key) or ""

    kinds = frozenset(_listed(entry.get("Categories")))
    names = [said("Name"), entry.get("Name", ""), said("GenericName"), entry.get("GenericName", "")]
    words = [*names, *_listed(entry.get("Keywords")), *(_CALLED.get(kind, "") for kind in kinds)]
    simple = [simplify(word).strip() for word in words if word]
    identity = name.removesuffix(".desktop").casefold()
    program = Path(_first(entry.get("Exec", ""))).name.casefold()
    return Program(
        id=name,
        name=said("Name") or name,
        words=tuple(dict.fromkeys([*simple, *(part for text in simple for part in text.split()), identity, program])),
        about=said("GenericName") or said("Comment"),
        kinds=kinds,
        path=path,
        windows=frozenset(
            {entry.get("StartupWMClass", "").casefold(), identity, identity.rpartition(".")[2], program} - {""}
        ),
    )


def _listed(text: str | None) -> list[str]:
    return [part.strip() for part in (text or "").split(";") if part.strip()]


def _first(command: str) -> str:
    """The program in a command: without "env" and what is set for it."""
    words: Sequence[str] = [word.strip('"') for word in command.split()]
    left = [word for word in words if word != "env" and not re.match(r"[A-Z_]+=", word)]
    return left[0] if left else ""


def installed(program: str) -> bool:
    return shutil.which(program, path=f"{os.defpath}:/usr/bin") is not None
