"""The names under which the page shows models. What each of them really is stays in `Model.origin`."""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace

from .base import Model

_OWN = "Argus"


def _words(name: str) -> list[str]:
    """What tells a model apart from others of its family: `qwen3-coder:30b` gives Coder and 30B."""
    parts = re.split(r"[-:_\s]+", name.rpartition("/")[2].removesuffix(":latest"))[1:]
    return [part.upper() if re.fullmatch(r"[\d.]+[bkm]", part, re.I) else part.capitalize() for part in parts if part]


def _named(model: Model) -> str:
    if model.provider not in ("deepseek", "ollama"):
        return model.label
    words = _words(model.name)
    if model.provider == "deepseek":
        # Without the version: "deepseek-v4-pro" is Pro.
        words = [word for word in words if not re.fullmatch(r"V?[\d.]+", word)]
    if not words:
        words = [model.label]
    return " ".join([_OWN, *(["Local"] if model.local else []), *words])


def renamed(models: Sequence[Model]) -> list[Model]:
    """Two models never have the same name. If they would, what they are stands beside it."""
    names = [_named(model) for model in models]
    often = Counter(names)
    return [
        replace(model, origin=model.label, label=name if often[name] == 1 else f"{name} ({model.label})")
        for model, name in zip(models, names, strict=True)
    ]
