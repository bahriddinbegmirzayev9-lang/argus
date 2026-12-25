"""Reads one untrusted file in a process of its own.

Parsers for documents and images are a common way into a computer, so they do not run inside the server.
This process gets the file on its input and answers on its output: one line of JSON, then the bytes of the
pictures if there are any. It has no secrets in its environment, cannot write files, and is limited in
memory and time. How far it is with a long file it says on its error output.
"""

import io
import json
import resource
import sys
import zipfile
from dataclasses import asdict
from typing import Any, BinaryIO, Literal

from argus.errors import ErrorCode
from argus.files.archives import open_zip, read_tar, read_zip
from argus.files.books import CONTAINER, is_fb2, read_epub, read_fb2
from argus.files.html import read_page
from argus.files.kinds import HEAD, recognise
from argus.files.office import SLIDES_PART, WORD_PART, read_slides, read_word
from argus.files.pdf import read_pdf
from argus.files.pictures import read_picture
from argus.files.plain import read_plain
from argus.files.reading import COUNT, Text, Unreadable, tidy

#: attachment: a file for a message. source: something to learn from. page: a web page.
type Task = Literal["attachment", "source", "page"]

MEMORY = {"attachment": 2 * 1024**3, "source": 3 * 1024**3, "page": 1024**3}
SECONDS = {"attachment": 60, "source": 1800, "page": 60}

#: Characters that are kept.
KEEP = {"attachment": 1_000_000, "source": 8_000_000, "page": 2_000_000}

type Found = tuple[dict[str, Any], bytes]


def read(data: bytes) -> Found:
    """A file for a message. Decides by content, never by the file's name."""
    if not data:
        raise Unreadable(ErrorCode.FILE_EMPTY)
    if recognise(data[:HEAD]) == "picture":
        return read_picture(data)
    found = _read(io.BytesIO(data), "attachment")
    if found.files:
        raise Unreadable(ErrorCode.FILE_UNSUPPORTED)
    found.pictures = []
    header = _header(found, KEEP["attachment"])
    return {name: header[name] for name in ("kind", "media_type", "pages", "text", "text_chars")}, b""


def read_source(file: BinaryIO, task: Task, charset: str | None = None, within: str = "") -> Found:
    """Something to learn from, with all that is known about it."""
    head = file.read(HEAD)
    if not head:
        raise Unreadable(ErrorCode.FILE_EMPTY)
    file.seek(0)
    if recognise(head) == "picture":
        return read_picture(file.read())
    found = _read(file, task, charset, within)
    # The pictures of a document follow the header, one after the other.
    pictures, found.pictures = found.pictures, []
    header = _header(found, KEEP[task], pictures=bool(pictures))
    return header | {"pictures": [len(data) for data in pictures]}, b"".join(pictures)


def _read(file: BinaryIO, task: Task, charset: str | None = None, within: str = "") -> Text:
    head = file.read(HEAD)
    file.seek(0)
    kind = recognise(head)
    if kind == "pdf":
        return read_pdf(file.read(), scans=task != "attachment")
    if kind == "archive":
        return _archive(file, head, within, pictures=task == "source")
    if kind != "text":
        raise Unreadable(ErrorCode.FILE_UNSUPPORTED)
    data = file.read()
    if is_fb2(head):
        return read_fb2(data)
    start = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if task == "page" or (task == "source" and start.startswith((b"<!doctype html", b"<html"))):
        return read_page(data, charset)
    return read_plain(data)


def _archive(file: BinaryIO, head: bytes, within: str, *, pictures: bool) -> Text:
    buffered = file if isinstance(file, io.BufferedIOBase) else io.BytesIO(file.read())
    if not head.startswith(b"PK"):
        return read_tar(buffered, within)
    with open_zip(buffered) as archive:
        names = set(archive.namelist())
        if WORD_PART in names:
            return read_word(archive, pictures=pictures)
        if SLIDES_PART in names:
            return read_slides(archive, pictures=pictures)
        if CONTAINER in names:
            return read_epub(archive)
        if "[Content_Types].xml" in names or "mimetype" in names:
            raise Unreadable(ErrorCode.FILE_UNSUPPORTED)  # A spreadsheet or the like.
        if len(names) == 1 and next(iter(names)).lower().endswith(".fb2"):
            return read_fb2(archive.read(next(iter(names))))
        return read_zip(archive, within)


def _header(found: Text, keep: int, *, pictures: bool = False) -> dict[str, Any]:
    text = tidy(found.text)
    if not text and not found.files and not found.empty and not pictures:
        raise Unreadable(ErrorCode.FILE_NO_TEXT if found.pages else ErrorCode.FILE_EMPTY)
    length = len(text) or sum(len(file.text) for file in found.files)
    return asdict(found) | {
        "kind": "repository" if found.files else "document",
        "text": text[:keep],
        "text_chars": min(length, COUNT),
    }


def main() -> None:
    task: Task = sys.argv[1] if len(sys.argv) > 1 else "attachment"  # type: ignore[assignment]
    charset, within = (*sys.argv[2:4], "", "")[:2]
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY[task], MEMORY[task]))
    resource.setrlimit(resource.RLIMIT_CPU, (SECONDS[task], SECONDS[task]))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    payload = b""
    source = sys.stdin.buffer
    try:
        if task == "attachment":
            found, payload = read(source.read())
        else:
            file = source if source.seekable() else io.BytesIO(source.read())
            found, payload = read_source(file, task, charset or None, within)
    except Unreadable as error:
        found = {"error": error.code.value}
    except MemoryError:
        found = {"error": ErrorCode.FILE_TOO_LARGE.value}
    except zipfile.BadZipFile:
        found = {"error": ErrorCode.FILE_DAMAGED.value}
    except Exception:
        found = {"error": ErrorCode.FILE_DAMAGED.value}
    sys.stdout.buffer.write(json.dumps(found).encode() + b"\n" + payload)


if __name__ == "__main__":
    main()
