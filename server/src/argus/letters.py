"""How Uzbek letters are written.

"oʻ" and "gʻ" are letters of their own, and every model writes their mark in another way, sometimes in several ways
in one text. In all other places the mark is the one of "maʼno".
"""

import re

from .chat.language import guess

_LETTER = re.compile(r"(?<=[oOgG])[ʻʼ‘’'`´]")
_MARK = re.compile(r"(?<=[^\W\d_oOgG])[ʻʼ‘’'`´](?=[^\W\d_])")


def uzbek(text: str) -> str:
    """The same text with the right marks."""
    return _MARK.sub("ʼ", _LETTER.sub("ʻ", text))


def tidy(text: str) -> str:
    """What a model wrote, if it is Uzbek with the right marks. Other languages use them in other ways."""
    return uzbek(text) if guess(text) == "Uzbek" else text
