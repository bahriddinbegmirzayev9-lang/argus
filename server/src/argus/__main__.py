"""Starts the server: `uv run --project server argus`.

The server runs as a second program below a small one that can go back to an earlier version of the code. Everything
else is loaded only when it is needed, so that a broken part cannot stop the way back.
"""

import argparse
import ctypes
import json
import logging
import signal
import socket
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from .supervisor import Supervisor, announce, data_folder, go_back, supervised

if TYPE_CHECKING:
    from .config import Settings

_ROOT = Path(__file__).resolve().parents[3]


def main() -> None:
    options = argparse.ArgumentParser(prog="argus", description="Runs Argus on this computer.")
    options.add_argument("--key", action="store_true", help="ask for the DeepSeek key, check it and save it")
    options.add_argument(
        "--forget-passphrase", action="store_true", help="remove the passphrase before the permissions"
    )
    options.add_argument("--go-back", action="store_true", help="go back to the version of the code before this one")
    options.add_argument("--window", action="store_true", help="also open the page in the browser")
    options.add_argument("--menu", choices=("on", "off"), help="put it into the menu of applications, or take it out")
    options.add_argument("--openapi", action="store_true", help="print the description of the API and exit")
    chosen = options.parse_args()
    if chosen.go_back:
        print(go_back(_ROOT))
    elif chosen.key:
        from .config import Settings
        from .key import ask_for_key

        ask_for_key(Settings.load())
    elif chosen.forget_passphrase:
        from .config import Settings

        remove_passphrase(Settings.load())
    elif chosen.openapi:
        from .app import create_app
        from .config import Settings

        print(json.dumps(create_app(Settings.load(), []).openapi(), ensure_ascii=False, indent=1))
    elif chosen.menu:
        from . import menu

        print(menu.add(_ROOT) if chosen.menu == "on" else menu.remove())
    elif supervised():
        serve()
    else:
        if chosen.window:
            from . import menu
            from .config import Settings

            port = Settings.load().port
            if menu.running(port):
                menu.show(port)
                return
            menu.show_when_ready(port)
        sys.exit(Supervisor([sys.executable, "-m", "argus"], _ROOT, data_folder(_ROOT)).run())


def serve() -> None:
    """The server itself."""
    import uvicorn

    from .app import create_app
    from .chat.prompt import NAME
    from .config import HOST, Settings
    from .logs import configure_logging

    # It must not go on alone if the program above it is killed.
    ctypes.CDLL(None).prctl(1, signal.SIGTERM)
    settings = Settings.load()
    configure_logging()
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((HOST, settings.port))
        except OSError:
            sys.exit(f"Port {settings.port} is in use. {NAME} may already be running: http://{HOST}:{settings.port}")
    logging.getLogger("argus").info("%s is at http://%s:%d", NAME, HOST, settings.port)

    def end() -> None:
        server.should_exit = True

    class Server(uvicorn.Server):
        async def startup(self, sockets: list[socket.socket] | None = None) -> None:
            await super().startup(sockets)
            if self.started:
                announce(settings.port)

    server = Server(
        uvicorn.Config(
            # Alone, it would end and nobody would start it again.
            create_app(settings, restart=end if supervised() else None),
            host=HOST,
            port=settings.port,
            log_config=None,
            access_log=False,
            server_header=False,
            timeout_graceful_shutdown=3,
        )
    )
    server.run()


def remove_passphrase(settings: "Settings") -> None:
    from .creator.mode import forget_passphrase
    from .db import Database

    if not settings.database.is_file():
        sys.exit("Nothing is stored yet, so there is no passphrase.")
    database = Database(settings.database)
    database.open()
    try:
        removed = database.run_now(forget_passphrase)
    finally:
        database.close()
    print("The passphrase was removed. A running server knows it at once." if removed else "No passphrase is set.")


if __name__ == "__main__":
    main()
