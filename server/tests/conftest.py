from collections.abc import AsyncGenerator, Awaitable, Callable
from pathlib import Path

import httpx
import pytest

from argus.app import create_app
from argus.config import Settings
from argus.desktop.air import Air
from argus.desktop.bridge import Desktop

from .support import FakeProvider

type Api = httpx.AsyncClient


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # Without a desktop: no test may ever touch the one of whoever runs it.
    return Settings(
        tmp_path / "data", tmp_path / ".env", tmp_path / "dist", roots=(tmp_path / "home",), surroundings={}
    )


@pytest.fixture
def provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
async def start(settings: Settings, provider: FakeProvider) -> AsyncGenerator[Callable[..., Awaitable[Api]]]:
    """Starts the application, or starts it again on the same data."""
    open_now: list[tuple[object, httpx.AsyncClient]] = []

    async def stop() -> None:
        while open_now:
            lifespan, client = open_now.pop()
            await client.aclose()
            await lifespan.__aexit__(None, None, None)  # type: ignore[attr-defined]

    async def begin(
        restart: Callable[[], None] | None = None, desktop: Desktop | None = None, air: Air | None = None
    ) -> Api:
        await stop()
        app = create_app(
            settings, [provider], only_this_user=False, restart=restart, own_desktop=desktop, own_air=air
        )
        lifespan = app.router.lifespan_context(app)
        await lifespan.__aenter__()
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8765", headers={"x-argus": "1"}
        )
        open_now.append((lifespan, client))
        return client

    yield begin
    await stop()


@pytest.fixture
async def api(start: Callable[[], Awaitable[Api]]) -> Api:
    return await start()
