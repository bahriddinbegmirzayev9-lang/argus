"""Uzbek in Cyrillic letters. The natural voice for Uzbek learned to read from a book that was printed in them."""

import re

_APOSTROPHES = str.maketrans(dict.fromkeys("ʻʼ‘’`´ʹ′", "'"))
#: The longer ones first. The voice does not know ц, щ and ы.
_LETTERS = (
    ("yo'", "йў"), ("o'", "ў"), ("g'", "ғ"), ("s'h", "сҳ"), ("sh", "ш"), ("ch", "ч"),
    ("yo", "ё"), ("yu", "ю"), ("ya", "я"), ("ye", "е"), ("ц", "тс"), ("щ", "шч"), ("ы", "и"),
    ("a", "а"), ("b", "б"), ("c", "к"), ("d", "д"), ("f", "ф"), ("g", "г"), ("h", "ҳ"), ("i", "и"), ("j", "ж"),
    ("k", "к"), ("l", "л"), ("m", "м"), ("n", "н"), ("o", "о"), ("p", "п"), ("q", "қ"), ("r", "р"), ("s", "с"),
    ("t", "т"), ("u", "у"), ("v", "в"), ("w", "в"), ("x", "х"), ("y", "й"), ("z", "з"), ("e", "е"), ("'", "ъ"),
)  # fmt: skip
#: How letters are called, for abbreviations that nobody could say as a word.
_NAMES = {
    "a": "a", "b": "be", "c": "se", "d": "de", "e": "e", "f": "ef", "g": "ge", "h": "ha", "i": "i", "j": "je",
    "k": "ka", "l": "el", "m": "em", "n": "en", "o": "o", "p": "pe", "q": "qe", "r": "er", "s": "es", "t": "te",
    "u": "u", "v": "ve", "w": "ve", "x": "iks", "y": "ye", "z": "ze",
}  # fmt: skip
_ABBREVIATION = re.compile(r"(?<![\w'])(?:[B-DF-HJ-NP-TV-Z]{2,5}|AI|API|URL|USB|CPU|GPU|IT)(?![\w])")
#: At the beginning of a word and after a vowel, "e" has a letter of its own.
_OPEN_E = re.compile(r"(?<![^\W\d_'])e|(?<=[aeiouаеёиоуўэюя])e", re.I)


def cyrillic(text: str) -> str:
    text = text.translate(_APOSTROPHES)
    text = _ABBREVIATION.sub(lambda found: " ".join(_NAMES[letter] for letter in found[0].lower()), text)
    text = _OPEN_E.sub("э", text.lower())
    for latin, letter in _LETTERS:
        text = text.replace(latin, letter)
    return text
