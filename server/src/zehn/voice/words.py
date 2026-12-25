"""Writes numbers and signs out in Uzbek. The program that speaks would say 2026 as "two zero two six"."""

import re

_ONES = ("nol", "bir", "ikki", "uch", "toʻrt", "besh", "olti", "yetti", "sakkiz", "toʻqqiz")
_TENS = ("", "oʻn", "yigirma", "oʻttiz", "qirq", "ellik", "oltmish", "yetmish", "sakson", "toʻqson")
_THOUSANDS = ("", "ming", "million", "milliard", "trillion")
_MONTHS = "yanvar|fevral|mart|aprel|may|iyun|iyul|avgust|sentabr|oktabr|noyabr|dekabr"
_PARTS = {1: "oʻndan", 2: "yuzdan", 3: "mingdan"}
_SIGNS = {
    "%": "foiz", "°C": "daraja", "°": "daraja", "km/h": "kilometr soatiga", "km²": "kvadrat kilometr",
    "km": "kilometr",
    "m²": "kvadrat metr", "m³": "kub metr", "sm²": "kvadrat santimetr", "sm³": "kub santimetr", "sm": "santimetr",
    "mm": "millimetr", "kg": "kilogramm", "ml": "millilitr", "$": "dollar", "€": "yevro", "₽": "rubl",
    "MB": "megabayt", "GB": "gigabayt", "KB": "kilobayt",
}  # fmt: skip
_UNIT = "|".join(re.escape(sign) for sign in sorted(_SIGNS, key=len, reverse=True))
#: 12 000, 3,14 or 2026, with what belongs to it.
_NUMBER = re.compile(
    rf"(?<![\w.,])(?P<money>[$€₽])?(?P<whole>\d{{1,3}}(?:[ \u00a0\u202f]\d{{3}})+|\d+)(?:[.,](?P<part>\d{{1,3}}))?"
    rf"(?:\s?(?P<unit>{_UNIT})(?![\w²³])|(?P<nth>-(?=[^\W\d_])|(?=\s(?:{_MONTHS})\w*)))?",
    re.I,
)
_TIME = re.compile(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")
_MATH = {
    "=": "teng",
    "+": "plyus",
    "×": "karra",
    "÷": "boʻlingan",
    "≈": "taxminan",
    "<": "kichik",
    ">": "katta",
    "&": "va",
}


def number(value: int) -> str:
    if value == 0:
        return _ONES[0]
    groups = []
    for name in _THOUSANDS:
        value, group = divmod(value, 1000)
        if group:
            hundreds, rest = divmod(group, 100)
            tens, ones = divmod(rest, 10)
            words = [f"{_ONES[hundreds]} yuz" if hundreds > 1 else "yuz" if hundreds else "", _TENS[tens]]
            words.append(_ONES[ones] if ones else "")
            # One thousand is only "ming", but one million is "bir million".
            said = "" if name == "ming" and group == 1 else " ".join(filter(None, words))
            groups.append(f"{said} {name}".strip())
        if not value:
            break
    return " ".join(reversed(groups))


def ordinal(value: int) -> str:
    said = number(value)
    return said + ("nchi" if said[-1] in "aeiou" else "inchi")


def _said(found: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", found["whole"])
    # Longer ones are the number of a telephone, a card or a document. Those are said digit by digit.
    if len(digits) > 15 or (len(digits) > 1 and digits[0] == "0"):
        return " ".join(_ONES[int(digit)] for digit in digits) + (found["nth"] or "")
    value = int(digits)
    if found["nth"] is not None:
        return ordinal(value) + (" " if found["nth"] else "")
    said = number(value)
    if part := found["part"]:
        said += f" butun {_PARTS[len(part)]} {number(int(part))}"
    unit = found["unit"] or found["money"]
    names = {sign.casefold(): name for sign, name in _SIGNS.items()}
    return f"{said} {names[unit.casefold()]}" if unit else said


def uzbek(text: str) -> str:
    """The text as somebody would read it out."""
    text = _TIME.sub(
        lambda found: f"{number(int(found[1]))} {number(int(found[2])) if int(found[2]) else ''}".strip(), text
    )
    text = _NUMBER.sub(_said, text)
    return re.sub(r"\s([=+×÷≈<>&])(?=\s)", lambda found: f" {_MATH[found[1]]}", text)
