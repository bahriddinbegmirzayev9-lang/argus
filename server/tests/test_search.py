"""Finding words again, however they were spelled, and what a question is about."""

import json
from pathlib import Path

import pytest

from argus.search import Rarity, around, cue_stems, likeness, match_expression, met, simplify, stems

#: The page spells in the same way, in web/src/i18n/plain.ts, and its tests read the same file.
SPELLINGS = json.loads((Path(__file__).parent / "spellings.json").read_text())


@pytest.mark.parametrize("spellings", SPELLINGS["same"], ids=lambda spellings: spellings[0])
def test_different_spellings_are_the_same(spellings: list[str]) -> None:
    assert len({simplify(spelling) for spelling in spellings}) == 1


def test_words_are_spelled_in_one_simple_way() -> None:
    assert {word: simplify(word) for word in SPELLINGS["simple"]} == SPELLINGS["simple"]


def test_what_is_typed_never_acts_as_an_operator() -> None:
    assert match_expression('salom OR "x* NEAR(') == '"salom"* "or"* "h"* "near"*'
    assert match_expression("?! — …") is None


@pytest.mark.parametrize(
    ("question", "about"),
    [
        ("Hisobotni qanday tayyorlayman?", {"hisobot"}),
        ("Shartnomalarimizdagi muddat qachon tugaydi?", {"shartnom", "muddat"}),
        ("Как мне подготовить отчёт?", {"otchet"}),
        ("Какие планеты больше Земли?", {"planet"}),
        ("How do I descale the coffee machine?", {"descal", "coffe", "machin"}),
        ("Which batteries need charging?", {"battery", "charg"}),
        ("Ҳисоботни қандай тайёрлайман?", {"hisobot"}),
    ],
)
def test_the_subject_of_a_question(question: str, about: set[str]) -> None:
    assert about <= set(stems(question)), stems(question)


def test_words_that_every_question_has_are_left_out() -> None:
    for question in ("Nima qilsam boʻladi?", "Что мне делать?", "What should I do now?", "Buni qanday qilish kerak?"):
        assert len(stems(question)) <= 1, stems(question)


def test_endings_do_not_matter_but_other_words_do() -> None:
    assert likeness("loyih", "loyihalash") >= 0.0
    [a], [b] = stems("restoranlarimizda"), stems("restoran")
    assert likeness(a, b) >= 0.7
    # Names and short words that only begin alike are different.
    for one, other in (("amir", "amin"), ("work", "word"), ("2026", "2027")):
        assert likeness(one, other) == 0.0


def test_a_word_in_every_text_says_little() -> None:
    texts = [("zehn", f"word{number}") for number in range(30)]
    rarity = Rarity.of(texts)
    assert rarity("zehn") < 0.1 < rarity("word3")
    assert met(("zehn", "word3"), ("zehn", "other")) == {"zehn": 1.0}


def test_cues_are_read_in_every_language() -> None:
    assert {"ovqat", "restoran"} <= set(cue_stems(["ovqatlar", "restoranda"]))
    assert set(cue_stems(["рестораны"])) & set(stems("Посоветуй ресторан"))
    assert set(cue_stems(["recipes"])) & set(stems("Give me a recipe for the dinner"))


def test_the_excerpt_shows_what_was_found() -> None:
    text = "Birinchi gap bu yerda. " * 20 + "Oylik ijara haqi 4 500 000 soʻm. " + "Oxirgi gap. " * 20
    found = around(text, stems("Ijara haqi qancha?"))
    assert "".join(part.text for part in found if part.hit).startswith("ijara")
    assert len("".join(part.text for part in found)) < 400
