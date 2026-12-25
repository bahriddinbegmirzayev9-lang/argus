"""The whole server over real connections, as a browser uses it."""

import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import uvicorn

from argus.app import create_app
from argus.config import Settings
from argus.providers.base import Finished, TextDelta

from .support import FakeProvider, until
from .test_conversations import BLANK


@asynccontextmanager
async def serving(tmp_path: Path, provider: FakeProvider) -> AsyncGenerator[httpx.AsyncClient]:
    listener = await asyncio.start_server(lambda *_: None, "127.0.0.1", 0)
    port = listener.sockets[0].getsockname()[1]
    listener.close()
    await listener.wait_closed()
    settings = Settings(tmp_path / "data", tmp_path / ".env", tmp_path / "dist", port)
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings, [provider]), port=port, log_config=None, timeout_graceful_shutdown=2)
    )
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110
        await asyncio.sleep(0.01)
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers={"x-argus": "1"}) as client:
        yield client
    server.should_exit = True
    await asyncio.wait_for(task, 10)


async def test_answers_stream_and_survive_a_closed_page(tmp_path: Path) -> None:
    gates = [asyncio.Event(), asyncio.Event()]
    provider = FakeProvider(
        [TextDelta("one "), gates[0], TextDelta("two "), gates[1], TextDelta("three"), Finished("stop")]
    )
    async with serving(tmp_path, provider) as client:
        begun = (await client.post("/api/messages", json={**BLANK, "text": "Count"})).json()
        run = begun["messages"][-1]["id"]

        async def next_event(lines: AsyncIterator[str]) -> dict[str, object]:
            async with asyncio.timeout(2):
                async for line in lines:
                    if line:
                        return dict(json.loads(line))
            raise AssertionError("the stream ended")

        async with client.stream("GET", f"/api/runs/{run}/events") as reply:
            assert reply.headers["content-type"].startswith("application/x-ndjson")
            lines = reply.aiter_lines()
            text = str((await next_event(lines))["message"])
            while "one " not in text:
                text += str((await next_event(lines)).get("text", ""))
            gates[0].set()  # Arrives while the answer is still being written.
            while "two " not in text:
                text += str((await next_event(lines)).get("text", ""))
        # The page is gone now. The answer goes on without it.
        gates[1].set()
        for _ in range(100):
            done = (await client.get(f"/api/conversations/{begun['id']}")).json()
            if not done["running"]:
                break
            await asyncio.sleep(0.02)
        assert done["messages"][-1]["content"] == "one two three"
        assert provider.closed_early == 0


async def test_the_server_stops_while_someone_is_listening(tmp_path: Path) -> None:
    provider = FakeProvider([TextDelta("a"), asyncio.Event()])
    async with serving(tmp_path, provider) as client:
        begun = (await client.post("/api/messages", json={**BLANK, "text": "x"})).json()

        async def listen() -> None:
            async with client.stream("GET", f"/api/runs/{begun['messages'][-1]['id']}/events") as reply:
                async for _ in reply.aiter_lines():
                    pass

        listening = asyncio.create_task(listen())
        await until(lambda: provider.held)
        await asyncio.sleep(0.05)
    await asyncio.gather(listening, return_exceptions=True)
    assert provider.closed_early == 1
