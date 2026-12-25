"""Cuts sources into passages: pieces that are short enough to be given to a model, and still make sense."""

import re
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field

from ..schemas import Origin

#: Characters. A passage ends at the first good place after GOOD, and at the latest at MOST.
GOOD = 900
MOST = 1500
#: A new heading starts a new passage, unless the one before it would be shorter than this.
LEAST = 250
#: Whoever is silent for this long has come to the end of a thought. Milliseconds.
_PAUSE = 1500

#: Added by the readers of files to those that have pages.
_PAGE = re.compile(r"^\[Page (\d+)\]$")
_HEADING = re.compile(
    r"^(?:#{1,6}\s+(?P<marked>\S.*)"
    r"|(?P<named>(?:chapter|section|article|part|appendix|глава|раздел|статья|часть|приложение)\s+[\dIVXLC]+\b.{0,100}"
    r"|[\dIVXLC]+\s?-?\s?(?:bob|boʻlim|bo.?lim|modda|qism|ilova|боб|бўлим|модда|қисм|илова)\b.{0,100}))$",
    re.I,
)
_SENTENCE = re.compile(r"(?<=[.!?…;])\s+")
#: The end of a sentence inside a paragraph: what follows does not begin with a small letter.
_NEXT = re.compile(r"[.!?…][\"'»”)\]]*(\s+)(?=[^\sa-zа-яёўқғҳ])")
#: "A. Navoiy", "т. е.", "1. First": no sentence ends there.
_SHORT_WORD = re.compile(r"(?:^|[\s(«])\w{1,2}$")
_ITEM = re.compile(r"^\s*(?:[-*•–]\s|\d{1,3}[.)]\s|\|)")
#: Also "4 500 000" and "2,5"
NUMBER = re.compile(r"\d+(?:[ \u00a0.,'’]\d+)*")
_LONGEST_SENTENCE = 500
#: Shorter than the lines of any paragraph
_SHORT_LINE = 30
_ENDED = re.compile(r"[.!?…][\"'»”)]*$")

_CODE = re.compile(
    r"\.(?:py|pyi|js|mjs|cjs|jsx|ts|tsx|vue|svelte|java|kt|kts|scala|groovy|c|h|cc|cpp|cxx|hpp|hh|cs|go|rs|rb|php|swift"
    r"|m|mm|dart|lua|pl|pm|r|jl|hs|ml|mli|ex|exs|erl|clj|cljs|lisp|el|scm|nim|zig|v|sv|vhd|sol|sh|bash|zsh|fish|ps1"
    r"|bat|sql|css|scss|sass|less|html?|xml|json|jsonc|ya?ml|toml|ini|cfg|conf|env|gradle|cmake|mk|proto|graphql|tf"
    r"|dockerfile|asm|s|f90|f|csv|tsv)$|(?:^|/)(?:dockerfile|makefile|rakefile|gemfile|justfile|procfile)$",
    re.I,
)
_DEFINITION = re.compile(
    r"^\s*(?:(?:export|default|public|private|protected|internal|static|async|abstract|final|sealed|override|inline"
    r"|virtual|unsafe|declare|partial|open|data|pub(?:\([^)]*\))?)\s+)*"
    r"(?:def|class|function\*?|fn|func|fun|interface|trait|struct|enum|type|impl(?:<[^>]*>)?|module|namespace|object"
    r"|record|protocol|extension|sub|macro_rules!|create\s+(?:or\s+replace\s+)?(?:virtual\s+)?"
    r"(?:table|view|index|function|trigger)(?:\s+if\s+not\s+exists)?)"
    r"\s+(?:\([^)]*\)\s*)?([\w.:$]+)",
    re.I,
)


@dataclass(frozen=True, slots=True)
class Piece:
    text: str
    page: int | None = None
    heading: str | None = None
    path: str | None = None
    line: int | None = None
    start_ms: int | None = None
    end_ms: int | None = None
    #: Places in the text, and the moments at which they are said.
    times: tuple[tuple[int, int], ...] = ()
    origin: Origin = "text"


