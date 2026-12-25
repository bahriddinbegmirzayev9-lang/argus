"""Which folders the assistant may use, and what is off limits in them.

A model names a file by the label of a folder and the way from there: "work/plan.md". So it neither learns where
things are on this computer nor can it name anything else. Users write where a file really is, like "~/plan.md":
that is understood too, if it is in one of the folders. What a name leads to is looked up on the disk before every
step. Links that lead out of the folder, hidden files, keys, and Argus's own files are always refused.
"""

import os
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ..common import Connection, now_ms
from ..errors import AppError, ErrorCode
from ..schemas import FolderAccess, FolderChange, FolderChoice, NewFolder, OpenFolder

OWN_LABEL = "work"
#: Programs put thousands of files there that nobody has written. Whoever wants one of them has to name the folder.
HEAPS = frozenset({"node_modules", "__pycache__", "site-packages", "venv", "snap"})
#: The user's home folder is called like this, and not by its own name, which is often that of the user.
HOME_LABEL = "home"
_LONGEST_NAME = 200
_MOST_FOLDERS = 30
#: What opens a wallet, or holds passwords and keys. It is not even moved.
_KEYS = re.compile(
    r"\.(?:kdbx?|keys|p12|pfx|jks|keystore)$|^wallet\.dat$|^id_(?:rsa|dsa|ecdsa|ed25519)(?:\.|$)", re.IGNORECASE
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]")


def outside(say: str) -> AppError:
    return AppError(403, ErrorCode.OUTSIDE, say)


@dataclass(frozen=True, slots=True)
class Folder:
    path: Path
    label: str
    access: FolderAccess
    local_only: bool
    own: bool = False
    #: Which files in it always stay as they are, by their way from the folder.
    fixed: Callable[[str], bool] | None = None
    #: Folders in it that the user has opened as well. What they have said about those counts there, and nothing else.
    inner: tuple[Path, ...] = ()
    #: The user's whole home folder.
    home: bool = False

    @property
    def present(self) -> bool:
        """Still there, and still the same folder: nobody has put a link in its place."""
        return self.path.is_dir() and self.path.resolve() == self.path


@dataclass(frozen=True, slots=True)
class Spot:
    """A place in one of the folders. There does not have to be anything."""

    folder: Folder
    path: Path

    @property
    def name(self) -> str:
        """As models call it."""
        inner = self.path.relative_to(self.folder.path).as_posix()
        return self.folder.label if inner == "." else f"{self.folder.label}/{inner}"


