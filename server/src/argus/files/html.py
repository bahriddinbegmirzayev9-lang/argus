"""Reads web pages, and the chapters of electronic books, which are web pages too.

Of a whole page only the article is wanted, not the menus around it. The result is Markdown, because headings,
lists, tables and code mean something to a reader as well as to a model.
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin

from ..errors import ErrorCode
from .reading import Text, Unreadable, line, tidy, word_set

MEDIA_TYPE = "text/html"
type Pictures = Callable[[str], str]
_DEEPEST = 200
_MOST_LINKS = 3000

_VOID = word_set("""
    area base br col embed hr img input link meta param source track wbr
""")
_SILENT = word_set("""
    script style noscript template iframe object canvas svg audio video select button textarea input dialog
""")
_BLOCK = word_set("""
    address article aside blockquote body center dd details div dl dt fieldset figcaption figure footer form h1 h2 h3
    h4 h5 h6 header hgroup hr html li main menu nav ol p pre section summary table tbody td tfoot th thead tr ul
""")
#: What a new element of this kind ends, if it is still open, and what it looks no further than.
_ENDS: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "li": (frozenset({"li"}), frozenset({"ul", "ol", "menu"})),
    "dt": (frozenset({"dt", "dd"}), frozenset({"dl"})),
    "dd": (frozenset({"dt", "dd"}), frozenset({"dl"})),
    "tr": (frozenset({"tr", "td", "th"}), frozenset({"table"})),
    "td": (frozenset({"td", "th"}), frozenset({"tr", "table"})),
    "th": (frozenset({"td", "th"}), frozenset({"tr", "table"})),
    "tbody": (frozenset({"thead", "tbody", "tr", "td", "th"}), frozenset({"table"})),
}
_AROUND = frozenset({"nav", "footer", "aside", "form"})
_AROUND_ROLES = frozenset({"navigation", "banner", "contentinfo", "complementary", "search", "dialog", "menu"})
#: Names that sites give to what is not the article.
_AROUND_NAMES = re.compile(
    r"(?:^|[\s_-])(?:nav(?:bar|igation|box)?|menu|side-?bar|foot(?:er)?|breadcrumbs?|comments?|cookies?|consent|"
    r"share|sharing|social|related|recommend\w*|promo|advert\w*|ads?|sponsor\w*|subscribe|newsletter|popup|modal|"
    r"pagination|pager|toc|table-of-contents|skip-?link|edit-?section|mw-editsection|noprint|reflist|headerlink|"
    r"visually-hidden|sr-only|screen-reader-text)(?:$|[\s_-])",
    re.I,
)
_SPACES = re.compile(r"[ \t\n\f]+")


@dataclass(slots=True)
class Node:
    tag: str
    attributes: dict[str, str]
    parent: "Node | None" = None
    children: "list[Node | str]" = field(default_factory=list)

    def walk(self) -> "Iterator[Node]":
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def find(self, *tags: str) -> "Node | None":
        return next((node for node in self.walk() if node.tag in tags), None)

    def words(self) -> str:
        return " ".join("".join(self._strings()).split())

    def _strings(self) -> "Iterator[str]":
        for child in self.children:
            if isinstance(child, str):
                yield child
            else:
                edge = " " if child.tag == "br" or child.tag in _BLOCK else ""
                yield edge
                yield from child._strings()
                yield edge


class _Builder(HTMLParser):
    """Builds a tree the way browsers do, as far as it matters for the text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("html", {})
        self._open = [self.root]

    def handle_starttag(self, tag: str, attributes: list[tuple[str, str | None]]) -> None:
        if tag == "html":
            self.root.attributes |= {name: value or "" for name, value in attributes}
            return
        tag = tag.rpartition(":")[2] or tag
        if tag in _ENDS:
            self._end(*_ENDS[tag])
        elif tag in _BLOCK:
            self._end(frozenset({"p"}), frozenset({"button", "td", "th", "li", "div", "section", "article"}))
        node = Node(tag, {name: value or "" for name, value in attributes}, self._open[-1])
        self._open[-1].children.append(node)
        if tag not in _VOID and len(self._open) < _DEEPEST:
            self._open.append(node)

    def handle_startendtag(self, tag: str, attributes: list[tuple[str, str | None]]) -> None:
        # Books write empty elements like this: "<a id='x'/>". Web pages hardly ever do.
        self.handle_starttag(tag, attributes)
        if self._open[-1].tag == (tag.rpartition(":")[2] or tag) and len(self._open) > 1:
            self._open.pop()

    def handle_endtag(self, tag: str) -> None:
        tag = tag.rpartition(":")[2] or tag
        for index in range(len(self._open) - 1, 0, -1):
            if self._open[index].tag == tag:
                del self._open[index:]
                return
            if self._open[index].tag in ("table", "td", "th") and tag not in ("table", "tr", "tbody", "thead"):
                return

    def handle_data(self, data: str) -> None:
        self._open[-1].children.append(data)

    def _end(self, tags: frozenset[str], limits: frozenset[str]) -> None:
        for index in range(len(self._open) - 1, 0, -1):
            tag = self._open[index].tag
            if tag in limits:
                return
            if tag in tags:
                # The outermost of them: a new row ends the cell and the row around it.
                while index > 1 and self._open[index - 1].tag in tags:
                    index -= 1
                del self._open[index:]
                return


