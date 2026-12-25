"""Several pages of one site: a page, and those below it that it leads to.

It goes slowly, one page after the other, and stays away from what the site does not want programs to read.
"""

import asyncio
import hashlib
import logging
import re
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import unquote
from urllib.robotparser import RobotFileParser

import httpx

from ..errors import AppError, ErrorCode
from .fetch import Fetched

log = logging.getLogger(__name__)

MOST_PAGES = 60
#: Seconds between two pages. A site can ask for more.
PAUSE = 1.0
_LONGEST_PAUSE = 10.0
_LONGEST_ROBOTS = 500_000
#: What is certainly no page to read.
_NO_PAGE = re.compile(
    r"\.(?:png|jpe?g|gif|svg|webp|ico|css|js|json|xml|rss|zip|gz|tgz|bz2|xz|7z|rar|exe|msi|dmg|deb|rpm|apk|iso|"
    r"mp[34]|webm|ogg|wav|avi|mov|pdf|epub|docx?|xlsx?|pptx?)$",
    re.I,
)

#: Fetches a page and reads it. The second part is what `files.worker` found in it.
type Read = Callable[[str], Awaitable[tuple[Fetched, dict[str, Any]]]]
type Get = Callable[[str], Awaitable[Fetched]]


@dataclass(frozen=True, slots=True)
class SitePage:
    #: Seen from the address of the first one. Empty for the first one itself.
    path: str
    address: str
    found: dict[str, Any]


@dataclass(slots=True)
class Site:
    pages: list[SitePage] = field(default_factory=list)
    #: Pages that could not be fetched or read, and those that were too many.
    failed: list[str] = field(default_factory=list)
    left: list[str] = field(default_factory=list)


async def robots(address: str, get: Get) -> RobotFileParser:
    """What a site allows programs to read."""
    rules = RobotFileParser()
    everything, nothing = ["User-agent: *", "Allow: /"], ["User-agent: *", "Disallow: /"]
    try:
        fetched = await get(str(httpx.URL(address).copy_with(raw_path=b"/robots.txt")))
    except AppError as error:
        # A site without this file allows everything. One that is in trouble should be left alone.
        rules.parse(nothing if error.code is ErrorCode.SITE_UNREACHABLE else everything)
        return rules
    try:
        with fetched.file.path.open("rb") as file:
            text = file.read(_LONGEST_ROBOTS).decode("utf-8", "replace")
    finally:
        fetched.file.discard()
    # Some sites answer everything with a page.
    rules.parse(everything if fetched.is_page else text.splitlines())
    return rules


async def walk(first: Fetched, found: dict[str, Any], read: Read, get: Get, report: Callable[[float], None]) -> Site:
    """Goes from page to page, in the order in which they are named."""
    start = httpx.URL(first.address)
    scope = str(PurePosixPath(start.path).parent) if not start.path.endswith("/") else start.path
    scope = scope.rstrip("/") + "/"
    site = Site([SitePage("", first.address, found)])
    texts = {_digest(found)}
    known = {_plain(start)}
    due: deque[httpx.URL] = deque()

    def note_links(page: str, links: list[str]) -> None:
        for link in links:
            try:
                url = httpx.URL(page).join(link).copy_with(fragment=None, query=None)
            except (httpx.InvalidURL, ValueError):
                continue
            inside = (url.scheme, url.netloc) == (start.scheme, start.netloc) and url.path.startswith(scope)
            if inside and _plain(url) not in known and not _NO_PAGE.search(url.path):
                known.add(_plain(url))
                due.append(url)

    note_links(first.address, found["links"])
    if not due:
        return site
    rules = await robots(first.address, get)
    pause = min(float(rules.crawl_delay("Argus") or PAUSE), _LONGEST_PAUSE)
    tried = 0
    while due:
        url = due.popleft()
        path = unquote(url.path).removeprefix(scope)
        if tried >= MOST_PAGES - 1 or not rules.can_fetch("Argus", str(url)):
            site.left.append(path)
            continue
        tried += 1
        report(tried / min(tried + len(due) + 1, MOST_PAGES))
        await asyncio.sleep(pause)
        try:
            fetched, page = await read(str(url))
        except AppError as error:
            log.info("A page of a site could not be read: %s", error.code)
            site.failed.append(path)
            if error.code in (ErrorCode.SITE_REFUSED, ErrorCode.SITE_BUSY):
                # It has had enough. What is left can be asked for later.
                site.left += [unquote(other.path).removeprefix(scope) for other in due]
                break
            continue
        # The same page is often there under several addresses.
        if (digest := _digest(page)) in texts:
            continue
        texts.add(digest)
        site.pages.append(SitePage(path, fetched.address, page))
        note_links(fetched.address, page["links"])
    return site


def _plain(url: httpx.URL) -> str:
    return re.sub(r"/(?:index\.html?)?$", "", url.path)


def _digest(found: dict[str, Any]) -> bytes:
    return hashlib.sha256(found["text"].encode()).digest()