class Places:
    def __init__(self, own: Path, protected: Sequence[Path], roots: Sequence[Path] | None = None) -> None:
        #: Argus's own folder for what it makes.
        self.own = own.resolve()
        self._protected = tuple(path.resolve() for path in protected)
        #: Folders can be opened below these places. Of the places themselves, only the first: the user's home folder.
        self._roots = tuple(
            roots or (Path.home().resolve(), Path("/media"), Path("/mnt"), Path("/run/media")),
        )
        self.home = self._roots[0]

    def open(self) -> None:
        self.own.mkdir(parents=True, exist_ok=True, mode=0o700)

    def folders(self, db: Connection) -> list[Folder]:
        rows = {Path(row["path"]): row for row in db.execute("SELECT * FROM folders ORDER BY label")}
        rows = {path: row for path, row in rows.items() if self.may_be_opened(path)}
        opened = [
            Folder(
                path,
                row["label"],
                row["access"],
                bool(row["local_only"]),
                inner=tuple(other for other in rows if other != path and other.is_relative_to(path)),
                home=path == self.home,
            )
            for path, row in rows.items()
        ]
        return [Folder(self.own, OWN_LABEL, "change", local_only=False, own=True), *opened]

    def overview(self, db: Connection) -> list[OpenFolder]:
        return [
            OpenFolder(
                path=str(folder.path),
                label=folder.label,
                access=folder.access,
                local_only=folder.local_only,
                own=folder.own,
                present=folder.present,
            )
            for folder in self.folders(db)
        ]

    # Looking for a place

    def find(self, folders: Sequence[Folder], name: str) -> Spot:
        """What a name leads to, after all links. Raises `AppError` if that is not in one of the folders."""
        known = ", ".join(f"{folder.label}/" for folder in folders)
        if _CONTROL.search(name) or len(name) > 1000:
            raise outside("This is not a proper name for a file.")
        parts = self._from_label(folders, PurePosixPath(name.strip().removeprefix("./")).parts)
        folder = next((f for f in folders if parts and f.label.casefold() == parts[0].casefold()), None)
        if folder is None:
            raise outside(f"Every name begins with one of the folders that are open to you: {known}")
        if ".." in parts:
            raise outside('Names with ".." are not allowed.')
        if any(part.startswith(".") for part in parts[1:]):
            raise AppError(403, ErrorCode.HIDDEN, "Hidden files and folders are off limits.")
        if any(len(os.fsencode(part)) > _LONGEST_NAME for part in parts):
            raise outside("This name is too long.")
        if not folder.present:
            raise AppError(404, ErrorCode.NOT_FOUND, f"The folder {folder.label}/ is not there at the moment.")
        path = folder.path.joinpath(*parts[1:]).resolve()
        self._check(folder, path)
        return Spot(folder, path)

    def _from_label(self, folders: Sequence[Folder], parts: tuple[str, ...]) -> tuple[str, ...]:
        """The same place, named by the folder that it is in, if somebody has written where it really is."""
        if not parts or parts[0] not in ("/", "~"):
            return parts
        place = self.home.joinpath(*parts[1:]) if parts[0] == "~" else Path(*parts)
        around = [folder for folder in folders if place.is_relative_to(folder.path)]
        if not around:
            return parts
        nearest = max(around, key=lambda folder: len(folder.path.parts))
        return (nearest.label, *place.relative_to(nearest.path).parts)

    def _check(self, folder: Folder, path: Path) -> None:
        """Whether a real path is a place in this folder that may be used."""
        if not path.is_relative_to(folder.path):
            raise outside("This leads out of the folders that are open to you.")
        if any(part.startswith(".") for part in path.relative_to(folder.path).parts):
            raise AppError(403, ErrorCode.HIDDEN, "Hidden files and folders are off limits.")
        if not folder.own and self._is_protected(path):
            raise outside("These are Argus's own files.")
        if any(path.is_relative_to(inner) for inner in folder.inner):
            raise outside("The user has opened this folder by itself, and only what they have said about it counts.")
        if _KEYS.search(path.name):
            raise AppError(403, ErrorCode.PROTECTED, "Files that hold keys, passwords or a wallet are off limits.")

    def allows(self, folder: Folder, path: Path) -> bool:
        """The same for something that was found while looking through a folder."""
        try:
            self._check(folder, path.resolve())
        except (AppError, OSError, RuntimeError):
            return False
        return True

    def key_files(self, patience: float = 2.0) -> tuple[list[Path], bool]:
        """Files in the home folder that hold keys or a wallet, and whether there was time to look everywhere."""
        ends, found = time.monotonic() + patience, []
        for place, folders, names in os.walk(self.home):
            folders[:] = [name for name in folders if not name.startswith(".") and name not in HEAPS]
            found += [
                Path(place, name) for name in names if _KEYS.search(name) and not Path(place, name).is_symlink()
            ]
            if time.monotonic() > ends:
                return found, False
        return found, True

    def _is_protected(self, path: Path) -> bool:
        return any(path == kept or path.is_relative_to(kept) for kept in self._protected)

    # What the user opens

    def may_be_opened(self, path: Path) -> bool:
        if path == self.home:
            return not self._is_protected(path)
        for root in self._roots:
            if path != root and path.is_relative_to(root):
                hidden = any(part.startswith(".") for part in path.relative_to(root).parts)
                return not hidden and not self._is_protected(path)
        return False

    def add(self, db: Connection, new: NewFolder) -> Folder:
        path = self._existing(new.path)
        if not self.may_be_opened(path):
            raise outside(str(path))
        if db.execute("SELECT 1 FROM folders WHERE path = ?", (str(path),)).fetchone():
            raise AppError(409, ErrorCode.ALREADY_THERE, str(path))
        used = {folder.label.casefold() for folder in self.folders(db)}
        if len(used) > _MOST_FOLDERS:
            raise AppError(422, ErrorCode.TOO_MANY)
        name = HOME_LABEL if path == self.home else path.name
        wanted = re.sub(r"[\s/\\<>\"]+", " ", _CONTROL.sub("", name)).strip() or "folder"
        label, number = wanted, 2
        while label.casefold() in used:
            label, number = f"{wanted} {number}", number + 1
        db.execute(
            "INSERT INTO folders (path, label, access, local_only, added_at) VALUES (?, ?, ?, ?, ?)",
            (str(path), label, new.access, new.local_only, now_ms()),
        )
        return Folder(path, label, new.access, new.local_only)

    def open_home(self, db: Connection) -> OpenFolder | None:
        """The user's whole home folder, to be changed by any model. Returns what counted there before."""
        everything = FolderChange(access="change", local_only=False)
        before = next((folder for folder in self.overview(db) if Path(folder.path) == self.home), None)
        if before is None:
            self.add(db, NewFolder(path=str(self.home), **everything.model_dump()))
        else:
            change_folder(db, before.path, everything.access, local_only=everything.local_only)
        return before

    @staticmethod
    def _existing(text: str) -> Path:
        try:
            path = Path(text).expanduser().resolve(strict=True)
        except (OSError, RuntimeError):
            raise AppError(404, ErrorCode.NOT_FOUND, text) from None
        if not path.is_dir() or not path.is_absolute():
            raise AppError(422, ErrorCode.INVALID, text)
        return path

    def look_around(self, text: str | None) -> FolderChoice:
        """The folders in one of this computer's, for the user to choose from."""
        path = self._existing(text) if text else self._roots[0]
        inside = [root for root in self._roots if path == root or path.is_relative_to(root)]
        if not inside or (path not in self._roots and not self.may_be_opened(path)):
            raise outside(str(path))
        try:
            found = [entry.name for entry in os.scandir(path) if not entry.name.startswith(".") and entry.is_dir()]
        except PermissionError:
            raise AppError(403, ErrorCode.FORBIDDEN, str(path)) from None
        allowed = [name for name in found if self.may_be_opened((path / name).resolve())]
        return FolderChoice(
            path=str(path),
            parent=None if path in self._roots else str(path.parent),
            folders=sorted(allowed, key=str.casefold),
            allowed=self.may_be_opened(path),
        )


