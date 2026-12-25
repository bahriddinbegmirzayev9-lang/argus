"""Keeps other websites and other computers away from the local API.

The server listens on this computer only, but any page open in the browser can still try to call it.
Three checks stop that: the address must be ours (which defeats DNS rebinding), the calling page must be
ours, and every change must carry a header that other pages cannot send without permission.

Other users of this computer, and containers that share its network, could connect too. The kernel knows
which user owns the other end of a local connection, so only the user who started the server gets in, and
none of the commands that run for the assistant.
"""

import asyncio
import os
import re
from dataclasses import dataclass
from pathlib import Path

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .errors import ErrorCode
from .sandbox import holds_connection

CLIENT_HEADER = "x-argus"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

_CONTENT_POLICY = "; ".join(
    (
        "default-src 'self'",
        # The page finds hands in the camera's pictures with a program in WebAssembly. That allows no other scripts.
        "script-src 'self' 'wasm-unsafe-eval'",
        # Animation and mathematics set inline styles. Scripts stay strict.
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "font-src 'self' data:",
        "connect-src 'self'",
        "worker-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    )
)

_RESPONSE_HEADERS = {
    "content-security-policy": _CONTENT_POLICY,
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    "permissions-policy": "camera=(self), microphone=(self), display-capture=(self), geolocation=()",
    "referrer-policy": "no-referrer",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
}


def error_body(code: ErrorCode, detail: str = "") -> dict[str, dict[str, str]]:
    return {"error": {"code": code.value, "detail": detail}}


@dataclass(frozen=True, slots=True)
class Uploads:
    """Addresses that take larger bodies than all others."""

    path: str
    max_body: int

    def takes(self, path: str) -> bool:
        return re.fullmatch(self.path, path) is not None


class LocalOnly:
    def __init__(
        self,
        app: ASGIApp,
        ports: frozenset[int],
        max_body: int,
        only_this_user: bool,
        uploads: Uploads | None = None,
    ) -> None:
        self._app = app
        self._max_body = max_body
        self._uploads = uploads
        self._only_this_user = only_this_user
        names = ("127.0.0.1", "localhost", "[::1]")
        self._hosts = frozenset(f"{name}:{port}" for name in names for port in ports)
        self._origins = frozenset(f"http://{host}" for host in self._hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)
            return
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return

        async def hardened(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in _RESPONSE_HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        refusal = self._refuse(scope["method"], scope["path"], Headers(scope=scope))
        if refusal is None and self._only_this_user and (why := await _why_not(scope)):
            refusal = JSONResponse(error_body(ErrorCode.FORBIDDEN, why), status_code=403)
        if refusal is None:
            await self._app(scope, receive, hardened)
        else:
            await refusal(scope, receive, hardened)

    def _refuse(self, method: str, path: str, headers: Headers) -> JSONResponse | None:
        def forbidden(why: str) -> JSONResponse:
            return JSONResponse(error_body(ErrorCode.FORBIDDEN, why), status_code=403)

        if headers.get("host", "").lower() not in self._hosts:
            return forbidden("unknown host")
        if not path.startswith("/api/"):
            return None
        origin = headers.get("origin")
        if origin is not None and origin.lower() not in self._origins:
            return forbidden("another page")
        if headers.get("sec-fetch-site", "none") not in ("same-origin", "none"):
            return forbidden("another site")
        if method not in _SAFE_METHODS and headers.get(CLIENT_HEADER) != "1":
            return forbidden("missing client header")
        if "transfer-encoding" in headers:  # A body whose size is not known in advance.
            return JSONResponse(error_body(ErrorCode.INVALID, "content-length"), status_code=411)
        length = headers.get("content-length", "0")
        most = self._uploads.max_body if self._uploads and self._uploads.takes(path) else self._max_body
        if not length.isdigit() or int(length) > most:
            return JSONResponse(error_body(ErrorCode.FILE_TOO_LARGE), status_code=413)
        return None


async def _why_not(scope: Scope) -> str:
    """Why whoever is at the other end may not ask for anything. Empty if they may."""
    client, server = scope.get("client"), scope.get("server")
    if client is None or server is None:
        return "another user"

    def look() -> str:
        owner, inode = connection_owner(client[1], server[1]) or (None, 0)
        if owner != os.getuid():
            return "another user"
        # A command of the assistant could otherwise do here whatever the user can.
        return "a command" if holds_connection(inode) else ""

    return await asyncio.to_thread(look)


def connection_owner(port: int, server_port: int, table: Path = Path("/proc/net/tcp")) -> tuple[int, int] | None:
    """The user id of the program at the other end of a local connection, and the number of that end.

    None if it is not found.
    """
    loopback = "0100007F"
    local, remote = f"{loopback}:{port:04X}", f"{loopback}:{server_port:04X}"
    for line in table.read_text().splitlines()[1:]:
        fields = line.split()
        if fields[1] == local and fields[2] == remote:
            return int(fields[7]), int(fields[9])
    return None
