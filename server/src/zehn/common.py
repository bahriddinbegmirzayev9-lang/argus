"""Small helpers used everywhere."""

import re
import secrets
import sqlite3
import time

type Connection = sqlite3.Connection


def new_id() -> str:
    """64 random bits: cannot be guessed, and short enough for an address bar."""
    return secrets.token_hex(8)


def now_ms() -> int:
    return time.time_ns() // 1_000_000


_SECRETS = re.compile(
    r"\bsk-[A-Za-z0-9_\-]{6,}"
    r"|(?i:\bbearer\s+)[A-Za-z0-9._~+/\-]{6,}=*"
    # DeepSeek repeats the end of a wrong key: "****1234".
    r"|\*{3,}[A-Za-z0-9]+"
)


def redact(text: str) -> str:
    """Removes anything that looks like a key before text is logged or shown."""
    return _SECRETS.sub("[secret]", text)


def shorten(text: str, limit: int) -> str:
    """The text on one line, cut at a word."""
    line = " ".join(text.split())
    if len(line) <= limit:
        return line
    cut = line[: limit - 1]
    head, space, _ = cut.rpartition(" ")
    return (head if space and len(head) > limit // 2 else cut).rstrip(" ,.;:") + "…"