@dataclass(frozen=True, slots=True)
class Said:
    """A sentence or so of a recording."""

    start_ms: int
    end_ms: int
    text: str


@dataclass(slots=True)
class _Cutter:
    """Collects lines until they make a passage."""

    path: str | None = None
    pieces: list[Piece] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    length: int = 0
    page: int | None = None
    heading: str | None = None
    began: tuple[int | None, str | None, int | None] = (None, None, None)

    def close(self) -> None:
        if any(line.strip() for line in self.lines):
            page, heading, line_number = self.began
            self.pieces.append(Piece("".join(self.lines), page, heading, self.path, line_number))
        elif self.lines and self.pieces:  # Only empty lines: they belong to what came before.
            last = self.pieces[-1]
            self.pieces[-1] = Piece(last.text + "".join(self.lines), last.page, last.heading, last.path, last.line)
        self.lines.clear()
        self.length = 0

    def begin(self, line: int | None = None) -> None:
        self.began = (self.page, self.heading, line)

    def add(self, line: str, number: int | None = None) -> None:
        for part in _parts(line):
            if self.length and self.length + len(part) > MOST:
                self.close()
                self.begin(number)
            self.lines.append(part)
            self.length += len(part)


def is_code(name: str) -> bool:
    """Source code and data, where a line that begins with # is a remark and not a heading."""
    return _CODE.search(name) is not None


def cut(text: str, *, paged: bool, chapters: Sequence[tuple[str, int]] = (), path: str | None = None) -> list[Piece]:
    """Pieces that follow each other. Together they are the whole text, apart from the marks of the pages.

    `chapters` are headings with the pages at which they begin, if the file has a list of them.
    """
    cutter = _Cutter(path)
    starts = [page for _, page in chapters]
    in_code = False
    numbered = path is not None
    if numbered:
        cutter.begin(1)
    for number, line in enumerate(text.splitlines(keepends=True), 1):
        at = number if numbered else None
        bare = line.strip()
        if paged and (mark := _PAGE.match(bare)):
            cutter.close()
            cutter.page = int(mark[1])
            if chapters and (known := bisect_right(starts, cutter.page)):
                cutter.heading = chapters[known - 1][0]
            cutter.begin(at)
            continue
        if bare.startswith(("```", "~~~")):
            in_code = not in_code
        title = None if in_code or chapters else _HEADING.match(bare)
        if title:
            if cutter.length >= LEAST:
                cutter.close()
            cutter.heading = _words_of(title) or cutter.heading
            if not cutter.length or cutter.began[1] is None:
                cutter.begin(at if not cutter.length else cutter.began[2])
        elif cutter.length >= GOOD and not bare:
            cutter.lines.append(line)
            cutter.close()
            cutter.begin(number + 1 if numbered else None)
            continue
        cutter.add(line, at)
    cutter.close()
    return cutter.pieces


def _words_of(title: re.Match[str]) -> str:
    return str(title["marked"] or title["named"]).strip(" #*_")[:160]


def heading_in(text: str) -> str | None:
    """The last heading in a text."""
    titles = (_HEADING.match(line.strip()) for line in reversed(text.splitlines()))
    return next((words for title in titles if title and (words := _words_of(title))), None)


def cut_code(text: str, path: str | None = None) -> list[Piece]:
    """Like `cut`, for source code: between definitions if possible, with the name of the one it is in."""
    cutter = _Cutter(path)
    cutter.begin(1)
    lines = text.splitlines(keepends=True)
    named = False
    for number, line in enumerate(lines, 1):
        definition = _DEFINITION.match(line)
        # A definition that stands at the margin, or after an empty line, is a good place to begin anew.
        if cutter.length >= GOOD // 2 and line.strip() and not line[0].isspace() and _is_blank(lines, number - 2):
            cutter.close()
            named = False
            cutter.begin(number)
        elif cutter.length >= GOOD and not line.strip():
            cutter.lines.append(line)
            cutter.close()
            named = False
            cutter.begin(number + 1)
            continue
        if definition:
            cutter.heading = definition[1].strip(".:")[:160]
            if not named:
                cutter.began = (None, cutter.heading, cutter.began[2])
            named = True
        cutter.add(line, number)
    cutter.close()
    return cutter.pieces


