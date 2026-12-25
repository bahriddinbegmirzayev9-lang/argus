"""How well questions find what helps, measured with an invented person and invented documents.

The limits are a little below what was measured, so a change that makes it clearly worse fails here.
"""

import json
from collections.abc import Iterator
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from argus.chat.material import pick
from argus.common import Connection
from argus.db import Database
from argus.knowledge import sources
from argus.knowledge.passages import cut
from argus.memory.recall import recall
from argus.memory.store import Kept
from argus.providers.base import Model
from argus.schemas import ReadingWishes

TEXTS = Path(__file__).parent / "texts"
SAMPLE: dict[str, Any] = json.loads((TEXTS / "notes.json").read_text())


def note(entry: dict[str, Any], importance: Any = "normal") -> Kept:
    return Kept(entry["id"], entry["text"], tuple(entry["cues"]), "person", importance, False, True, 0)


NOTES = [note(entry) for entry in SAMPLE["notes"]]


def test_questions_bring_the_right_memories_to_mind() -> None:
    helped = needless = 0
    for question in SAMPLE["questions"]:
        found = {fitting.kept.id for fitting in recall(NOTES, question["text"])}
        helped += bool(found & set(question["helped_by"]))
        needless += len(found - set(question["helped_by"]))
    assert helped >= 39, f"{helped} of {len(SAMPLE['questions'])}"
    assert needless <= 22


def test_other_questions_bring_hardly_anything_to_mind() -> None:
    assert sum(len(recall(NOTES, question)) for question in SAMPLE["unrelated"]) <= 10


def test_importance_decides_how_easily_a_memory_comes_to_mind() -> None:
    [meat] = [entry for entry in SAMPLE["notes"] if entry["id"] == "meat"]
    others = [kept for kept in NOTES if kept.id != "meat"]
    always = recall([note(meat, "high"), *others], "Yorugʻlik tezligi qancha?")
    assert [(found.kept.id, found.always) for found in always] == [("meat", True)]
    assert "meat" in {found.kept.id for found in recall([note(meat), *others], "Kechki ovqatga nima pishirsam?")}


#: Questions, and words that the right passage contains.
ASKED = [
    ("Ijara haqi har oy qancha?", "4 500 000"),
    ("Ijara shartnomasi qachon tugaydi?", "31-avgust"),
    ("Shartnomani muddatidan oldin bekor qilsam nima bo'ladi?", "30 kun"),
    ("Uyda mushuk boqsam bo'ladimi, shartnomada nima deyilgan?", "hayvon"),
    ("Garov puli qaytariladimi?", "Garov"),
    ("Kommunal to'lovlarni kim to'laydi?", "gaz, suv"),
    ("To'lovni kechiktirsam penya qancha?", "penya"),
    ("Кто отвечает за склад?", "Тимур"),
    ("До скольки принимают товар?", "16:00"),
    ("При какой температуре хранить лекарства?", "от 2 до 8"),
    ("Когда проходит инвентаризация?", "в июне"),
    ("Какой штраф за курение на складе?", "300 000"),
    ("Что делать, если в накладной расхождение?", "акт"),
    ("How do I descale the coffee machine?", "descaler"),
    ("What does error E5 mean?", "overheating"),
    ("How long is the warranty?", "24 months"),
    ("How do I make milk foam?", "steam wand"),
    ("The orange lamp is blinking", "orange lamp"),
    ("Yiliga necha kun ta'til beriladi?", "21 ish kuni"),
    ("Kasal bo'lsam kimga xabar beraman?", "rahbar"),
    ("Масофадан ишлаш мумкинми?", "Masofadan"),
    ("Safar xarajatlari qanday qoplanadi?", "250 000"),
    ("Ish vaqti soat nechida boshlanadi?", "9:00"),
    ("Ta'til arizasini qachon topshirish kerak?", "ikki hafta"),
]


def _take_in(db: Connection, path: Path) -> None:
    wishes = ReadingWishes(local_only=False)
    source = sources.begin(db, "document", path.name, path.name, wishes)
    sources.fill(db, source.id, sources.Reading(cut(path.read_text(), paged=False)))


@pytest.fixture(scope="module")
def library(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Database]:
    database = Database(tmp_path_factory.mktemp("library") / "zehn.db")
    database.open()
    for path in sorted(TEXTS.glob("*.*")):
        if path.suffix != ".json":
            database.run_now(partial(_take_in, path=path))
    yield database
    database.close()


MODEL = Model("fake", "large", "Large", context=100_000, max_output=4000)


def passages(library: Database, question: str) -> list[str]:
    return [found.text for found in library.run_now(lambda db: pick(db, question, MODEL)).passages]


def test_questions_find_the_right_passage(library: Database) -> None:
    first, among = [], []
    for question, words in ASKED:
        texts = passages(library, question)
        places = [place for place, text in enumerate(texts) if words.lower() in text.lower()]
        first += [question] * (places[:1] == [0])
        among += [question] * (bool(places) and places[0] < 5)
    missed = [question for question, _ in ASKED if question not in among]
    assert len(among) >= len(ASKED) - 1, missed
    assert len(first) >= len(ASKED) - 3


def test_each_of_two_questions_in_a_message_finds_its_passage(library: Database) -> None:
    right = 0
    for (question, words), (other, others) in zip(ASKED, [*ASKED[7:], *ASKED[:7]], strict=True):
        texts = passages(library, f"{question} {other}")
        right += sum(any(wanted.lower() in text.lower() for text in texts) for wanted in (words, others))
    assert right >= 41, f"{right} of {2 * len(ASKED)}"


def test_other_questions_find_no_passage(library: Database) -> None:
    assert sum(bool(passages(library, question)) for question in SAMPLE["unrelated"]) <= 2
