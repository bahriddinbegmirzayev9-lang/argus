"""What kind of desktop the user is logged in to. That decides what can be done with it at all."""

import os
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

type Kind = Literal["x11", "wayland", "none"]

#: What a program of the user's session needs to know. Nothing else of this server's environment is given to one:
#: a key for a model could be in there.
_PASSED_ON = """
DISPLAY XAUTHORITY WAYLAND_DISPLAY DBUS_SESSION_BUS_ADDRESS HOME USER LOGNAME SHELL PATH LANG LANGUAGE DESKTOP_SESSION
KDE_FULL_SESSION KDE_SESSION_VERSION KDE_SESSION_UID KDE_APPLICATIONS_AS_SCOPE GTK_THEME GTK_IM_MODULE QT_IM_MODULE
XMODIFIERS QT_QPA_PLATFORMTHEME SESSION_MANAGER
"""
_NAMES = frozenset(_PASSED_ON.split())


@dataclass(frozen=True, slots=True)
class Session:
    kind: Kind
    #: Such as "KDE". Empty if it does not say.
    desktop: str
    display: str
    environment: Mapping[str, str]
    #: Whether the names and places of buttons can be asked for.
    names: bool


def look(environment: Mapping[str, str] | None = None) -> Session:
    env = os.environ if environment is None else environment
    given = {name: env[name] for name in env if name in _NAMES or name.startswith(("XDG_", "LC_"))}
    display = env.get("DISPLAY", "")
    kind: Kind = "none"
    if env.get("WAYLAND_DISPLAY") or env.get("XDG_SESSION_TYPE") == "wayland":
        # There, one program may neither see nor control another one, not even with the help of X11.
        kind = "wayland"
    elif display:
        kind = "x11"
    desktop = env.get("XDG_CURRENT_DESKTOP", "").split(":")[0]
    return Session(kind, desktop, display, given, names=shutil.which("python3", path="/usr/bin") is not None)