def _is_blank(lines: Sequence[str], index: int) -> bool:
    return 0 <= index < len(lines) and not lines[index].strip()


def cut_speech(said: Sequence[Said]) -> list[Piece]:
    """A recording: each passage is a paragraph that ends with a sentence, or where the speaker paused."""
    pieces: list[Piece] = []
    text = ""
    times: list[tuple[int, int]] = []
    for index, one in enumerate(said):
        words = " ".join(one.text.split())
        if not words:
            continue
        text += " " if text else ""
        times.append((len(text), one.start_ms))
        text += words
        following = said[index + 1] if index + 1 < len(said) else None
        paused = following is not None and following.start_ms - one.end_ms >= _PAUSE
        ended = _ENDED.search(words) is not None
        if (
            following is None
            or (len(text) >= GOOD and (ended or paused))
            or (len(text) >= LEAST and paused and ended)
            or len(text) + len(following.text) > MOST
        ):
            pieces.append(
                Piece(
                    text + "\n",
                    start_ms=times[0][1],
                    end_ms=one.end_ms,
                    times=tuple(times),
                    origin="heard",
                )
            )
            text, times = "", []
    return pieces


def _parts(line: str) -> list[str]:
    """A line, or the pieces of one that is too long: cut between sentences, between words, or anywhere."""
    if len(line) <= MOST:
        return [line]
    parts: list[str] = []
    rest = line
    while len(rest) > MOST:
        ends = [m.end() for m in _SENTENCE.finditer(rest, LEAST, MOST)]
        end = ends[-1] if ends else rest.rfind(" ", LEAST, MOST) + 1 or MOST
        parts.append(rest[:end])
        rest = rest[end:]
    return [*parts, rest]


def sentences(text: str, *, code: bool = False) -> list[tuple[int, int]]:
    """Where the sentences of a passage begin and end, without headings. In source code every line counts as one."""
    blocks: list[tuple[int, int]] = []
    start = place = 0
    fenced = False

    def close(end: int) -> None:
        if text[start:end].strip():
            blocks.append((start, end))

    before = ""
    for line in text.splitlines(keepends=True):
        bare_line = line.strip()
        fence = bare_line.startswith(("```", "~~~"))
        title = not code and not fenced and _HEADING.match(bare_line) is not None
        # The lines of a paragraph can be broken anywhere, but these begin something new.
        if code or fenced or fence or title or not bare_line or _ITEM.match(line) or _complete(before, bare_line):
            close(place)
            start = place
        before = bare_line
        place += len(line)
        if fence or title or not bare_line:
            start = place  # Nothing that says something by itself
            fenced ^= fence
    close(place)
    if code:
        return [_tight(text, *block) for block in blocks]
    return [_tight(text, *part) for block in blocks for part in _in_sentences(text, *block)]


def _complete(line: str, following: str) -> bool:
    """
    Whether a line ends something although no mark says so, like a title that is typed above a text. The lines of a
    paragraph that was only broken to fit a page are about equally long.
    """
    return (
        line[-1:].isalnum()
        and following.lstrip("\"'«“(")[:1].isupper()
        and (len(line) < _SHORT_LINE or len(line) * 1.6 < len(following))
    )


def _in_sentences(text: str, start: int, end: int) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    for match in _NEXT.finditer(text, start, end):
        if match[0][0] != "." or not _SHORT_WORD.search(text[start : match.start()][-4:]):
            found.append((start, match.start(1)))
            start = match.end()
    while end - start > _LONGEST_SENTENCE:  # Speech is sometimes written down without any marks.
        middle = max(text.rfind(mark, start, start + _LONGEST_SENTENCE - 100) for mark in (", ", " "))
        if middle <= start:
            break
        found.append((start, middle + 1))
        start = middle + 1
    return [*found, (start, end)] if text[start:end].strip() else found


def _tight(text: str, start: int, end: int) -> tuple[int, int]:
    part = text[start:end]
    return start + len(part) - len(part.lstrip()), end - len(part) + len(part.rstrip())
