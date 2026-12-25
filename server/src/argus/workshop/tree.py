"""The files that the program consists of, and its former states.

This needs nothing but Python itself. So it still works when any other part of the program is broken.
"""

import contextlib
import hashlib
import json
import os
import shutil
import time
from collections.abc import Collection, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

#: Where the files are, seen from the folder of the project. Nothing else is ever read or changed here.
FOLDERS = ("server/src/argus", "server/tests", "web/src", "web/public", "docs")
FILES = (
    "README.md",
    "server/.python-version",
    "server/pyproject.toml",
    "server/uv.lock",
    "web/eslint.config.js",
    "web/index.html",
    "web/package-lock.json",
    "web/package.json",
    "web/tsconfig.app.json",
    "web/tsconfig.json",
    "web/tsconfig.node.json",
    "web/vite.config.ts",
)
#: What the interface is built into.
BUILT = "web/dist"
#: How many former states are kept.
KEPT = 30

#: The checksum of each file, by its place in the project.
type State = dict[str, str]


class Damaged(Exception):
    """A former state is not complete, or could not be put in place."""


def digest_of(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def belongs(name: str) -> bool:
    """Whether this is the place of a file of the program."""
    path = PurePosixPath(name)
    if name in FILES:
        return True
    if path.is_absolute() or ".." in path.parts or any(part.startswith(".") for part in path.parts):
        return False
    return any(path.is_relative_to(folder) for folder in (*FOLDERS, BUILT))


def state(root: Path, *, built: bool = True) -> State:
    """The files as they are now. `built`: with the interface as browsers get it."""
    found: State = {}
    for folder in (*FOLDERS, *((BUILT,) if built else ())):
        for place, inner, names in os.walk(root / folder):
            inner[:] = [name for name in inner if not name.startswith(".") and name != "__pycache__"]
            for name in names:
                path = Path(place, name)
                if not name.startswith(".") and path.is_file() and not path.is_symlink():
                    found[path.relative_to(root).as_posix()] = digest_of(path)
    for name in FILES:
        if (root / name).is_file():
            found[name] = digest_of(root / name)
    return dict(sorted(found.items()))


def sources(files: Mapping[str, str]) -> State:
    """Without what is only built from the others."""
    return {name: digest for name, digest in files.items() if not name.startswith(f"{BUILT}/")}


def mark_of(files: Mapping[str, str]) -> str:
    """One checksum for all of them."""
    return hashlib.sha256(json.dumps(sorted(files.items())).encode()).hexdigest()[:24]


def copy(root: Path, target: Path, files: Mapping[str, str]) -> None:
    for name in files:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, target / name)


@dataclass(frozen=True, slots=True)
class Version:
    number: int
    #: What was wanted. Empty if the files were changed in another way, or have never been changed.
    title: str
    at: int
    change_id: str | None
    files: State


class Shelf:
    """Former states of the program. Each file is kept once, under its checksum."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._files = folder / "files"
        self._versions = folder / "versions"

    def _kept(self, digest: str) -> Path:
        return self._files / digest[:2] / digest

    def numbers(self) -> list[int]:
        """Newest first."""
        found = self._versions.glob("*.json") if self._versions.is_dir() else ()
        return sorted((int(path.stem) for path in found if path.stem.isdigit()), reverse=True)

    def version(self, number: int) -> Version:
        try:
            return Version(**json.loads((self._versions / f"{number}.json").read_text("utf-8")))
        except (OSError, ValueError, TypeError) as error:
            raise Damaged(f"version {number}") from error

    def versions(self) -> list[Version]:
        """Those that can be read, the newest first."""
        found = []
        for number in self.numbers():
            with contextlib.suppress(Damaged):
                found.append(self.version(number))
        return found

    def add(self, places: Mapping[str, Path], title: str = "", change_id: str | None = None) -> Version:
        """Keeps a state. `places` says where each of its files is now."""
        files: State = {}
        for name, path in sorted(places.items()):
            digest = digest_of(path)
            kept = self._kept(digest)
            if not kept.is_file():
                kept.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                fresh = kept.with_suffix(".new")
                shutil.copyfile(path, fresh)
                if digest_of(fresh) != digest:
                    raise Damaged(name)
                fresh.replace(kept)
            files[name] = digest
        self._versions.mkdir(parents=True, exist_ok=True, mode=0o700)
        number = max(self.numbers(), default=0) + 1
        version = Version(number, title, time.time_ns() // 1_000_000, change_id, files)
        write(self._versions / f"{number}.json", asdict(version))
        return version

    def now(self, root: Path) -> Version:
        """The state that the project is in. It is kept if it is not known yet."""
        files = state(root)
        known = next((version for version in self.versions() if version.files == files), None)
        return known or self.add({name: root / name for name in files})

    def put(self, root: Path, number: int) -> None:
        """Makes the project what it was then. Raises `Damaged` before anything is changed if a file is missing."""
        wanted = self.version(number).files
        for name, digest in wanted.items():
            kept = self._kept(digest)
            if not belongs(name) or not kept.is_file() or digest_of(kept) != digest:
                raise Damaged(name)
        now = state(root)
        fresh: dict[Path, Path] = {}
        try:
            # Everything is there before anything is replaced: a full disk is noticed in time.
            for name, digest in wanted.items():
                if now.get(name) != digest:
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    fresh[path] = path.with_name(f".{path.name}.new")
                    shutil.copyfile(self._kept(digest), fresh[path])
            for path, new in fresh.items():
                new.replace(path)
        finally:
            for new in fresh.values():
                new.unlink(missing_ok=True)
        gone = [root / name for name in now.keys() - wanted.keys()]
        for path in gone:
            path.unlink()
        for path in (*fresh, *gone):
            # Python tells by the second and the size whether what it has compiled is still right. That is too rough.
            for compiled in path.parent.glob(f"__pycache__/{path.stem}.*.pyc") if path.suffix == ".py" else ():
                compiled.unlink()
        if state(root) != wanted:
            raise Damaged("the files are not as they should be")

    def bytes_of(self, digest: str) -> bytes:
        return self._kept(digest).read_bytes()

    def text_of(self, digest: str | None) -> str:
        """What stands in a file that is kept. Nothing if there is none."""
        return self.bytes_of(digest).decode("utf-8", "replace") if digest else ""

    def tidy(self, needed_numbers: Collection[int] = ()) -> None:
        """Forgets the oldest states, and files that no other one needs."""
        for number in self.numbers()[KEPT:]:
            if number not in needed_numbers:
                (self._versions / f"{number}.json").unlink()
        needed = {digest for version in self.versions() for digest in version.files.values()}
        for path in self._files.glob("*/*") if self._files.is_dir() else ():
            if path.name not in needed:
                path.unlink()


def write(path: Path, content: object) -> None:
    """In one go: nobody ever finds half of it."""
    fresh = path.with_name(f".{path.name}.new")
    fresh.write_text(json.dumps(content, ensure_ascii=False), "utf-8")
    fresh.replace(path)


def read(path: Path) -> dict[str, object] | None:
    try:
        found = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None
