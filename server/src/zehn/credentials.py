"""Notices passwords and keys before they end up where they do not belong, such as in the memory."""

import re

from .common import redact

_PASSWORD = re.compile(
    r"(?:\b(?:password|passcode|passphrase|pin(?:[ -]?code)?|api[ -]?key|secret key|private key|token)\b"
    r"|\b(?:parol|maxfiy (?:kod|soʻz|soz|kalit)|pin[ -]?kod|api kalit)(?:i|im|imiz|ing|ini|imni)?\b"
    r"|\b(?:парол[ья]|пин[ -]?код|секретный ключ|ключ api|пароли))\s*"
    # Not every mention of a password holds one: "I forget my password often".
    r"(?:(?:is|are|for .{1,40}? is|bu|от .{1,40}?|для .{1,40}?)\s*)?(?:[:=—–-]\s*|\s)"
    r"[\"'«“`]?(?=\S*[\d_!@#$%^&*?+=/\\-])\S{4,}",
    re.I,
)
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_LONG = re.compile(
    r"(?<![\w/.-])(?=[A-Za-z0-9_\-+/=]*\d)(?=[A-Za-z0-9_\-+/=]*[A-Za-z])[A-Za-z0-9_\-+/=]{28,}(?![\w/.-])"
)
_CARD = re.compile(r"(?<![\d.,])(?:\d[ -]?){15,18}\d(?![\d.,])")


#: Uzcard and Humo.
_UZBEK_CARDS = ("8600", "5614", "9860")


def _is_card(number: str) -> bool:
    """The first digits of Uzbek cards, or the check digit that every payment card has."""
    digits = [int(char) for char in number if char.isdigit()]
    if len(digits) == 16 and "".join(map(str, digits[:4])) in _UZBEK_CARDS:
        return True
    doubled = [sum(divmod(digit * 2, 10)) for digit in digits[-2::-2]]
    return (sum(digits[-1::-2]) + sum(doubled)) % 10 == 0


def holds_secret(text: str) -> bool:
    return (
        redact(text) != text
        or _PASSWORD.search(text) is not None
        or _PRIVATE_KEY.search(text) is not None
        or _LONG.search(text) is not None
        or any(_is_card(found) for found in _CARD.findall(text))
    )
