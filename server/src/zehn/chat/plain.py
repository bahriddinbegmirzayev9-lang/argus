"""Markdown without its marks, for one line of a list or of search results."""

import re
from collections.abc import Callable

_RULES: tuple[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]], ...] = (
    # The fences go, the code stays.
    (re.compile(r"^[ \t]*(?:```|~~~).*$", re.MULTILINE), ""),
    # The line below the head of a table, and lines that only divide.
    (re.compile(r"^[ \t|:*_-]{3,}$", re.MULTILINE), ""),
    # Headings, quotes and list marks.
    (re.compile(r"^[ \t]*(?:#{1,6} |> ?|[-*+] )+", re.MULTILINE), ""),
    # The cells of a table's row follow each other like the parts of a sentence.
    (
        re.compile(r"^[ \t]*\|.*$", re.MULTILINE),
        lambda row: ", ".join(filter(None, map(str.strip, row[0].split("|")))),
    ),
    # Links and pictures keep their text.
    (re.compile(r"!?\[([^\]\n]{0,300})\]\([^)\s]{0,2000}\)"), r"\1"),
    # Bold, italic, struck out and code. Not inside words: 2*3*4 and snake_case_names stay as they are.
    (re.compile(r"(?<![\w*])(\*{1,3})(?=\S)([^*\n]{1,300})(?<=\S)\1(?![\w*])"), r"\2"),
    (re.compile(r"(?<!\w)(_{1,3})(?=\S)([^_\n]{1,300})(?<=\S)\1(?!\w)"), r"\2"),
    (re.compile(r"~~(?=\S)([^~\n]{1,300})(?<=\S)~~"), r"\1"),
    (re.compile(r"(`{1,2})([^`\n]{1,300})\1"), r"\2"),
    # Formulas lose their brackets.
    (re.compile(r"\\[()\[\]]|\$\$"), ""),
)


def plain(markdown: str) -> str:
    for pattern, replacement in _RULES:
        markdown = pattern.sub(replacement, markdown)
    return markdown