def is_proper(inner: Path) -> bool:
    """Whether a place inside of a folder has a name that can be shown, and that can be found again."""
    return not _CONTROL.search(str(inner)) and all(len(os.fsencode(part)) <= _LONGEST_NAME for part in inner.parts)


def folder_at(db: Connection, path: str) -> OpenFolder:
    row = db.execute("SELECT * FROM folders WHERE path = ?", (path,)).fetchone()
    if row is None:
        raise AppError(404, ErrorCode.NOT_FOUND, path)
    return OpenFolder(
        path=row["path"],
        label=row["label"],
        access=row["access"],
        local_only=bool(row["local_only"]),
        own=False,
        present=Path(row["path"]).is_dir(),
    )


def change_folder(db: Connection, path: str, access: FolderAccess, *, local_only: bool) -> None:
    db.execute("UPDATE folders SET access = ?, local_only = ? WHERE path = ?", (access, local_only, path))


def gives_more(before: OpenFolder, wanted: FolderChange) -> bool:
    """Whether the assistant can do more there afterwards, or more models can read it."""
    rights = ("read", "add", "change")
    return rights.index(wanted.access) > rights.index(before.access) or (before.local_only and not wanted.local_only)


def remove_folder(db: Connection, path: str) -> None:
    db.execute("DELETE FROM folders WHERE path = ?", (path,))


def shown(path: Path) -> str:
    """A path as people write it."""
    home = Path.home()
    return f"~/{path.relative_to(home).as_posix()}" if path.is_relative_to(home) and path != home else str(path)
