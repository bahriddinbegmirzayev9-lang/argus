"""HTTP details shared by the providers: streaming lines, failures and retries."""

import asyncio
import ipaddress
import json
import random
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterator
from contextlib import aclosing, contextmanager
from typing import Any
from urllib.parse import urlsplit

import httpx

from ..common import redact, shorten
from ..errors import ErrorCode, ProviderError
from .base import Event, Loading, Retrying

ATTEMPTS = 3
FIRST_DELAY = 1.0
#: A provider that asks for a longer pause than this gets no automatic retry.
LONGEST_DELAY = 20.0

_LONGEST_LINE = 8 * 1024 * 1024
_LONGEST_ERROR = 64 * 1024


def is_loopback(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@contextmanager
def translated_errors() -> Iterator[None]:
    """Turns network failures into `ProviderError`."""
    try:
        yield
    except httpx.ConnectTimeout as error:
        raise ProviderError(ErrorCode.UNREACHABLE, "connection timed out", retryable=True) from error
    except httpx.TimeoutException as error:
        raise ProviderError(ErrorCode.TIMEOUT, "no data in time", retryable=True) from error
    except (httpx.RemoteProtocolError, httpx.ReadError) as error:
        raise ProviderError(ErrorCode.CUT_OFF, redact(str(error)), retryable=True) from error
    except (httpx.TransportError, httpx.InvalidURL) as error:
        raise ProviderError(ErrorCode.UNREACHABLE, redact(str(error)), retryable=True) from error


async def lines(response: httpx.Response) -> AsyncGenerator[str]:
    """The lines of a streamed body.

    Splits at newline bytes only. The splitter in httpx also breaks at characters such as U+2028, which
    may appear inside JSON strings.
    """
    parts: list[bytes] = []
    held = 0
    async for chunk in response.aiter_bytes():
        *complete, rest = chunk.split(b"\n")
        for piece in complete:
            parts.append(piece)
            yield _decode(parts)
            parts, held = [], 0
        if rest:
            parts.append(rest)
            held += len(rest)
            if held > _LONGEST_LINE:
                raise ProviderError(ErrorCode.PROVIDER_FAILED, "a line of the answer is too long")
    if parts:
        yield _decode(parts)


def _decode(parts: list[bytes]) -> str:
    return b"".join(parts).rstrip(b"\r").decode("utf-8", "replace")


def parse_json(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except ValueError as error:
        raise ProviderError(ErrorCode.PROVIDER_FAILED, "the answer is not valid JSON") from error
    if not isinstance(value, dict):
        raise ProviderError(ErrorCode.PROVIDER_FAILED, "the answer has an unexpected shape")
    return value


async def error_text(response: httpx.Response) -> str:
    """The provider's own words about a failure, short and without secrets."""
    body = b""
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > _LONGEST_ERROR:
            break
    text = body[:_LONGEST_ERROR].decode("utf-8", "replace")
    try:
        value = json.loads(text)
        found = value.get("error", value) if isinstance(value, dict) else value
        text = found.get("message", "") if isinstance(found, dict) else str(found)
    except ValueError:
        pass
    return shorten(redact(str(text)), 300)


def retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after", "")
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


async def with_retries(
    attempt: Callable[[], AsyncGenerator[Event]],
    *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    jitter: Callable[[], float] = random.random,
) -> AsyncGenerator[Event]:
    """Repeats an attempt that failed before it produced anything.

    Once the user has seen part of an answer, starting over would show a different one, so the failure
    is passed on instead.
    """
    for number in range(1, ATTEMPTS + 1):
        started = False
        try:
            async with aclosing(attempt()) as events:
                async for event in events:
                    started = started or not isinstance(event, Loading)
                    yield event
            return
        except ProviderError as error:
            if started or not error.retryable or number == ATTEMPTS:
                raise
            backoff = FIRST_DELAY * 2 ** (number - 1) * (1 + jitter())
            delay = backoff if error.retry_after is None else error.retry_after
            if delay > LONGEST_DELAY:
                raise
            notice = Retrying(number + 1, ATTEMPTS, delay, error.code)
        yield notice
        await sleep(delay)
