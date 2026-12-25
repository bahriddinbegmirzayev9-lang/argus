"""Creator Mode: the only way to change the assistant's rules and character.

It is on for one page at a time and ends by itself. Every change needs the token that only this page was given, so
nothing else that reaches the server, not even a program that runs for the assistant, can make one. Right after the
assistant has used the mouse or the keyboard, no change is taken at all.

A passphrase can be set on top. It keeps other people at this computer out. It does not protect from someone who
can read the files of this user: with those, `argus --forget-passphrase` removes it.
"""

import asyncio
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass

from pydantic import BaseModel

from .. import choices
from ..common import Connection, now_ms
from ..db import Database
from ..desktop.hand import Hand
from ..errors import AppError, ErrorCode
from ..journal import write as note_down

IDLE_MINUTES = 15
_IDLE = IDLE_MINUTES * 60.0
_LONGEST = 8 * 3600.0
_TRIES = 5
_PAUSE = 60.0
_COST = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}


class Lock(BaseModel):
    """What is kept of the passphrase. It cannot be found out from this."""

    salt: str = ""
    hash: str = ""


@dataclass(slots=True)
class _Session:
    began: float
    used: float


def _hash(passphrase: str, salt: bytes) -> str:
    return hashlib.scrypt(passphrase.encode(), salt=salt, **_COST).hex()


def locked(db: Connection) -> bool:
    return bool(choices.read(db, Lock()).hash)


def forget_passphrase(db: Connection) -> bool:
    if not locked(db):
        return False
    choices.write(db, Lock())
    note_down(db, "zehn", "passphrase_removed")
    return True


class Mode:
    def __init__(self, database: Database, hand: Hand | None = None) -> None:
        self._database = database
        self._hand = hand or Hand()
        self._sessions: dict[str, _Session] = {}
        self._failed = 0
        self._wait_until = 0.0

    def until(self, token: str | None) -> int | None:
        """When the mode ends if nothing more happens, in milliseconds since 1970. None if it is off."""
        now = time.monotonic()
        session = self._sessions.get(token or "")
        if session is None:
            return None
        left = min(session.used + _IDLE, session.began + _LONGEST) - now
        if left <= 0:
            del self._sessions[token or ""]
            return None
        return now_ms() + round(left * 1000)

    def require(self, token: str | None) -> None:
        """Lets a change through, and keeps the mode on for another while."""
        if self.until(token) is None:
            raise AppError(403, ErrorCode.CREATOR_ONLY, "Creator Mode is off")
        self._hand.require()
        self._sessions[token or ""].used = time.monotonic()

    async def turn_on(self, passphrase: str | None) -> str:
        self._hand.require()
        lock = await self._database.run(lambda db: choices.read(db, Lock()))
        if lock.hash:
            await self._check(passphrase, lock)
        token = secrets.token_urlsafe(32)
        now = time.monotonic()
        # Whoever turns it on ends it everywhere else.
        self._sessions = {token: _Session(now, now)}
        await self._database.run(lambda db: note_down(db, "creator", "mode_on"))
        return token

    async def _check(self, passphrase: str | None, lock: Lock) -> None:
        if time.monotonic() < self._wait_until:
            raise AppError(429, ErrorCode.WAIT, "too many wrong passphrases")
        given = await asyncio.to_thread(_hash, passphrase or "", bytes.fromhex(lock.salt))
        if hmac.compare_digest(given, lock.hash):
            self._failed = 0
            return
        if passphrase:
            self._failed += 1
            if self._failed >= _TRIES:
                self._failed = 0
                self._wait_until = time.monotonic() + _PAUSE
            await self._database.run(lambda db: note_down(db, "zehn", "mode_refused"))
        raise AppError(403, ErrorCode.WRONG_PASSPHRASE)

    async def turn_off(self, token: str | None) -> None:
        if self._sessions.pop(token or "", None) is not None:
            await self._database.run(lambda db: note_down(db, "creator", "mode_off"))

    def end(self) -> None:
        """Ends the mode everywhere, for example because another state of the data was restored."""
        self._sessions.clear()

    async def set_passphrase(self, passphrase: str | None) -> None:
        if passphrase is None:
            await self._database.run(forget_passphrase)
            return
        salt = secrets.token_bytes(16)
        lock = Lock(salt=salt.hex(), hash=await asyncio.to_thread(_hash, passphrase, salt))

        def work(db: Connection) -> None:
            choices.write(db, lock)
            note_down(db, "creator", "passphrase_set")

        await self._database.run(work)
