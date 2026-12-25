"""Reads repositories and other archives of source code: the text files in them, without what only machines read."""

import io
import re
import tarfile
import zipfile
from collections.abc import Iterator
from pathlib import PurePosixPath

from ..errors import ErrorCode
from .plain import decode_text
from .reading import CodeFile, Text, Unreadable, clean, progress, word_set

MEDIA_TYPE = "application/x-repository"

MOST_FILES = 4000
MOST_CHARS = 6_000_000
_LARGEST_FILE = 400_000
_MOST_ENTRIES = 200_000
#: How many names of files that were left out are worth telling.
_NAMED = 20

_FOREIGN = word_set("""
    .git .hg .svn node_modules bower_components vendor third_party 3rdparty dist build out target .next .nuxt
    __pycache__ .venv venv env site-packages .tox .mypy_cache .pytest_cache .idea .vscode coverage
    .gradle Pods DerivedData .terraform
""")
_GENERATED = re.compile(
    r"(?:^|/)(?:package-lock\.json|yarn\.lock|pnpm-lock\.yaml|bun\.lockb?|poetry\.lock|uv\.lock|Cargo\.lock|"
    r"composer\.lock|Gemfile\.lock|go\.sum|flake\.lock)$|\.min\.(?:js|css)$|\.(?:map|snap|pb\.go|lock)$"
)
_BINARY = re.compile(
    r"\.(?:png|jpe?g|gif|webp|avif|ico|bmp|tiff?|psd|woff2?|ttf|otf|eot|mp[34]|m4a|wav|ogg|webm|mov|avi|zip|gz|tgz|"
    r"bz2|xz|zst|7z|rar|jar|war|class|exe|dll|so|dylib|a|o|obj|bin|dat|db|sqlite3?|pyc|wasm|pdf|docx?|xlsx?|pptx?|"
    r"onnx|pt|pth|safetensors|gguf|npy|npz|parquet|pkl)$",
    re.I,
)
#: Data that is text only by accident. A few lines of it say as much as all of it.
_DATA = re.compile(r"\.(?:csv|tsv|jsonl|ndjson|geojson|svg|po|xliff?|srt|vtt|ipynb|log)$", re.I)
_FIRST = re.compile(r"(?:^|/)readme[^/]*$", re.I)
_PROSE = re.compile(r"\.(?:md|mdx|markdown|rst|adoc|txt)$|(?:^|/)docs?/", re.I)


class _Collector:
    def __init__(self) -> None:
        self.files: list[CodeFile] = []
        self.skipped: dict[str, list[str]] = {}
        self.counts: dict[str, int] = {}

    def skip(self, why: str, path: str) -> None:
        self.counts[why] = self.counts.get(why, 0) + 1
        names = self.skipped.setdefault(why, [])
        if len(names) < _NAMED:
            names.append(path)


def read_tar(source: io.BufferedIOBase, within: str = "") -> Text:
    try:
        with tarfile.open(fileobj=source, mode="r:*") as archive:
            found = _collect(_from_tar(archive), within)
            # Git writes the commit into the archives that it makes.
            commit = str(archive.pax_headers.get("comment", ""))
            found.version = commit if re.fullmatch(r"[0-9a-f]{40,64}", commit) else None
            return found
    except (tarfile.TarError, EOFError, OSError, zipfile.BadZipFile):
        raise Unreadable(ErrorCode.FILE_DAMAGED) from None


def read_zip(archive: zipfile.ZipFile, within: str = "") -> Text:
    return _collect(_from_zip(archive), within)


type _Entry = tuple[str, int, "_Reader"]


class _Reader:
    """Reads one file of an archive, and only when it is wanted."""

    def __init__(self, archive: tarfile.TarFile | zipfile.ZipFile, entry: tarfile.TarInfo | zipfile.ZipInfo) -> None:
        self._archive, self._entry = archive, entry

    def __call__(self) -> bytes:
        if isinstance(self._archive, tarfile.TarFile):
            assert isinstance(self._entry, tarfile.TarInfo)  # noqa: S101
            file = self._archive.extractfile(self._entry)
            return file.read(_LARGEST_FILE + 1) if file else b""
        assert isinstance(self._entry, zipfile.ZipInfo)  # noqa: S101
        with self._archive.open(self._entry) as content:
            return content.read(_LARGEST_FILE + 1)


