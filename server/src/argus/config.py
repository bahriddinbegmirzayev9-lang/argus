"""Where things live and which options are set. Secrets are read here and nowhere else."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from .speech.models import shared_places

PROJECT_ROOT = Path(__file__).resolve().parents[3]

HOST = "127.0.0.1"
#: The web development server and its preview, which forward requests to this backend.
WEB_DEV_PORTS = (5273, 5274)

_VARIABLES = (
    "DEEPSEEK_API_KEY",
    "DEEPSEEK_BASE_URL",
    "OLLAMA_BASE_URL",
    "OLLAMA_CONTEXT",
    "ARGUS_DATA_DIR",
    "ARGUS_EXTRAS",
    "ARGUS_PORT",
    "ARGUS_SEARCH_URL",
)


def read_environment(env_file: Path) -> dict[str, str]:
    """Values from `.env`, overridden by real environment variables.

    Read again on every call, so a key added to `.env` works without a restart.
    """
    found = dotenv_values(env_file, interpolate=False) if env_file.is_file() else {}
    merged = {**found, **{name: os.environ[name] for name in _VARIABLES if name in os.environ}}
    return {name: value.strip() for name in _VARIABLES if (value := merged.get(name)) and value.strip()}


@dataclass(frozen=True, slots=True)
class Settings:
    data_dir: Path
    env_file: Path
    web_dist: Path
    port: int = 8765
    #: Where to look for a desktop, such as DISPLAY. None: in the environment of this server.
    surroundings: Mapping[str, str] | None = None
    #: Folders with speech models.
    speech: tuple[Path, ...] = ()
    #: Below these places, folders can be opened for the assistant. Empty means the usual ones.
    roots: tuple[Path, ...] = ()
    #: The folder with the program itself.
    program: Path = PROJECT_ROOT
    #: The Learning Center, skills and Creator Mode. They are off unless `.env` turns them on.
    extras: bool = True

    @property
    def database(self) -> Path:
        return self.data_dir / "zehn.db"

    @property
    def files(self) -> Path:
        return self.data_dir / "files"

    @property
    def library(self) -> Path:
        return self.data_dir / "library"

    @property
    def bodies(self) -> Path:
        """Three-dimensional objects of the user's."""
        return self.data_dir / "bodies"

    @property
    def models(self) -> Path:
        """Files that recognise something, and that the user has let Argus fetch."""
        return self.data_dir / "models"

    @property
    def work(self) -> Path:
        """The assistant's own folder."""
        return self.data_dir / "work"

    @property
    def kept(self) -> Path:
        """Former states of files that the assistant has changed."""
        return self.data_dir / "kept"

    @property
    def rooms(self) -> Path:
        """Where programs run that a model has written. Nothing stays there."""
        return self.data_dir / "rooms"

    @property
    def protected(self) -> tuple[Path, ...]:
        """What no folder may contain that is opened for the assistant: Argus itself, its data and its keys."""
        return (PROJECT_ROOT, self.data_dir, self.env_file)

    @property
    def ports(self) -> frozenset[int]:
        return frozenset({self.port, *WEB_DEV_PORTS})

    @classmethod
    def load(cls, root: Path = PROJECT_ROOT) -> "Settings":
        env_file = root / ".env"
        env = read_environment(env_file)
        data_dir = (root / Path(env.get("ARGUS_DATA_DIR", "data")).expanduser()).resolve()
        return cls(
            data_dir=data_dir,
            env_file=env_file,
            web_dist=root / "web" / "dist",
            port=int(env.get("ARGUS_PORT", "8765")),
            speech=(data_dir / "models" / "speech", *shared_places()),
            program=root,
            extras=env.get("ARGUS_EXTRAS", "").lower() == "on",
        )


def readable_by_others(path: Path) -> bool:
    return path.is_file() and bool(path.stat().st_mode & 0o077)
