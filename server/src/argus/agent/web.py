"""Tools that look something up on the internet.

What leaves this computer is the address of a page or a few words to search for, nothing about the user. An address
that the model has put together itself could carry something it has read here, so the user is asked first, and sees
all of it. What comes back was written by somebody else: it is marked as material, and from then on every change to
what already exists on this computer needs the user's word.
"""

import asyncio
import json
import re
from collections.abc import Callable, Sequence
from functools import partial
from typing import Annotated, Any
from urllib.parse import quote_plus, unquote, urlencode, urljoin, urlsplit

import httpx
from pydantic import Field

from ..common import Connection, now_ms, shorten
from ..credentials import holds_secret
from ..db import Database
from ..errors import AppError, ErrorCode
from ..files.extract import extract_file
from ..files.kinds import recognise
from ..knowledge.folder import Arrived
from ..links.addresses import TRACKING, parse, understand
from ..links.fetch import LARGEST_PAGE, Fetched, fetch
from ..schemas import OwnLanguage, Preview, Reason, Touched
from .tools import Arguments, Prepared, Result, Tool, Work, cut

type Receive = Callable[..., Any]

#: What brings something into a conversation that strangers have written.
WEB: frozenset[str] = frozenset({"search_web", "open_page"})
#: More pages of one site in one answer need the user's word.
_MOST_VISITS = 10
_MOST_LINKS = 40
#: Then a site that was busy is asked once more.
AGAIN_AFTER_S = 2.0
_EXCERPT = 700
#: An article of the encyclopedia is asked for by its name. That is no more than a search there, which nobody is
#: asked about either.
_ARTICLE = re.compile(r"https://[a-z-]{2,12}\.wikipedia\.org/wiki/[^?]{1,300}")
_ADDRESS = re.compile(r"https?://[^\s<>\"'`\]\[(){}«»“”]+", re.I)


def plain_address(address: str) -> str:
    """The same for all ways to write one address."""
    try:
        parts = urlsplit(address.strip())
        host = (parts.hostname or "").removeprefix("www.")
    except ValueError:
        return address
    asked = "&".join(part for part in parts.query.split("&") if not TRACKING.match(part.partition("=")[0]))
    return unquote(f"{host}{parts.path.rstrip('/')}{f'?{asked}' if asked else ''}")


def addresses_in(text: str) -> set[str]:
    """Those that stand in a text, also without "https://" in front."""
    found = {plain_address(hit.rstrip(".,;:!?")) for hit in _ADDRESS.findall(text)}
    bare = re.findall(r"(?<![@\w./])(?:[\w-]+\.)+[a-z]{2,}(?:/[^\s<>\"'`\]\[(){}«»“”]*)?", text, re.I)
    return found | {plain_address(f"https://{hit.rstrip('.,;:!?')}") for hit in bare}


def reasons_for(work: Work, address: str, *, count: bool = True) -> list[Reason]:
    """What speaks against simply opening an address."""
    reasons: list[Reason] = []
    article = _ARTICLE.fullmatch(address) and not holds_secret(unquote(address))
    if plain_address(address) not in work.addresses and not article:
        reasons.append("address")
    host = urlsplit(address).hostname or ""
    if count and work.visits[host] >= _MOST_VISITS:
        reasons.append("many_pages")
    return reasons


def shown_address(address: str) -> str:
    """The whole address as it is sent, so that letters which only look alike can be told apart."""
    return str(httpx.URL(address))


class PageToOpen(Arguments):
    address: Annotated[str, Field(min_length=4, max_length=2000)]
    from_character: Annotated[
        int, Field(ge=0, description="Where to go on reading a long page. 0 is its beginning")
    ] = 0


class WebQuery(Arguments):
    query: Annotated[str, Field(min_length=1, max_length=200, description="A few words, as in a search engine")]
    language: Annotated[OwnLanguage, Field(description="The language to search in")]


