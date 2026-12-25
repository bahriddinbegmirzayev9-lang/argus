import os
import socket
from pathlib import Path

import httpx
import pytest

from argus.common import redact
from argus.config import Settings
from argus.logs import RedactingFormatter
from argus.security import connection_owner


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8765", "127.0.0.1:9999", "localhost", ""])
async def test_refuses_foreign_addresses(api: httpx.AsyncClient, host: str) -> None:
    answer = await api.get("/api/status", headers={"host": host})
    assert answer.status_code == 403
    assert answer.json()["error"]["code"] == "forbidden"


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765", "localhost:5273", "127.0.0.1:5273"])
async def test_accepts_its_own_addresses(api: httpx.AsyncClient, host: str) -> None:
    assert (await api.get("/api/status", headers={"host": host})).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"origin": "https://evil.example"},
        {"origin": "null"},
        {"origin": "http://localhost:3000"},
        {"sec-fetch-site": "cross-site"},
        {"sec-fetch-site": "same-site"},
    ],
)
async def test_refuses_other_pages(api: httpx.AsyncClient, headers: dict[str, str]) -> None:
    assert (await api.get("/api/conversations", headers=headers)).status_code == 403


async def test_changes_need_the_client_header(api: httpx.AsyncClient) -> None:
    del api.headers["x-argus"]
    assert (await api.post("/api/stop")).status_code == 403
    assert (await api.post("/api/stop", headers={"x-argus": "1"})).status_code == 200


async def test_large_bodies_are_refused_before_reading(api: httpx.AsyncClient) -> None:
    headers = {"content-length": str(10**9), "x-file-name": "a"}
    assert (await api.post("/api/files", headers=headers)).status_code == 413


async def test_responses_carry_protective_headers(api: httpx.AsyncClient) -> None:
    for path in ("/api/status", "/", "/api/nothing"):
        headers = (await api.get(path)).headers
        assert "default-src 'self'" in headers["content-security-policy"]
        assert "img-src 'self' data: blob:" in headers["content-security-policy"]
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"


async def test_files_outside_the_interface_are_not_served(settings: Settings, api: httpx.AsyncClient) -> None:
    settings.web_dist.mkdir()
    (settings.web_dist / "index.html").write_text("the interface")
    settings.env_file.write_text("DEEPSEEK_API_KEY=sk-very-secret")
    for path in ("/../.env", "/%2e%2e/.env", "/..%2f.env", "/assets/%2e%2e/%2e%2e/.env", "//etc/passwd"):
        answer = await api.get(path)
        assert "secret" not in answer.text and "root:" not in answer.text
    assert (await api.get("/c/0123456789abcdef")).text == "the interface"
    assert (await api.get("/assets/gone.js")).status_code == 404
    assert (await api.get("/api/gone")).json()["error"]["code"] == "not_found"


def test_connection_owner_is_the_user_at_the_other_end() -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        with socket.create_connection(("127.0.0.1", port)) as client:
            owner, inode = connection_owner(client.getsockname()[1], port) or (None, 0)
            assert owner == os.getuid() and inode == os.fstat(client.fileno()).st_ino
        assert connection_owner(1, port) is None


def test_connection_owner_reads_the_right_column(tmp_path: Path) -> None:
    table = tmp_path / "tcp"
    table.write_text(
        "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
        "   0: 0100007F:223D 0100007F:D431 01 00000000:00000000 00:00000000 00000000  1000        0 1 1 0 0\n"
        "   1: 0100007F:D431 0100007F:223D 01 00000000:00000000 00:00000000 00000000  1001        0 2 1 0 0\n"
    )
    assert connection_owner(0xD431, 0x223D, table) == (1001, 2)


def test_secrets_never_reach_the_log() -> None:
    import logging
    import sys

    assert redact("key sk-abcdef1234567890 end") == "key [secret] end"
    assert redact("Authorization: Bearer abc.def-123") == "Authorization: [secret]"
    assert redact("Your api key: ****0000 is invalid") == "Your api key: [secret] is invalid"
    try:
        raise ValueError("sk-abcdef1234567890")
    except ValueError:
        record = logging.LogRecord("x", logging.ERROR, "", 0, "failed %s", ("sk-1234567890",), sys.exc_info())
    line = RedactingFormatter("%(message)s").format(record)
    assert "sk-" not in line and line.count("[secret]") >= 2
