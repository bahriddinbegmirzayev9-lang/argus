"""The web application: the API under `/api`, and the built interface for everything else."""

import logging
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from functools import cache
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from starlette.exceptions import HTTPException
from starlette.routing import BaseRoute

from . import __version__
from .api import (
    agent,
    backups,
    code,
    conversations,
    creator,
    desktop,
    files,
    hands,
    learning,
    memory,
    proposals,
    runs,
    skills,
    spaces,
    system,
    voice,
)
from .chat.prompt import NAME
from .config import Settings
from .desktop.air import Air
from .desktop.bridge import Desktop
from .errors import AppError, ErrorCode, ProviderError
from .files.store import LARGEST
from .providers.base import Provider
from .schemas import ErrorAnswer
from .security import LocalOnly, error_body
from .services import WITH_EXTRAS, Services

log = logging.getLogger(__name__)


def create_app(
    settings: Settings,
    providers: Sequence[Provider] | None = None,
    *,
    only_this_user: bool = True,
    restart: Callable[[], None] | None = None,
    own_desktop: Desktop | None = None,
    own_air: Air | None = None,
) -> FastAPI:
    """`restart` ends the server so that it is started again with other code. None if nobody would do that.

    `own_desktop` is the one to use, and `own_air` what the user's hand does there. None: whichever this server finds
    itself on.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        services = Services.create(settings, providers, restart, own_desktop, own_air)
        await services.open()
        app.state.services = services
        try:
            yield
        finally:
            await services.close()

    app = FastAPI(
        title=NAME,
        version=__version__,
        lifespan=lifespan,
        # Their pages load scripts from another website.
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(
        LocalOnly,
        ports=settings.ports,
        max_body=LARGEST,
        only_this_user=only_this_user,
        uploads=learning.UPLOADS,
    )

    @app.exception_handler(AppError)
    async def on_app_error(_: Request, error: AppError) -> JSONResponse:
        return JSONResponse(error_body(error.code, error.detail), status_code=error.status)

    @app.exception_handler(ProviderError)
    async def on_provider_error(_: Request, error: ProviderError) -> JSONResponse:
        return JSONResponse(error_body(error.code, error.detail), status_code=503)

    @app.exception_handler(RequestValidationError)
    async def on_invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        # Names of fields only. The values may be private.
        places = {".".join(map(str, problem["loc"])) for problem in error.errors()}
        return JSONResponse(error_body(ErrorCode.INVALID, ", ".join(sorted(places))), status_code=422)

    @app.exception_handler(HTTPException)
    async def on_http_error(_: Request, error: HTTPException) -> JSONResponse:
        code = ErrorCode.NOT_FOUND if error.status_code == 404 else ErrorCode.INVALID
        return JSONResponse(error_body(code), status_code=error.status_code)

    @app.exception_handler(Exception)
    async def on_failure(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse(error_body(ErrorCode.INTERNAL), status_code=500)

    app.router.routes.extend(_api())
    app.add_api_route("/{path:path}", _interface(settings.web_dist, extras=settings.extras), include_in_schema=False)
    return app


@cache
def _api() -> list[BaseRoute]:
    """What can be asked for under `/api`. Made once, because with so many types that takes a while."""
    failure = {"model": ErrorAnswer, "description": "Any failure has this shape."}
    api = FastAPI(openapi_url=None, responses={400: failure})
    for module in (
        conversations,
        runs,
        agent,
        skills,
        files,
        memory,
        learning,
        creator,
        proposals,
        code,
        desktop,
        hands,
        voice,
        spaces,
        backups,
        system,
    ):
        extra = module in (skills, learning, proposals, code)
        api.include_router(module.router, prefix="/api", dependencies=WITH_EXTRAS if extra else None)
    return api.router.routes


def _interface(folder: Path, *, extras: bool) -> Callable[[str], Awaitable[Response]]:
    root = folder.resolve()

    async def serve(path: str) -> Response:
        if path.startswith("api/"):
            raise HTTPException(404)
        page = root / "index.html"
        if not page.is_file():
            return PlainTextResponse(
                "The interface is not built yet. Run `npm --prefix web run build`, then reload this page.", 503
            )
        wanted = (root / path).resolve()
        if path and wanted.is_relative_to(root) and wanted.is_file():
            # Vite puts a hash of the content into the names under assets/.
            lasting = path.startswith("assets/")
            keep = "public, max-age=31536000, immutable" if lasting else "no-cache"
            return FileResponse(wanted, headers={"cache-control": keep})
        if path.startswith("assets/"):
            raise HTTPException(404)
        if extras:
            # The page has to know this before it draws anything.
            text = page.read_text("utf-8").replace("<html ", '<html data-extras="on" ', 1)
            return HTMLResponse(text, headers={"cache-control": "no-cache"})
        return FileResponse(page, headers={"cache-control": "no-cache"})

    return serve