def parse(markup: str) -> Node:
    builder = _Builder()
    builder.feed(markup)
    builder.close()
    return builder.root


# Choosing the article


def _hidden(node: Node) -> bool:
    given = node.attributes
    style = given.get("style", "").replace(" ", "").lower()
    return "hidden" in given or given.get("aria-hidden") == "true" or "display:none" in style


def _is_around(node: Node, *, inside: bool) -> bool:
    given = node.attributes
    if node.tag in _AROUND or given.get("role", "") in _AROUND_ROLES:
        # Within an article an aside is a remark that belongs to it.
        return node.tag != "aside" or not inside
    if node.tag in ("body", "main", "article", "html", "h1", "code", "pre"):
        return False
    return _AROUND_NAMES.search(f"{given.get('class', '')} {given.get('id', '')}") is not None


def _prune(node: Node, *, strict: bool, inside: bool = False, silent: frozenset[str] = _SILENT) -> None:
    """Takes out what is never shown, and with `strict` also what usually stands around an article."""
    kept: list[Node | str] = []
    inside = inside or node.tag in ("article", "main")
    for child in node.children:
        if isinstance(child, Node):
            if child.tag in silent or (_hidden(child) and child.find("annotation") is None):
                continue
            if strict and _is_around(child, inside=inside):
                continue
            # In code, "comment" is a colour.
            _prune(child, strict=strict and child.tag not in ("pre", "code"), inside=inside, silent=silent)
        kept.append(child)
    node.children = kept


def _weigh(node: Node, weights: dict[int, float], in_link: bool = False) -> float:
    """How much running text an element holds. Text of links counts against it, because menus consist of them."""
    linked = in_link or node.tag == "a"
    total = 0.0
    for child in node.children:
        if isinstance(child, Node):
            total += _weigh(child, weights, linked)
        else:
            total += len(child.strip()) * (-0.3 if linked else 1.0)
    weights[id(node)] = total
    return total


def _article(body: Node) -> Node:
    """The smallest element that holds nearly all of the text."""
    weights: dict[int, float] = {}
    _weigh(body, weights)
    named = [
        node
        for node in body.walk()
        if node.tag in ("article", "main")
        or node.attributes.get("itemprop") == "articleBody"
        or node.attributes.get("role") == "main"
    ]
    best = max(named, key=lambda node: weights[id(node)], default=body)
    current = best if weights[id(best)] >= 0.4 * weights[id(body)] else body
    while True:
        inner = [child for child in current.children if isinstance(child, Node) and child.tag not in ("p", "pre")]
        heaviest = max(inner, key=lambda node: weights[id(node)], default=None)
        if heaviest is None or weights[id(heaviest)] < 0.85 * weights[id(current)] or heaviest.tag not in _BLOCK:
            return current
        current = heaviest


# Writing it as Markdown


