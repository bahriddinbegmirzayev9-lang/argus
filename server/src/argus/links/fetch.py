"""Fetches what the user gave an address of.

An address can come from anywhere, also from somebody who wants Argus to look at something inside the user's own
network. So only places on the public internet are allowed, each redirection is checked again, and the connection
goes to exactly the address that was checked. Nothing that identifies the user is sent along: no cookies, no
language, no login. A site that refuses is taken at its word.
"""

import asyncio
import ipaddress
import logging
import re
import socket
import ssl
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from email.message import Message
from email.utils import parsedate_to_datetime

import httpx

from ..errors import AppError, ErrorCode
from ..knowledge.folder import Arrived

log = logging.getLogger(__name__)

AGENT = "Argus/0.2 (a personal assistant that reads what its user asks for)"
_ACCEPT = "text/html,application/xhtml+xml,application/pdf;q=0.9,text/*;q=0.8,*/*;q=0.5"
_HOPS = 6
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
LARGEST_PAGE = 32 * 1024 * 1024

type Keep = Callable[[AsyncIterator[bytes]], Awaitable[Arrived]]


@dataclass(frozen=True, slots=True)
class Fetched:
    #: Where it really was, after all redirections.
    address: str
    file: Arrived
    media_type: str
    charset: str | None
    #: The day of the last change, as far as the site says.
    modified: str | None

    @property
    def is_page(self) -> bool:
        start = self.file.head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
        return "html" in self.media_type or start.startswith((b"<!doctype html", b"<html"))


def new_client() -> httpx.AsyncClient:
    """One for each request, so that nothing is remembered from one site to the next."""
    return httpx.AsyncClient(
        trust_env=False, follow_redirects=False, timeout=httpx.Timeout(30, connect=10), headers={"user-agent": AGENT}
    )


async def resolve(host: str, port: int) -> list[str]:
    found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(entry[4][0]) for entry in found))


def is_public(address: str) -> bool:
    """Whether it is out on the internet, and not on this computer or in the network that it is in."""
    ip = ipaddress.ip_address(address.partition("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        # Some of these addresses are only another way to write one of the older kind.
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if ip in _NAT64:
            inner = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            return is_public(str(inner))
    return ip.is_global and not ip.is_multicast


async def _places(url: httpx.URL) -> list[str]:
    """The addresses of a host. All of them have to be safe, because anybody can add one that is not."""
    port = url.port or (443 if url.scheme == "https" else 80)
    if url.scheme not in ("http", "https") or (port < 1024 and port not in (80, 443)):
        raise AppError(422, ErrorCode.ADDRESS_INVALID)
    host = url.raw_host.decode("ascii").strip("[]")
    try:
        found = [str(ipaddress.ip_address(host))]
    except ValueError:
        try:
            found = await resolve(host, port)
        except OSError:
            raise AppError(502, ErrorCode.SITE_UNREACHABLE, f"{url.host} was not found") from None
    if not found:
        raise AppError(502, ErrorCode.SITE_UNREACHABLE, f"{url.host} was not found")
    if not all(is_public(address) for address in found):
        raise AppError(422, ErrorCode.ADDRESS_PRIVATE, url.host)
    # Networks without the newer kind of address are still common.
    return sorted(found, key=lambda address: ":" in address)[:3]


async def fetch(address: str, keep: Keep, *, accept: str = _ACCEPT, patience: float = 120) -> Fetched:
    """Follows redirections to the end, and hands what is there to `keep` while it arrives."""
    url = httpx.URL(address)
    try:
        async with asyncio.timeout(patience):
            for _ in range(_HOPS):
                found = await _visit(url, keep, accept)
                if isinstance(found, Fetched):
                    return found
                url = found
    except TimeoutError:
        raise AppError(504, ErrorCode.SITE_UNREACHABLE, "it took too long") from None
    raise AppError(502, ErrorCode.SITE_REFUSED, "it leads in circles")


async def _visit(url: httpx.URL, keep: Keep, accept: str) -> Fetched | httpx.URL:
    """What is at an address, or where it leads to."""
    trouble: Exception | None = None
    for place in await _places(url):
        async with new_client() as client:
            request = client.build_request(
                "GET",
                url.copy_with(host=place),
                headers={"host": url.netloc.decode("ascii"), "accept": accept},
                extensions={"sni_hostname": url.raw_host.decode("ascii").strip("[]")},
            )
            try:
                response = await client.send(request, stream=True)
            except httpx.TransportError as error:
                trouble = error
                continue
            try:
                return await _take(url, response, keep)
            except httpx.TransportError as error:
                raise AppError(502, ErrorCode.SITE_UNREACHABLE, "the connection broke off") from error
            finally:
                await response.aclose()
    certificate = isinstance(trouble and trouble.__cause__ and trouble.__cause__.__cause__, ssl.SSLError)
    log.info("%s could not be reached: %s", url.host, type(trouble).__name__)
    raise AppError(502, ErrorCode.SITE_UNREACHABLE, "no safe connection" if certificate else "no connection")


async def _take(url: httpx.URL, response: httpx.Response, keep: Keep) -> Fetched | httpx.URL:
    status = response.status_code
    if status in (301, 302, 303, 307, 308) and "location" in response.headers:
        try:
            return url.join(response.headers["location"]).copy_with(fragment=None)
        except (httpx.InvalidURL, ValueError):
            raise AppError(502, ErrorCode.SITE_UNREACHABLE, "it leads nowhere") from None
    if status in (404, 410):
        raise AppError(404, ErrorCode.PAGE_MISSING)
    if (status == 429 or status >= 500) and "cf-mitigated" not in response.headers:
        raise AppError(502, ErrorCode.SITE_BUSY, f"the site answered {status}")
    if status != 200:
        raise AppError(502, ErrorCode.SITE_REFUSED, f"the site answered {status}")
    header = Message()
    header["content-type"] = response.headers.get("content-type", "")
    charset = header.get_param("charset")
    return Fetched(
        address=str(url),
        file=await keep(response.aiter_bytes()),
        media_type=header.get_content_type() if response.headers.get("content-type") else "",
        charset=charset if isinstance(charset, str) and re.fullmatch(r"[\w-]{1,40}", charset) else None,
        modified=_day(response.headers.get("last-modified")),
    )


def _day(text: str | None) -> str | None:
    try:
        return parsedate_to_datetime(text).date().isoformat() if text else None
    except ValueError:
        return None
