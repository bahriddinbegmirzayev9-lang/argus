"""Puts Argus into the menu of applications, and opens its page. Only ever on the user's own command.

Chosen from the menu, it runs in a window of the terminal: as long as that window is there, so is the server, and
closing it ends both. Nothing goes on unseen in the background.
"""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from .chat.prompt import NAME
from .config import HOST

_ENTRY = "applications/argus.desktop"
_SIGN = "icons/hicolor/scalable/apps/argus.svg"
_PATIENCE = 60


def _shared() -> Path:
    given = os.environ.get("XDG_DATA_HOME", "")
    return Path(given) if given.startswith("/") else Path.home() / ".local/share"


def _quoted(path: Path) -> str:
    """As the rules for such entries want it."""
    text = str(path)
    for sign in '\\"`$':
        text = text.replace(sign, f"\\{sign}")
    return '"' + text.replace("\\", "\\\\").replace("%", "%%") + '"'


def add(root: Path, folder: Path | None = None) -> str:
    folder = folder or _shared()
    program = Path(sys.executable).with_name("argus")
    entry, sign = folder / _ENTRY, folder / _SIGN
    for place in (entry, sign):
        place.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root / "web/public/mark.svg", sign)
    entry.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={NAME}\n"
        "Comment=Personal assistant on this computer\n"
        "Comment[uz]=Shu kompyuterdagi shaxsiy yordamchi\n"
        "Comment[ru]=Личный помощник на этом компьютере\n"
        f"Exec={_quoted(program)} --window\n"
        "Icon=argus\n"
        "Terminal=true\n"
        "Categories=Utility;\n",
        "utf-8",
    )
    return f"{NAME} is in the menu of applications now. To take it out again: argus --menu off\n{entry}\n{sign}"


def remove(folder: Path | None = None) -> str:
    folder = folder or _shared()
    there = [place for place in (folder / _ENTRY, folder / _SIGN) if place.is_file()]
    for place in there:
        place.unlink()
    return f"{NAME} was taken out of the menu." if there else f"{NAME} is not in the menu."


def running(port: int) -> bool:
    """Whether it is Argus that answers there."""
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/api/status", timeout=2) as answer:
            return bool(json.load(answer)["name"] == NAME)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def show(port: int) -> None:
    """Opens the page in the browser that the user has chosen for the computer."""
    opener = shutil.which("xdg-open")
    if opener is None:
        print(f"{NAME}: http://{HOST}:{port}")
        return
    subprocess.Popen(  # noqa: S603
        [opener, f"http://{HOST}:{port}"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def show_when_ready(port: int) -> threading.Thread:
    def wait() -> None:
        end = time.monotonic() + _PATIENCE
        while time.monotonic() < end:
            if running(port):
                show(port)
                return
            time.sleep(0.3)

    waiting = threading.Thread(target=wait, daemon=True)
    waiting.start()
    return waiting
