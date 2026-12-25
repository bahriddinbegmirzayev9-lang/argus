from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest

from argus import menu

ROOT = Path(__file__).resolve().parents[2]


def test_it_can_be_put_into_the_menu_and_taken_out(tmp_path: Path) -> None:
    other = tmp_path / "applications/other.desktop"
    other.parent.mkdir(parents=True)
    other.write_text("not mine")
    assert "argus --menu off" in menu.add(ROOT, tmp_path)
    entry = (tmp_path / "applications/argus.desktop").read_text()
    assert 'Exec="' in entry
    assert 'argus" --window' in entry
    # What it starts can be seen, and ended by closing its window.
    assert "Terminal=true" in entry
    assert (tmp_path / "icons/hicolor/scalable/apps/argus.svg").read_text().startswith("<svg")
    menu.add(ROOT, tmp_path)
    assert "taken out" in menu.remove(tmp_path)
    assert "is not in the menu" in menu.remove(tmp_path)
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == [other]


def test_odd_folders_are_written_as_the_rules_want_it() -> None:
    assert menu._quoted(Path("/a b/100%/$x")) == '"/a b/100%%/\\\\$x"'


@pytest.fixture
def somebody_else() -> Iterator[int]:
    class Other(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"name": "Other"}')

        def log_message(self, *_: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Other)
    Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port
    server.shutdown()
    server.server_close()


def test_only_argus_counts_as_running(somebody_else: int) -> None:
    assert not menu.running(somebody_else)
    assert not menu.running(1)
