"""Which speech models this computer has, and what each of them is good for.

Argus reads models for faster-whisper. Other programs keep theirs in a folder that they all share, Hugging Face's
cache. Those are used as they are, and never changed. Argus's own would be in its data folder.
"""

import json
import os
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..schemas import OwnLanguage, SpeechModel, SpeechPolicy

LANGUAGES: tuple[OwnLanguage, ...] = ("uz", "ru", "en")
#: For each language the first model that can write it down.
USUAL = SpeechPolicy(uz=None, ru=None, en=None)

#: Without a fitting graphics card. The first ones write faster than people speak, those at the end do not.
_ORDER = ("small", "base", "medium", "turbo", "large", "tiny")
#: Compared on this kind of computer: the best text of those that are fast enough.
_BEST = ("aslon1213/whisper-small-uz-with-uzbekvoice-ct2",)

_WORDS: dict[str, OwnLanguage] = {
    "uz": "uz", "uzb": "uz", "uzbek": "uz", "uzbekvoice": "uz", "uzbekistan": "uz",
    "ru": "ru", "rus": "ru", "russian": "ru",
    "en": "en", "eng": "en", "english": "en", "distil": "en",
}  # fmt: skip
#: Words in the names of models that say nothing about a language. With any other word, nobody knows what it is for.
_GENERAL = re.compile(
    r"faster|whisper|openai|tiny|base|small|medium|large|turbo|ct2?|ctranslate2?|int\d*|float\d*|fp\d*|bf\d*|v\d*"
    r"|multilingual|quantized|model|fast|finetuned?|\d+"
)


@dataclass(frozen=True, slots=True)
class Found:
    model: SpeechModel
    path: Path
    #: What a program has to see to open it: the folder, and where the files in it lead to.
    needs: tuple[Path, ...]
    #: It was made for many languages, so it can also tell which one is spoken.
    general: bool


def shared_places() -> list[Path]:
    """Where other programs keep their models."""
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    home = Path(os.environ.get("HF_HOME") or cache / "huggingface")
    return [Path(os.environ.get("HF_HUB_CACHE") or home / "hub")]


def installed(places: Iterable[Path]) -> list[Found]:
    found: dict[str, Found] = {}
    for place in places:
        if not place.is_dir():
            continue
        for folder in sorted(place.iterdir()):
            for name, path in _versions(folder):
                one = _look_at(name, path)
                if one is not None:
                    found.setdefault(name, one)
    return sorted(found.values(), key=lambda one: _rank(one.model.id, one.model.size))


def _versions(folder: Path) -> list[tuple[str, Path]]:
    """The name of a model and the folder of its newest version."""
    if not folder.is_dir():
        return []
    if folder.name.startswith("models--"):
        versions = sorted((folder / "snapshots").glob("*/model.bin"), key=lambda path: path.lstat().st_mtime)
        return [("/".join(folder.name.split("--")[1:]), versions[-1].parent)] if versions else []
    return [(folder.name, folder)]


def _look_at(name: str, path: Path) -> Found | None:
    # Without its list of words the library would fetch one from the internet.
    if not all((path / file).is_file() for file in ("model.bin", "config.json", "tokenizer.json")):
        return None
    try:
        about = json.loads((path / "config.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(about, dict) or "suppress_ids_begin" not in about:
        return None  # The same kind of file, but it translates or writes, and hears nothing.
    words = [word for word in re.split(r"[^a-z0-9]+", name.rpartition("/")[2].lower()) if word]
    named = {_WORDS[word] for word in words if word in _WORDS}
    if not named and not all(_GENERAL.fullmatch(word) for word in words):
        return None
    many = len(about.get("lang_ids") or []) > 1
    # Whisper itself learned from very little Uzbek, and what it writes down of it is of no use.
    languages: list[OwnLanguage] = sorted(named, key=LANGUAGES.index) if named else ["ru", "en"] if many else ["en"]
    files = [file for file in path.iterdir() if file.is_file()]
    model = SpeechModel(
        id=name,
        label=name.rpartition("/")[2],
        languages=languages,
        size=sum(file.stat().st_size for file in files),
    )
    leads_to = (Path(os.path.normpath(path / file.readlink())) for file in files if file.is_symlink())
    return Found(model, path, (path, *leads_to), general=many and not named)


def _rank(name: str, size: int) -> tuple[bool, int, int]:
    """The usual ones first."""
    words = re.split(r"[^a-z0-9]+", name.lower())
    kind = next((_ORDER.index(word) for word in reversed(words) if word in _ORDER), len(_ORDER))
    return name not in _BEST, kind, size


def for_language(models: Sequence[Found], language: OwnLanguage, wished: str | None) -> Found | None:
    """The wished model if it is there, or else the usual one."""
    able = [one for one in models if language in one.model.languages]
    return next((one for one in able if one.model.id == wished), able[0] if able else None)


def in_use(models: Sequence[Found], policy: SpeechPolicy) -> dict[OwnLanguage, Found]:
    """What writes down each language now. A language that no model understands is missing."""
    chosen = {language: for_language(models, language, getattr(policy, language)) for language in LANGUAGES}
    return {language: one for language, one in chosen.items() if one is not None}
