"""Which memories come to mind with a question.

A question rarely uses the words of the memory that would help: "What shall I cook tonight?" and "I don't eat
meat" have none in common. So each memory also has words that people use when it matters (see `learning`), in
three languages. The rarer a word is among the memories, the more a match says.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..search import Rarity, cue_stems, met, stems, weight
from .store import Kept

MOST_FITTING = 8
MOST_ALWAYS = 40
#: How strongly a question has to point to a memory. Measured with 24 memories and 78 questions in Uzbek, Russian
#: and English (see `tests/test_relevance.py`): 40 of the 44 that a memory could help found one, and 9 of the 34
#: others were given one that they did not need. That costs little, while a missed allergy could do harm.
_NORMAL = 0.36
_LOW = 0.6
#: A long question is judged by its rarest words, or one match would never be enough.
_MOST_TELLING = 5
_SMALL = 30
#: Compared with the best one. The far weaker ones mostly share only one common word with the question.
_BESIDE_THE_BEST = 0.4
_LONGEST_QUESTION = 600


@dataclass(frozen=True, slots=True)
class Fitting:
    kept: Kept
    always: bool
    strength: float
    #: The words of the question that led to it.
    found_by: tuple[str, ...]


def gist(question: str) -> tuple[str, ...]:
    """The words that matter. Of a long text its start and end, where the question itself usually is."""
    if len(question) > _LONGEST_QUESTION:
        half = _LONGEST_QUESTION // 2
        question = f"{question[:half]} {question[-half:]}"
    return stems(question)


def recall(memories: Sequence[Kept], question: str) -> list[Fitting]:
    """The memories for every answer, then those that fit this question, best first."""
    always = [kept for kept in memories if kept.importance == "high"][:MOST_ALWAYS]
    known = {kept.id for kept in always}
    asked = gist(question)
    words = {kept.id: frozenset((*stems(kept.text), *cue_stems(kept.cues))) for kept in memories}
    rarity = Rarity.of(words.values(), least=_SMALL)
    telling = sorted((rarity(stem) for stem in asked), reverse=True)[:_MOST_TELLING]
    whole = math.sqrt(sum(value**2 for value in telling))
    fitting: list[Fitting] = []
    for kept in memories:
        if kept.id in known or not whole:
            continue
        hits = met(asked, words[kept.id])
        strength = sum(like * rarity(stem) * weight(stem) for stem, like in hits.items()) / whole
        if strength >= (_LOW if kept.importance == "low" else _NORMAL):
            fitting.append(Fitting(kept, False, strength, tuple(hits)))
    fitting.sort(key=lambda found: -found.strength)
    if fitting:
        limit = fitting[0].strength * _BESIDE_THE_BEST
        fitting = [found for found in fitting[:MOST_FITTING] if found.strength >= limit]
    return [*(Fitting(kept, True, 1.0, ()) for kept in always), *fitting]
