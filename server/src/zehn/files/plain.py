"""Reads files that are only text."""

import re

from ..errors import ErrorCode
from .reading import Text, Unreadable


def decode_text(data: bytes) -> str | None:
    """The text of a file, or None if it is not text at all."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    if b"\x00" in data[:65536]:
        return None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = _legacy(data)
    odd = sum(char < " " and char not in "\n\r\t\f\x1b" for char in text[:65536])
    return None if odd > max(8, len(text[:65536]) / 100) else text


def read_plain(data: bytes) -> Text:
    text = decode_text(data)
    if text is None:
        raise Unreadable(ErrorCode.FILE_UNSUPPORTED)
    return Text("text/plain", text)


def _legacy(data: bytes) -> str:
    """Older files: Windows-1251 for Cyrillic, otherwise Windows-1252.

    Read as Cyrillic, a Western text such as "déjà" has single letters between Latin ones ("dйjа"), while a
    real Cyrillic text has whole words.
    """
    text = data.decode("cp1251", "replace")
    words = len(re.findall(r"[\u0400-\u04ff]{2}", text))
    mixed = len(re.findall(r"[A-Za-z][\u0400-\u04ff]|[\u0400-\u04ff][A-Za-z]", text))
    return text if words > mixed else data.decode("cp1252", "replace")