def _from_tar(archive: tarfile.TarFile) -> Iterator[_Entry]:
    for entry in archive:
        if entry.isfile():  # No links: they could point anywhere.
            yield entry.name, entry.size, _Reader(archive, entry)


def _from_zip(archive: zipfile.ZipFile) -> Iterator[_Entry]:
    for entry in archive.infolist():
        if entry.flag_bits & 1:
            raise Unreadable(ErrorCode.FILE_LOCKED)
        if not entry.is_dir():
            yield entry.filename, entry.file_size, _Reader(archive, entry)


def _collect(entries: Iterator[_Entry], within: str) -> Text:
    """`within` is a folder, below the one that everything is in. Nothing outside of it is read."""
    found = _Collector()
    wanted = PurePosixPath(within).parts
    for number, (name, size, read) in enumerate(entries):
        if number >= _MOST_ENTRIES:
            raise Unreadable(ErrorCode.FILE_TOO_LARGE)
        if number % 500 == 499:
            progress(0, 0)  # Only a sign of life: how many there are is not known.
        path = PurePosixPath(name.replace("\\", "/"))
        if wanted and path.parts[1 : len(wanted) + 1] != wanted:
            continue
        if _FOREIGN.intersection(path.parts[:-1]) or path.name.startswith("._"):
            found.skip("foreign", str(path))
        elif _GENERATED.search(str(path)):
            found.skip("generated", str(path))
        elif _BINARY.search(path.name):
            found.skip("binary", str(path))
        elif size > (_LARGEST_FILE if not _DATA.search(path.name) else 20_000):
            found.skip("too_large", str(path))
        else:
            text = decode_text(read())
            if text is None:
                found.skip("binary", str(path))
            elif text.strip():
                found.files.append(CodeFile(str(path), clean(text).rstrip() + "\n"))
    if not found.files:
        raise Unreadable(ErrorCode.FILE_UNSUPPORTED if not found.counts else ErrorCode.FILE_NO_TEXT)
    root = _common_root([file.path for file in found.files])
    for file in found.files:
        file.path = file.path.removeprefix(root)
    names = {why: [name.removeprefix(root) for name in names] for why, names in found.skipped.items()}
    kept = _most_useful(found.files)
    left_out = len(found.files) - len(kept)
    if left_out:
        known = {file.path for file in kept}
        names["too_many"] = [file.path for file in found.files if file.path not in known][:_NAMED]
        found.counts["too_many"] = left_out
    return Text(
        MEDIA_TYPE,
        "",
        title=root.strip("/") or None,
        files=kept,
        skipped=names,
        skipped_count=found.counts,
    )


def _common_root(paths: list[str]) -> str:
    """The folder that everything is in, as in the archives that GitHub makes."""
    first = {path.partition("/")[0] for path in paths if "/" in path}
    return f"{first.pop()}/" if len(first) == 1 and all("/" in path for path in paths) else ""


def _most_useful(files: list[CodeFile]) -> list[CodeFile]:
    """All files, or if there are too many, first those that explain something and those near the top."""

    def rank(file: CodeFile) -> tuple[int, int, str]:
        kind = 0 if _FIRST.search(file.path) else 1 if _PROSE.search(file.path) else 2
        tests = 1 if re.search(r"(?:^|/)(?:tests?|spec|examples?|fixtures?)(?:/|$)", file.path, re.I) else 0
        return kind + 2 * tests, file.path.count("/"), file.path

    room = MOST_CHARS
    kept: list[CodeFile] = []
    for file in sorted(files, key=rank):
        room -= len(file.text)
        if room < 0 or len(kept) >= MOST_FILES:
            break
        kept.append(file)
    order = {id(file): place for place, file in enumerate(files)}
    top = [file for file in kept if _FIRST.search(file.path) and "/" not in file.path]
    rest = [file for file in kept if file not in top]
    return top + sorted(rest, key=lambda file: order[id(file)])


def open_zip(source: io.BufferedIOBase) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(source)
    except zipfile.BadZipFile:
        raise Unreadable(ErrorCode.FILE_DAMAGED) from None