class _Writer:
    """`pictures` gives the mark for a picture, by its address. Without it only descriptions are written."""

    def __init__(self, *, pages: bool = False, pictures: Pictures | None = None) -> None:
        self._parts: list[str] = []
        self._line = ""
        #: Books mark where the pages of the printed edition begin.
        self._pages = pages
        self._pictures = pictures

    def text(self) -> str:
        self._break()
        return "\n\n".join(self._parts)

    def _break(self, prefix: str = "") -> None:
        text = "\n".join(" ".join(part.split()) for part in self._line.split("\n")).strip()
        self._line = ""
        if text:
            self._parts.append(prefix + text)

    def _nested(self, node: Node) -> str:
        inner = _Writer(pages=self._pages, pictures=self._pictures)
        inner.children(node)
        return inner.text()

    def children(self, node: Node) -> None:
        before = ""
        for child in node.children:
            if isinstance(child, str):
                self._line += _SPACES.sub(" ", child)
                before = ""
                continue
            if child.tag == before == "a":
                self._line += " "  # Links in a row are kept apart only by how the page looks.
            self.element(child)
            before = child.tag

    def element(self, node: Node) -> None:
        tag, given = node.tag, node.attributes
        if self._pages and (page := _page_of(node)):
            self._break()
            self._parts.append(f"[Page {page}]")
            if given.get("title") or given.get("aria-label"):
                return
        if re.fullmatch("h[1-6]", tag):
            self._break()
            title = node.words().removesuffix("¶").removesuffix("#").strip()
            if title:
                self._parts.append("#" * int(tag[1]) + " " + title)
        elif tag == "br":
            self._line += "\n"
        elif tag == "pre":
            self._break()
            self._code(node)
        elif tag in ("ul", "ol", "menu"):
            self._break()
            self._list(node)
        elif tag == "table":
            self._break()
            self._table(node)
        elif tag == "blockquote":
            self._break()
            if quoted := self._nested(node):
                self._parts.append("\n".join(f"> {row}".rstrip() for row in quoted.split("\n")))
        elif tag == "dt":
            self._break()
            self._line = f"**{node.words()}**" if node.words() else ""
            self._break()
        elif tag in ("img", "image"):
            alt = " ".join(given.get("alt", "").split())
            if len(alt) > 12:
                self._line += f" [Picture: {alt[:300]}] "
            address = given.get("src") or given.get("href") or given.get("xlink:href")
            if self._pictures and address and (mark := self._pictures(address)):
                self._break()
                self._parts.append(mark)
        elif tag in ("code", "kbd", "samp"):
            inner = "".join(_raw(node)).strip()
            self._line += f"`{inner}`" if inner and "`" not in inner else inner
        elif tag == "math" or "katex" in given.get("class", "").split() or tag.startswith("mjx"):
            self._line += _formula(node)
        elif tag in _BLOCK:
            self._break()
            self.children(node)
            self._break()
        else:
            self.children(node)

    def _code(self, node: Node) -> None:
        code = "".join(_raw(node)).strip("\n").rstrip()
        if not code.strip():
            return
        names = " ".join(n.attributes.get("class", "") for n in (node, node.parent, node.find("code")) if n)
        language = re.search(r"(?:language|lang|highlight-source|highlight)-([\w+#-]+)", names)
        fence = "~~~" if "```" in code else "```"
        self._parts.append(f"{fence}{language[1] if language else ''}\n{code}\n{fence}")

    def _list(self, node: Node) -> None:
        rows: list[str] = []
        items = [child for child in node.children if isinstance(child, Node)]
        for number, item in enumerate(items, 1):
            inner = self._nested(item) if item.tag == "li" else _Writer.of(item, pictures=self._pictures)
            if inner:
                mark = f"{number}. " if node.tag == "ol" else "- "
                # Lines that belong to an entry are moved in, so that they stay a part of it.
                rows.append(mark + re.sub(r"\n+", "\n" + " " * len(mark), inner))
        if rows:
            self._parts.append("\n".join(rows))

    def _table(self, node: Node) -> None:
        rows = []
        for row in _rows(node):
            cells = [child for child in row.children if isinstance(child, Node) and child.tag in ("td", "th")]
            rows.append([" ".join(self._nested(cell).split()).replace("|", "\\|") for cell in cells])
        rows = [row for row in rows if any(row)]
        if not rows:
            return
        if max(map(len, rows)) == 1:  # Only there for the layout.
            self._parts += [row[0] for row in rows]
            return
        lines = ["| " + " | ".join(row) + " |" for row in rows]
        lines.insert(1, "|" + " --- |" * len(rows[0]))
        self._parts.append("\n".join(lines))

    @staticmethod
    def of(node: Node, *, pages: bool = False, pictures: Pictures | None = None) -> str:
        writer = _Writer(pages=pages, pictures=pictures)
        writer.element(node)
        return writer.text()


def _rows(table: Node) -> Iterator[Node]:
    """Without those of tables inside of it."""
    for child in table.children:
        if isinstance(child, Node) and child.tag != "table":
            if child.tag == "tr":
                yield child
            else:
                yield from _rows(child)


def _raw(node: Node) -> Iterator[str]:
    for child in node.children:
        if isinstance(child, str):
            yield child
        elif child.tag == "br":
            yield "\n"
        else:
            yield from _raw(child)


def _formula(node: Node) -> str:
    """The formula as it was typed, which pages keep beside the drawn one."""
    notes = (inner for inner in node.walk() if inner.tag == "annotation")
    source = next((note for note in notes if "tex" in note.attributes.get("encoding", "")), None)
    if source is not None and source.words():
        return f" \\({source.words()}\\) "
    alt = node.attributes.get("alttext", "")
    return f" \\({alt}\\) " if alt else f" {node.words()} "