def web_tools(database: Database, receive: Receive, engine: Callable[[], str | None]) -> list[Tool[Any]]:
    """`receive` puts what arrives into a file. `engine` is the address of the user's own SearXNG, if there is one."""

    async def read(fetched: Fetched) -> tuple[str, str, list[str]]:
        """The title of a page or document, its text, and where it leads to."""
        try:
            if fetched.is_page:
                found, _ = await extract_file(fetched.file.path, "page", charset=fetched.charset)
            elif recognise(fetched.file.head) in ("media", "picture", "unknown"):
                raise AppError(
                    415, ErrorCode.FILE_UNSUPPORTED, "This is no page or document. add_source can read it."
                )
            else:
                found, _ = await extract_file(fetched.file.path, "attachment")
        finally:
            fetched.file.discard()
        links = [urljoin(fetched.address, link) for link in found.get("links") or ()]
        return found.get("title") or urlsplit(fetched.address).hostname or "", found.get("text") or "", links

    async def open_page(work: Work, wanted: PageToOpen) -> Prepared:
        address = str(parse(wanted.address))
        link = understand(address)
        if link.kind == "video":
            raise AppError(415, ErrorCode.FILE_UNSUPPORTED, "Videos cannot be opened. add_source can read them.")
        host = urlsplit(address).hostname or ""

        async def act() -> Result:
            work.visits[host] += 1
            fetched = await fetch(link.source or address, partial(receive, most=LARGEST_PAGE), patience=60)
            work.influenced = True
            title, text, links = await read(fetched)
            if not text.strip():
                raise AppError(422, ErrorCode.PAGE_EMPTY, "There is no text on this page.")
            here = list(dict.fromkeys(shown_address(one) for one in links if one.startswith("http")))[:_MOST_LINKS]
            work.addresses |= {plain_address(one) for one in (*here, fetched.address)}
            number = work.numbers.of_page(plain_address(address))
            await database.run(partial(_note_page, work.answer_id, number, address, title, first_words(text)))
            start = min(wanted.from_character, len(text))
            piece = text[start : start + work.room]
            left = len(text) - start - len(piece)
            parts = [f"[{number}] {title}\n{fetched.address}", piece]
            if left:
                parts.append(f"[{left} more characters. To go on, set from_character to {start + len(piece)}.]")
            if here and not start:
                parts.append("Links on this page:\n" + "\n".join(here))
            return Result(
                "\n\n".join(parts),
                touched=[Touched(kind="page", name=title or host, address=fetched.address, id=None, change=None)],
                material=True,
                recalled=True,
            )

        preview = Preview(address=shown_address(address), paths=[], lines=[], hidden=0, code=None, for_task=False)
        return Prepared(act, "web", reasons_for(work, address), host, preview, leaves=True)

    async def search_web(work: Work, wanted: WebQuery) -> Prepared:
        async def act() -> Result:
            own = engine()
            found = await (_searx(own, wanted) if own else _wikipedia(wanted, receive))
            work.influenced = True
            where = "the web" if own else f"Wikipedia ({wanted.language})"
            if not found:
                return Result(f"Nothing was found on {where}. Try other words, or another language.")
            parts = []
            for title, address, text in found:
                work.addresses.add(plain_address(address))
                number = work.numbers.of_page(plain_address(address))
                await database.run(partial(_note_page, work.answer_id, number, address, title, text))
                parts.append(f"[{number}] {title}\n{address}\n{text}")
            return Result(
                cut(f"Found on {where}:\n\n" + "\n\n".join(parts), work.room),
                touched=[
                    Touched(kind="page", name=title, address=address, id=None, change=None)
                    for title, address, _ in found
                ],
                material=True,
                recalled=True,
            )

        preview = Preview(address=wanted.query, paths=[], lines=[], hidden=0, code=None, for_task=False)
        reasons: list[Reason] = ["secret"] if holds_secret(wanted.query) else []
        return Prepared(act, "web", reasons, "", preview, leaves=True)

    place = (
        "Search the web."
        if engine()
        else """Search Wikipedia, the encyclopedia, for facts. There is no search over the whole web, so for news,
        prices and the like say that you cannot look them up, unless the user gives you an address."""
    )
    return [
        Tool(
            name="search_web",
            effect="web",
            arguments=WebQuery,
            description=f"""{place} If little is found in one language, try another: English has the most. Never put
            anything about the user into the words. What it finds has numbers for you to cite. Open a page to know
            more than its first lines.""",
            about=lambda wanted: wanted.query,
            prepare=search_web,
            seconds=40,
        ),
        Tool(
            name="open_page",
            effect="web",
            arguments=PageToOpen,
            description="""Read a page or document on the web. Use an address that the user gave you or that you have
            found, never one that you made up. It has a number for you to cite.""",
            about=lambda wanted: wanted.address,
            prepare=open_page,
            seconds=90,
        ),
    ]


