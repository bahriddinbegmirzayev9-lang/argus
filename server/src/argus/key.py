"""Asks for the DeepSeek key, checks it and keeps it in `.env`: `uv run --project server argus --key`.

The key is not shown while it is typed, so it stays off the screen and out of the shell's history.
"""

import asyncio
import os
import sys
from getpass import getpass
from pathlib import Path

import httpx
from dotenv import set_key

from .config import Settings, read_environment
from .errors import ErrorCode, ProviderError
from .providers.deepseek import DEFAULT_URL, Access, DeepSeek

VARIABLE = "DEEPSEEK_API_KEY"


def ask_for_key(settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
    if not sys.stdin.isatty():
        sys.exit("Run this in a terminal, so that the key can be typed without being shown.")
    try:
        key = getpass("Paste your DeepSeek key and press Enter (it stays invisible): ").strip()
    except (EOFError, KeyboardInterrupt):
        key = ""
    if not key:
        sys.exit("\nNo key was entered. Nothing has changed.")
    url = read_environment(settings.env_file).get("DEEPSEEK_BASE_URL", DEFAULT_URL)
    print("Checking it with DeepSeek ...")
    try:
        result = asyncio.run(_check(Access(key, url), transport))
    except ProviderError as error:
        if error.code is ErrorCode.BAD_KEY:
            sys.exit("DeepSeek does not accept this key. Nothing has changed.")
        result = f"The key could not be checked now ({error.code.value})."
    save(settings.env_file, key)
    print(result)
    print(f"Saved in {settings.env_file}. A running server uses it at once.")
    if VARIABLE in os.environ:
        print(f"Note: the environment variable {VARIABLE} is set too, and is used instead of the file.")


async def _check(access: Access, transport: httpx.AsyncBaseTransport | None) -> str:
    deepseek = DeepSeek(lambda: access, transport)
    try:
        models = await deepseek.models()
        balances = await deepseek.balance()
    finally:
        await deepseek.close()
    names = ", ".join(model.name for model in models) or "none"
    balance = ", ".join(f"{b.total} {b.currency}" for b in balances) or "unknown"
    return f"The key works. Models: {names}. Balance: {balance}."


def save(env_file: Path, key: str) -> None:
    """Writes the key into the file, which only this user can read. Its other lines stay as they are."""
    example = env_file.with_name(".env.example")
    is_new = not env_file.exists()
    env_file.touch(mode=0o600)
    env_file.chmod(0o600)
    if is_new and example.is_file():
        env_file.write_text(example.read_text("utf-8"), "utf-8")
    set_key(env_file, VARIABLE, key)