def _page_of(node: Node) -> int | None:
    given = node.attributes
    if "pagebreak" not in (given.get("epub:type", "") + " " + given.get("role", "").removeprefix("doc-")).split():
        return None
    number = re.search(r"\d+", given.get("title") or given.get("aria-label") or node.words() or given.get("id", ""))
    return int(number[0]) if number else None


# Whole pages


def _meta(root: Node) -> dict[str, str]:
    found: dict[str, str] = {}
    for node in root.walk():
        if node.tag == "meta":
            given = node.attributes
            name = (given.get("property") or given.get("name") or given.get("itemprop") or "").lower()
            if name and given.get("content"):
                found.setdefault(name, given["content"])
    return found


def decode(data: bytes, charset: str | None) -> str:
    """Text of a page. What the server says about the letters counts more than what the page says."""
    declared = re.search(rb"<meta[^>]+charset=[\"']?\s*([\w-]+)", data[:4096], re.I)
    for name in (charset, "utf-8" if data.startswith(b"\xef\xbb\xbf") else None, declared and declared[1].decode()):
        if name:
            try:
                return data.decode(name, "replace")
            except LookupError:
                continue
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1251" if len(re.findall(rb"[\xc0-\xff]{3}", data)) > 20 else "cp1252", "replace")


def read_page(data: bytes, charset: str | None = None) -> Text:
    root = parse(decode(data, charset))
    meta = _meta(root)
    title = root.find("title")
    scripts = sum(node.tag == "script" for node in root.walk())
    body = root.find("body") or root
    heading = body.find("h1")
    names = [meta.get("og:title"), title.words() if title else None, heading.words() if heading else None]
    found = Text(
        MEDIA_TYPE,
        "",
        title=_name(*map(line, names)),
        author=line(meta.get("author") or meta.get("article:author")),
        language=(root.attributes.get("lang") or meta.get("og:locale") or "")[:2].lower() or None,
        version=(meta.get("article:modified_time") or meta.get("article:published_time") or "")[:10] or None,
    )
    if found.author and found.author.startswith("http"):
        found.author = None
    # Some sites call the article itself a "sidebar". If little is left without such parts, they were needed.
    _prune(body, strict=False)
    everything = body.words()
    strict = parse(decode(data, charset))
    strict_body = strict.find("body") or strict
    _prune(strict_body, strict=True)
    chosen = strict_body if len(strict_body.words()) >= 0.25 * len(everything) else body
    article = _article(chosen)
    text = tidy(_Writer.of(article))
    found.unseen = sum(_shows_something(node) for node in article.walk())
    if sum(char.isalnum() for char in text) < 120:
        # Only a program in the page would show more.
        raise Unreadable(ErrorCode.PAGE_NEEDS_SCRIPTS if scripts > 1 else ErrorCode.PAGE_EMPTY)
    if found.title and not re.search(r"^# ", text, re.M):
        text = f"# {found.title}\n\n{text}"
    found.text = text
    found.links = _links(root)
    return found


def _name(*names: str | None) -> str | None:
    """The first of the names. If another one is the same without the name of the site at its end, then that one."""
    known = [name.removesuffix("¶").strip() for name in names if name]
    for name in known[1:]:
        if len(name) > 2 and re.match(re.escape(name) + r"\s*[-–—|·:»]", known[0]):
            return name
    return known[0] if known else None


def _links(root: Node) -> list[str]:
    """In the order of the page, menus included: the next chapter often stands only there."""
    base = root.find("base")
    start = base.attributes.get("href", "") if base else ""
    found = (node.attributes.get("href", "").strip() for node in root.walk() if node.tag == "a")
    joined = (urljoin(start, href) for href in found if href and not href.startswith("#") and len(href) < 1000)
    return list(dict.fromkeys(joined))[:_MOST_LINKS]


def _shows_something(node: Node) -> bool:
    """A picture of an article, and not a symbol. Argus does not fetch them, so it only says that they are there."""
    if node.tag != "img" or node.attributes.get("src", "").startswith("data:"):
        return False
    sizes = [node.attributes.get(name, "").removesuffix("px") for name in ("width", "height")]
    return all(not size.isdigit() or int(size) >= 150 for size in sizes)


def read_chapter(data: bytes, pictures: Pictures | None = None) -> str:
    """A chapter of a book. Everything in it belongs to it."""
    root = parse(decode(data, None))
    body = root.find("body") or root
    _prune(body, strict=False, silent=_SILENT - {"svg"})  # Covers and drawings are often packed into one.
    return _Writer.of(body, pages=True, pictures=pictures)