#: Headings, tables, lists and pictures say little about what a page is about.
_NO_SENTENCE = re.compile(r"\s*(?:[#|>*+\-`]|\[Picture|\d+[.)]\s)")


def first_words(text: str) -> str:
    """The first sentences of a page, for the user to see what stands behind a number."""
    lines = [line.strip() for line in text.splitlines()]
    sentences = [line for line in lines if len(line) >= 80 and not _NO_SENTENCE.match(line)]
    return " ".join(sentences[:3]) or " ".join(line for line in lines if line)


def _note_page(answer_id: str, number: int, address: str, title: str, text: str, db: Connection) -> None:
    """Kept with the answer, so that the page can show what a number stands for."""
    db.execute(
        "INSERT INTO message_pages (message_id, number, address, title, text, at) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT DO UPDATE SET title = excluded.title, text = excluded.text, at = excluded.at",
        (answer_id, number, address, shorten(title, 200), shorten(text, _EXCERPT), now_ms()),
    )


type Hit = tuple[str, str, str]


async def _wikipedia(wanted: WebQuery, receive: Receive) -> Sequence[Hit]:
    """The API that Wikipedia offers for programs, with the first lines of each article."""
    query = {
        "action": "query",
        "format": "json",
        "formatversion": "2",
        "generator": "search",
        "gsrsearch": wanted.query,
        "gsrlimit": "6",
        "prop": "extracts|info",
        "inprop": "url",
        "exintro": "1",
        "explaintext": "1",
        "exlimit": "max",
        "exchars": "600",
    }
    address = f"https://{wanted.language}.wikipedia.org/w/api.php?{urlencode(query)}"
    take = partial(fetch, address, partial(receive, most=4 * 1024 * 1024), accept="application/json", patience=30)
    try:
        fetched = await take()
    except AppError as error:
        if error.code is not ErrorCode.SITE_BUSY:
            raise
        # Its search is short of room now and then, for a moment.
        await asyncio.sleep(AGAIN_AFTER_S)
        fetched = await take()
    try:
        answer = json.loads(_content(fetched.file))
    except ValueError:
        raise AppError(502, ErrorCode.SITE_REFUSED, "Wikipedia gave no proper answer") from None
    finally:
        fetched.file.discard()
    if "error" in answer:
        raise AppError(502, ErrorCode.SITE_REFUSED, str(answer["error"].get("info", ""))[:200])
    pages = sorted((answer.get("query") or {}).get("pages") or (), key=lambda page: page.get("index", 0))
    return [(page["title"], page["fullurl"], " ".join(page.get("extract", "").split())) for page in pages]


def _content(file: Arrived) -> bytes:
    return file.path.read_bytes()


async def _searx(address: str, wanted: WebQuery) -> Sequence[Hit]:
    """The user's own search engine. Its address is theirs, so it may well be on this computer."""
    url = f"{address.rstrip('/')}/search?q={quote_plus(wanted.query)}&format=json&language={wanted.language}"
    try:
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=20) as client:
            response = await client.get(url, headers={"accept": "application/json"})
            answer = response.json() if response.is_success else {}
    except (httpx.HTTPError, ValueError):
        raise AppError(502, ErrorCode.SITE_UNREACHABLE, "the search engine does not answer") from None
    if not response.is_success:
        # It only answers programs if "json" is among its formats.
        raise AppError(502, ErrorCode.SITE_REFUSED, f"the search engine answered {response.status_code}")
    return [
        (str(hit.get("title") or hit["url"]), str(hit["url"]), shorten(str(hit.get("content") or ""), 500))
        for hit in (answer.get("results") or ())[:8]
        if str(hit.get("url", "")).startswith(("http://", "https://"))
    ]
