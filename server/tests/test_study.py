"""What is learned from sources: suggestions with proof, the user's decisions, and contradictions."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any

import httpx
import pytest

from argus.errors import ErrorCode, ProviderError
from argus.knowledge import service, study
from argus.knowledge.compare import other_amount
from argus.knowledge.passages import sentences as sentences_in
from argus.knowledge.study import Page, Sentence, _Learned, _Picked, check
from argus.providers.base import Model, Request
from argus.schemas import Origin

from .support import MODEL, FakeProvider, texts
from .test_conversations import finished, send
from .test_library import add, read, settled

type Api = httpx.AsyncClient

WATER = """# Suv

Suv dengiz sathida 100 gradusda qaynaydi. Bosim pasaysa, qaynash harorati ham pasayadi.

# Muz

Muz 0 gradusda eriydi. Eriyotgan muzning harorati oʻzgarmaydi.
"""


def outline(subject: str = "Fizika", *topics: str) -> dict[str, Any]:
    return {"subject": subject, "topics": list(topics or ("Suvning xossalari",))}


def lesson(quote: str, text: str = "", **more: Any) -> dict[str, Any]:
    """A statement that rests on the sentence in which these words stand."""
    return {"quote": quote, "text": text, "kind": "fact", "topic": 1, "new_topic": None, **more}


def lessons(*found: dict[str, Any]) -> Callable[[Request], dict[str, Any]]:
    """Answers like a model that looked up the numbers of the sentences."""

    def answer(request: Request) -> dict[str, Any]:
        listed = re.findall(r"^\[(\d+)\] (.*)$", request.messages[-1].text, re.M)
        notes = []
        for one in found:
            one = dict(one)
            quote = one.pop("quote")
            numbers = [int(number) for number, sentence in listed if quote in sentence] or [999]
            notes.append({"sentences": numbers[:1], **one})
        return {"notes": notes}

    return answer


BOILING = lesson("Suv dengiz sathida 100 gradusda qaynaydi", "Dengiz sathida suv 100 gradusda qaynaydi.")
MELTING = lesson("Muz 0 gradusda eriydi", "Muz 0 gradusda eriydi.", new_topic="Muz", topic=None)


async def learn(api: Api, source_id: str, **more: Any) -> dict[str, Any]:
    body = {"model": None, "language": "uz", "all": False, **more}
    reply = await api.post(f"/api/sources/{source_id}/study", json=body)
    assert reply.status_code == 200, reply.text
    return await settled(api, source_id)


async def notes(api: Api, **which: str) -> list[dict[str, Any]]:
    return list((await api.get("/api/notes", params=which)).json())


async def learned(api: Api) -> dict[str, Any]:
    return dict((await api.get("/api/learned")).json())


# Checking what a model wrote


def page(text: str, number: int = 7, *, origin: Origin = "text", path: str | None = None) -> Page:
    return Page(number, text, None, path, origin)


def checked(portion: list[Page], *found: tuple[list[int], str | None]) -> list[tuple[int, str, str]]:
    """What is kept of statements that rest on these sentences: the passage, its words, and the statement."""
    sentences = [Sentence(one, *place) for one in portion for place in sentences_in(one.text, code=one.code)]
    said = [
        _Learned(sentences=numbers, text=text, kind="fact") if text else _Picked(sentences=numbers, kind="fact")
        for numbers, text in found
    ]
    return [(one.passage_id, one.quote, one.text) for one in check(said, sentences, ["Mavzu"])]


def test_formulas_that_differ_in_a_sign() -> None:
    formulas = page("(a + b)² = a² + 2ab + b²\n\n(a − b)² = a² − 2ab + b²")
    plus, minus = "Yigʻindi kvadrati: (a + b)²", "Ayirma kvadrati: (a − b)²"
    assert [text for *_, text in checked([formulas], ([1], plus), ([2], minus), ([1], plus))] == [plus, minus]


@pytest.mark.parametrize(
    ("a", "b"),
    [
        (
            "Harorat 35 darajadan oshsa, fotosintez sekinlashadi.",
            "Harorat 50 darajadan oshsagina fotosintez sekinlashadi.",
        ),
        ("Dengiz sathida suv 100 °C da qaynaydi.", "Suv dengiz sathida 90 °C da qaynaydi."),
        ("Вода кипит при 100 градусах.", "Вода кипит при 90 градусах."),
        ("The library opens for 8 hours a day.", "The library opens for 10 hours a day."),
        ("Kasallanganlar ulushi 2,5 %.", "Kasallanganlar ulushi 25,5 %."),
    ],
)
def test_the_same_with_another_amount(a: str, b: str) -> None:
    assert other_amount(a, b)
    assert other_amount(b, a)
    assert not other_amount(a, a)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        # Something else is measured, or under other conditions.
        ("Suv 100 gradusda qaynaydi.", "Spirt 78 gradusda qaynaydi."),
        ("Dengiz sathida suv 100 °C da qaynaydi.", "Togʻda, 3000 metr balandlikda suv 90 °C da qaynaydi."),
        ("Aholi 2020-yilda 34 million edi.", "Aholi 2025-yilda 38 million edi."),
        # The number is a name, not an amount.
        ("1-dars 45 daqiqa davom etadi.", "2-dars 45 daqiqa davom etadi."),
        ("HTTP 404 sahifa topilmaganini bildiradi.", "HTTP 410 sahifa topilmaganini bildiradi."),
        ("Festival 2019-yilda Samarqandda boʻldi.", "Festival 2021-yilda Samarqandda boʻldi."),
        ("Aholi 4 500 000 kishi.", "Aholi 4.500.000 kishi."),
    ],
)
def test_other_numbers_do_not_contradict(a: str, b: str) -> None:
    assert not other_amount(a, b)


def test_sentences_have_numbers() -> None:
    text = (
        "# Sarlavha\n\nBu A. Navoiy asari. U 1441-yilda tugʻilgan!\nQator oʻrtasida\nboʻlingan gap. (Shu.) Tamom\n\n"
        "- bir narsa\n- ikki narsa,\n  davomi bilan\n\n```\nx = 1\ny = 2\n```\nт. е. это так. Дальше: 3,5 В. Да?"
    )
    assert [text[start:end] for start, end in sentences_in(text)] == [
        "Bu A. Navoiy asari.",
        "U 1441-yilda tugʻilgan!",
        "Qator oʻrtasida\nboʻlingan gap.",
        "(Shu.)",
        "Tamom",
        "- bir narsa",
        "- ikki narsa,\n  davomi bilan",
        "x = 1",
        "y = 2",
        "т. е. это так.",
        "Дальше: 3,5 В. Да?",
    ]
    assert len(sentences_in("def f():\n    # Bir. Ikki. Uch.\n\n    return 1\n", code=True)) == 3

    # A title without any mark is not a part of the sentence below it. Lines that only fit a page belong together.
    typed = (
        "Fotosintez nima\nFotosintez yashil barglarda boradigan jarayon.\nSuv 100 °C da qaynaydi\nMuz 0 °C da eriydi"
    )
    assert [typed[start:end] for start, end in sentences_in(typed)] == typed.split("\n")
    printed = (
        "Bu kitob mashhur olim Muhammad ibn Muso al-\n"
        "Xorazmiy haqida. Uning asarlari butun Sharqda va\n"
        "Yevropada oʻqilgan."
    )
    assert [printed[start:end] for start, end in sentences_in(printed)] == [
        "Bu kitob mashhur olim Muhammad ibn Muso al-\nXorazmiy haqida.",
        "Uning asarlari butun Sharqda va\nYevropada oʻqilgan.",
    ]
    # Speech can come without a single full stop.
    long = "bir ikki uch toʻrt " * 100
    parts = [long[start:end] for start, end in sentences_in(long)]
    assert len(parts) > 3 and max(map(len, parts)) <= 500 and " ".join(parts) == long.strip()


def test_the_words_come_from_the_source() -> None:
    first = page("Suv 100 gradusda\nqaynaydi. Muz 0 gradusda eriydi. Bugʻ koʻrinmaydi. Tuman koʻrinadi.", 7)
    second = page("Temir 1538 gradusda eriydi.", 8)
    portion = [first, second]
    assert checked(portion, ([1], "Suv 100 gradusda qaynaydi.")) == [
        (7, "Suv 100 gradusda qaynaydi.", "Suv 100 gradusda qaynaydi.")
    ]
    # From the first to the last. One that was left out in between belongs to it, another passage does not.
    [(_, quote, _)] = checked(portion, ([3, 1, 5], "Suv va bugʻ"))
    assert quote == "Suv 100 gradusda qaynaydi. Muz 0 gradusda eriydi. Bugʻ koʻrinmaydi."
    # A sentence that does not exist, a number that the source does not name, and the same twice
    assert checked(portion, ([9], "Suv 100 gradusda qaynaydi."), ([], "Suv 100 gradusda qaynaydi.")) == []
    assert checked(portion, ([1], "Suv 212 gradusda qaynaydi.")) == []
    assert len(checked(portion, ([5], "Temir 1538 gradusda eriydi."), ([5], "Temir 1538 gradusda  eriydi"))) == 1
    # Without words of its own the statement is what the source says.
    assert checked([page("- **Suv** 100 gradusda qaynaydi")], ([1], None)) == [
        (7, "- **Suv** 100 gradusda qaynaydi", "Suv 100 gradusda qaynaydi")
    ]
    # Very few letters could stand anywhere.
    [(_, quote, _)] = checked([page("Kuchlanish formulasi quyidagicha:\n\nU = I · R")], ([2], "Om qonuni: U = I · R"))
    assert quote == "Kuchlanish formulasi quyidagicha: U = I · R"


def test_code_is_quoted_line_by_line() -> None:
    code = page("def f(x):\n    y = x * 2\n    return y\n", path="a.py")
    [(_, quote, _)] = checked([code], ([1, 2, 3], "f ikki barobar qaytaradi"))
    assert quote == "def f(x):\n    y = x * 2\n    return y"


def test_numbers_can_be_written_in_several_ways() -> None:
    there = page("Ijara haqi 4 500 000 soʻm, garov 1.2 mln, muddat 2027-yil 31-avgustgacha.")
    for text in ("Ijara haqi 4500000 soʻm.", "Ijara haqi 4.500.000 soʻm.", "2027-yilda tugaydi.", "Garov 1,2 mln."):
        assert checked([there], ([1], text)), text
    assert not checked([there], ([1], "Ijara haqi 5400000 soʻm."))
    # In speech numbers are words.
    said = page("toʻrt yarim million soʻm toʻlanadi", origin="heard")
    assert checked([said], ([1], "Toʻlov 4 500 000 soʻm."))


# Studying


async def test_a_source_is_studied(api: Api, provider: FakeProvider) -> None:
    source = await add(api, "suv.md", WATER)
    provider.json["_Outline"] = [outline()]
    provider.json["_Lessons"] = [lessons(BOILING, MELTING, lesson("Suv 5 gradusda qaynaydi", "Notoʻgʻri."))]
    after = await learn(api, source["id"])
    assert (after["study"]["error"], after["study"]["model"]) == (None, "fake/small")
    assert after["notes"] == {"draft": 2, "approved": 0, "paused": 0, "outdated": 0}
    assert after["studied"] == after["passages"] == 1
    [subject] = (await learned(api))["subjects"]
    assert (subject["name"], [topic["name"] for topic in subject["topics"]]) == (
        "Fizika",
        ["Suvning xossalari", "Muz"],
    )
    assert after["subject_id"] == subject["id"]
    [boiling, melting] = await notes(api)
    assert (boiling["text"], boiling["status"], boiling["heading"]) == (BOILING["text"], "draft", "Suv")
    assert boiling["quote"] == "Suv dengiz sathida 100 gradusda qaynaydi." and melting["kind"] == "fact"
    # The model was asked in the wanted language, and only got the source as material.
    [asked] = provider.asked("_Lessons")
    assert "Uzbek" in asked.messages[0].text and "100 gradusda" not in asked.messages[0].text
    # Nothing is studied twice.
    provider.requests.clear()
    await learn(api, source["id"])
    assert provider.requests == []
    [entry] = [e for e in (await api.get("/api/journal")).json()["entries"] if e["action"] == "notes_suggested"]
    assert (entry["actor"], entry["subject"]) == ("zehn", "suv.md")


async def test_studying_can_follow_right_after_reading(api: Api, provider: FakeProvider) -> None:
    provider.json["_Outline"], provider.json["_Lessons"] = [outline()], [lessons(BOILING)]
    source = await add(api, "suv.md", WATER, study=True, language="ru")
    source = await settled(api, source["id"])
    assert source["notes"]["draft"] == 1
    assert "Russian" in provider.asked("_Lessons")[0].messages[0].text


async def test_only_what_the_user_approves_counts_as_known(api: Api, provider: FakeProvider) -> None:
    source = await add(api, "suv.md", WATER)
    provider.json["_Outline"], provider.json["_Lessons"] = [outline()], [lessons(BOILING, MELTING)]
    await learn(api, source["id"])
    [boiling, melting] = await notes(api)
    question = "Dengiz sathida suv necha gradusda qaynaydi?"
    begun = await finished(api, await send(api, question))
    assert begun["messages"][1]["recalled"]["notes"] == []

    assert (await api.post("/api/notes/approve", json={"ids": [boiling["id"], melting["id"]]})).json() == 2
    changed = await api.patch(f"/api/notes/{boiling['id']}", json={"text": "Dengiz sathida suv 100 °C da qaynaydi."})
    assert (changed.json()["edited"], changed.json()["status"]) == (True, "approved")
    begun = await finished(api, await send(api, question))
    recalled = begun["messages"][1]["recalled"]
    # The passage and what was learned from it are one source with one number.
    assert [item["number"] for item in recalled["passages"]] == [item["number"] for item in recalled["notes"]] == [1]
    asked = texts(provider.asked()[-1].messages)[-1][1]
    assert "approved by the user: Dengiz sathida suv 100 °C da qaynaydi." in asked

    assert (await api.post("/api/notes/delete", json={"ids": [boiling["id"]]})).json() == 1
    # Its topic is gone with it, because nothing is left in it.
    assert [topic["name"] for topic in (await learned(api))["subjects"][0]["topics"]] == ["Muz"]
    assert [note["id"] for note in await notes(api, source_id=source["id"])] == [melting["id"]]
    await api.delete(f"/api/sources/{source['id']}")
    assert await learned(api) == {"subjects": [], "conflicts": [], "uncompared": 0}


async def test_a_draft_only_shows_the_way_to_the_source(api: Api, provider: FakeProvider) -> None:
    source = await add(api, "water.md", "# Boiling\n\nAt sea level water boils at 100 degrees.")
    question = "Dengiz sathida suv necha gradusda qaynaydi?"
    begun = await finished(api, await send(api, question))
    assert begun["messages"][1]["recalled"] is None  # Another language, not one common word
    provider.json["_Outline"] = [outline()]
    provider.json["_Lessons"] = [lessons(lesson("water boils", "Dengiz sathida suv 100 gradusda qaynaydi."))]
    await learn(api, source["id"])
    begun = await finished(api, await send(api, question))
    recalled = begun["messages"][1]["recalled"]
    assert [item["source"] for item in recalled["passages"]] == ["water.md"] and recalled["notes"] == []
    asked = texts(provider.asked()[-1].messages)[-1][1]
    assert "At sea level water boils" in asked and "gradusda qaynaydi." not in asked


async def test_topics_can_be_put_in_order(api: Api, provider: FakeProvider) -> None:
    source = await add(api, "suv.md", WATER)
    provider.json["_Outline"], provider.json["_Lessons"] = [outline()], [lessons(BOILING, MELTING)]
    await learn(api, source["id"])
    [subject] = (await learned(api))["subjects"]
    water, ice = subject["topics"]
    await api.patch(f"/api/subjects/{subject['id']}", json={"name": "Tabiat"})
    await api.patch(f"/api/topics/{water['id']}", json={"name": "Suv"})
    now = (await api.patch(f"/api/topics/{ice['id']}", json={"into": water["id"]})).json()["subjects"][0]
    assert (now["name"], [(topic["name"], topic["notes"]["draft"]) for topic in now["topics"]]) == (
        "Tabiat",
        [("Suv", 2)],
    )
    # An empty topic that the user made stays.
    await api.post("/api/topics", json={"subject_id": subject["id"], "name": "Bugʻ"})
    again = await api.post("/api/topics", json={"subject_id": subject["id"], "name": "бўғ".replace("ў", "у")})
    assert [topic["name"] for topic in again.json()["subjects"][0]["topics"]] == ["Suv", "Bugʻ"]
    left = (await api.delete(f"/api/topics/{water['id']}")).json()
    assert [topic["name"] for topic in left["subjects"][0]["topics"]] == ["Bugʻ"]
    assert await notes(api) == []
    assert (await read(api, source["id"]))["source"]["passages"] == 1


async def test_known_subjects_and_topics_are_offered(api: Api, provider: FakeProvider) -> None:
    provider.json["_Outline"] = [outline(), outline("Fizika", "Muz")]
    provider.json["_Lessons"] = [lessons(BOILING), lessons()]
    await learn(api, (await add(api, "suv.md", WATER))["id"])
    await learn(api, (await add(api, "muz.md", WATER.replace("Suv", "Muz")))["id"])
    assert '- "Fizika": Suvning xossalari' in provider.asked("_Outline")[1].messages[0].text


async def test_a_private_source_is_only_studied_on_this_computer(api: Api, provider: FakeProvider) -> None:
    source = await add(api, "suv.md", WATER, local_only=True)
    after = await learn(api, source["id"])
    assert (after["study"]["state"], after["study"]["error"]) == ("failed", "no_models")
    assert provider.requests == []
    provider.known = [MODEL, Model("fake", "own", "Own", context=8000, max_output=4000, local=True)]
    await api.get("/api/models", params={"refresh": True})
    picked = {"notes": [{"sentences": [3], "kind": "fact", "topic": None, "new_topic": "Muz haqida"}]}
    provider.json["_Outline"], provider.json["_Picks"] = [outline("Uy", "Sirli narsa")], [picked]
    after = await learn(api, source["id"], model="fake/small")
    assert after["notes"]["draft"] == 1 and after["study"]["model"] == "fake/own"
    assert {request.model.name for request in provider.requests} == {"own"}
    [note] = await notes(api)
    assert note["local_only"]
    # A small model is not asked to write by itself.
    assert note["text"] == note["quote"] == "Muz 0 gradusda eriydi."
    assert provider.asked("_Lessons") == []

    # Even the names of its topics stay here.
    provider.json["_Outline"], provider.json["_Lessons"] = [outline("Kimyo", "Eritmalar")], [lessons()]
    await learn(api, (await add(api, "eritma.md", "# Eritma\n\nTuz suvda eriydi."))["id"], model="fake/small")
    [*_, asked] = provider.asked("_Outline")
    assert (
        asked.model.name == "small"
        and "Muz haqida" not in asked.messages[0].text
        and "Uy" not in asked.messages[0].text
    )


async def test_a_small_model_that_picks_a_sentence_twice(api: Api, provider: FakeProvider) -> None:
    provider.known = [replace(MODEL, local=True)]
    provider.json["_Outline"] = [outline("Fizika", "Suv")]
    fact = {"kind": "fact", "topic": 1, "new_topic": None}
    provider.json["_Picks"] = [{"notes": [{"sentences": numbers, **fact} for numbers in ([1], [1, 2], [2, 1], [3])]}]
    await learn(api, (await add(api, "suv.md", WATER))["id"])
    assert len({note["text"] for note in await notes(api)}) == len(await notes(api)) == 2


async def test_what_was_learned_before_a_failure_is_kept(
    api: Api, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(study, "_PORTION", 300)
    monkeypatch.setattr(study, "_AT_ONCE", 1)
    parts = [f"# {n}-qism\n\n{n}-qismda {n * 111} ta misol bor. " + "Yana gap. " * 30 for n in range(1, 4)]
    source = await add(api, "kitob.md", "\n\n".join(parts))
    assert source["passages"] == 3
    provider.json["_Outline"] = [outline("Matematika", "Misollar")]
    provider.json["_Lessons"] = [
        lessons(lesson("1-qismda 111 ta misol bor", "1-qismda 111 ta misol bor.")),
        ProviderError(ErrorCode.NO_BALANCE),
    ]
    after = await learn(api, source["id"])
    assert (after["study"]["error"], after["studied"], after["notes"]["draft"]) == ("no_balance", 1, 1)
    provider.json["_Outline"] = [outline("Matematika", "Misollar")]
    provider.json["_Lessons"] = [
        lessons(lesson("2-qismda 222 ta misol bor", "2-qismda 222 ta misol bor.")),
        lessons(lesson("3-qismda 333 ta misol bor", "3-qismda 333 ta misol bor.")),
    ]
    after = await learn(api, source["id"])
    assert (after["study"]["error"], after["studied"], after["notes"]["draft"]) == (None, 3, 3)


async def test_a_part_that_no_model_can_deal_with_does_not_stop_the_rest(
    api: Api, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(study, "_PORTION", 300)
    monkeypatch.setattr(study, "_AT_ONCE", 1)
    parts = [f"# {n}-qism\n\n{n}-qismda {n * 111} ta misol bor. " + "Yana gap. " * 30 for n in range(1, 3)]
    source = await add(api, "kitob.md", "\n\n".join(parts))
    provider.json["_Outline"] = [outline("Matematika", "Misollar")]
    provider.json["_Lessons"] = [
        ProviderError(ErrorCode.FILTERED),
        lessons(lesson("2-qismda 222 ta misol bor", "2-qismda 222 ta misol bor.")),
    ]
    after = await learn(api, source["id"])
    assert (after["study"]["state"], after["study"]["error"], after["studied"]) == ("done", "filtered", 1)


async def test_a_statement_that_the_source_no_longer_makes_is_outdated(api: Api, provider: FakeProvider) -> None:
    source = await add(api, "suv.md", WATER)
    provider.json["_Outline"], provider.json["_Lessons"] = [outline()], [lessons(BOILING, MELTING)]
    await learn(api, source["id"])
    await api.post("/api/notes/approve", json={"ids": [note["id"] for note in await notes(api)]})
    new = WATER.replace("100 gradusda qaynaydi", "99,97 gradusda qaynaydi")
    await api.put(f"/api/sources/{source['id']}/file", content=new.encode(), headers={"x-file-name": "suv.md"})
    after = await settled(api, source["id"])
    assert after["notes"]["outdated"] == 1 and after["studied"] == 0
    by_text = {note["text"]: note for note in await notes(api)}
    assert by_text[BOILING["text"]]["outdated"] and not by_text[MELTING["text"]]["outdated"]
    # It was found again, in the new passage.
    assert by_text[MELTING["text"]]["passage_id"] is not None and by_text[BOILING["text"]]["passage_id"] is None
    begun = await finished(api, await send(api, "Dengiz sathida suv necha gradusda qaynaydi?"))
    assert begun["messages"][1]["recalled"]["notes"] == []


async def test_a_corrected_sign_makes_a_statement_outdated(api: Api, provider: FakeProvider) -> None:
    law = "# Om qonuni\n\nTok kuchi kuchlanish va qarshilikka bogʻliq: I = U · R.\n"
    source = await add(api, "om.md", law)
    said = lesson("Tok kuchi kuchlanish", "Om qonuni: I = U · R.")
    provider.json["_Outline"], provider.json["_Lessons"] = [outline()], [lessons(said)]
    await learn(api, source["id"])
    await api.post("/api/notes/approve", json={"ids": [note["id"] for note in await notes(api)]})
    new = law.replace("U · R", "U / R")
    await api.put(f"/api/sources/{source['id']}/file", content=new.encode(), headers={"x-file-name": "om.md"})
    after = await settled(api, source["id"])
    assert after["notes"] == {"draft": 0, "approved": 0, "paused": 0, "outdated": 1}
    # The user has to look at it again.
    assert len((await api.get("/api/notes", params={"waiting": True})).json()) == 1


async def test_a_proposal_goes_with_its_words(api: Api, provider: FakeProvider) -> None:
    source = await add(api, "suv.md", WATER)
    provider.json["_Outline"], provider.json["_Lessons"] = [outline()], [lessons(BOILING, MELTING)]
    await learn(api, source["id"])
    [boiling] = [note for note in await notes(api) if note["text"] == BOILING["text"]]
    new = WATER.replace("100 gradusda qaynaydi", "99,97 gradusda qaynaydi")

    async def replace_with(text: str) -> None:
        await api.put(f"/api/sources/{source['id']}/file", content=text.encode(), headers={"x-file-name": "suv.md"})
        await settled(api, source["id"])

    await replace_with(new)
    assert [note["text"] for note in await notes(api)] == [MELTING["text"]]
    assert boiling["topic_id"] not in [
        topic["id"] for one in (await learned(api))["subjects"] for topic in one["topics"]
    ]
    # What the user put into words is not thrown away.
    [melting] = await notes(api)
    await api.patch(f"/api/notes/{melting['id']}", json={"text": "Muz nol gradusda eriydi."})
    await replace_with("# Suv\n\nBoshqa matn.")
    [kept] = await notes(api)
    assert (kept["text"], kept["outdated"]) == ("Muz nol gradusda eriydi.", True)


# Contradictions

OTHER = "# Qaynash\n\nSuv dengiz sathida 90 gradusda qaynaydi, deb yozilgan bu daftarda."
WRONG = lesson("Suv dengiz sathida 90 gradusda qaynaydi", "Dengiz sathida suv 90 gradusda qaynaydi.")


def verdict(relation: str, reason: str = "") -> Callable[[Request], dict[str, Any]]:
    def answer(request: Request) -> dict[str, Any]:
        count = request.messages[-1].text.count("\nA: ")
        return {"pairs": [{"number": n, "relation": relation, "reason": reason} for n in range(1, count + 1)]}

    return answer


async def disagreeing(api: Api, provider: FakeProvider) -> tuple[dict[str, Any], dict[str, Any]]:
    """Two sources that contradict each other."""
    provider.json["_Outline"] = [outline(), outline()]
    provider.json["_Lessons"] = [lessons(BOILING), lessons(WRONG)]
    provider.json["_Relations"] = [verdict("conflict", "Biri 100, boshqasi 90 deydi.")]
    first = await add(api, "suv.md", WATER)
    await learn(api, first["id"])
    second = await add(api, "daftar.md", OTHER)
    await learn(api, second["id"])
    return first, second


async def test_contradictions_are_reported(api: Api, provider: FakeProvider) -> None:
    first, second = await disagreeing(api, provider)
    [conflict] = (await learned(api))["conflicts"]
    assert conflict["reason"] == "Biri 100, boshqasi 90 deydi."
    assert {conflict["a"]["source_id"], conflict["b"]["source_id"]} == {first["id"], second["id"]}
    # An answer gets both, and is told that they do not fit together.
    begun = await finished(api, await send(api, "Dengiz sathida suv necha gradusda qaynaydi?"))
    recalled = begun["messages"][1]["recalled"]
    assert {item["source"] for item in recalled["passages"]} == {"suv.md", "daftar.md"}
    assert recalled["contradictions"] == [[1, 2]]
    assert "[1] and [2] contradict each other" in texts(provider.asked()[-1].messages)[-1][1]

    # The user decides. What was wrong is no longer used.
    right = "a" if conflict["a"]["source_id"] == first["id"] else "b"
    decision = {"a": conflict["a"]["id"], "b": conflict["b"]["id"], "keep": right}
    assert (await api.post("/api/notes/settle", json=decision)).json()["conflicts"] == []
    assert {note["text"]: note["status"] for note in await notes(api)} == {
        BOILING["text"]: "draft",
        WRONG["text"]: "paused",
    }


async def test_a_small_model_does_not_hide_another_amount(api: Api, provider: FakeProvider) -> None:
    """The model sees no contradiction between 100 and 90 degrees."""
    provider.known = [replace(MODEL, local=True)]
    provider.json["_Outline"] = [outline(), outline()]
    provider.json["_Picks"] = [
        {"notes": [{"sentences": [1], "kind": "fact"}]},
        {"notes": [{"sentences": [1], "kind": "fact"}]},
    ]
    provider.json["_Relations"] = [verdict("different")]
    for name, degrees in (("suv.md", 100), ("daftar.md", 90)):
        source = await add(api, name, f"Suv dengiz sathida {degrees} gradusda qaynaydi.", local_only=True)
        await learn(api, source["id"])
    [conflict] = (await learned(api))["conflicts"]
    assert {conflict[side]["text"] for side in "ab"} == {
        "Suv dengiz sathida 100 gradusda qaynaydi.",
        "Suv dengiz sathida 90 gradusda qaynaydi.",
    }
    assert provider.asked("_Relations") == []


async def test_sources_that_agree(api: Api, provider: FakeProvider) -> None:
    provider.json["_Outline"] = [outline(), outline()]
    provider.json["_Lessons"] = [lessons(BOILING), lessons(BOILING)]
    provider.json["_Relations"] = [verdict("agree")]
    for name, text in (("a.md", WATER), ("b.md", WATER + "\nYana bir gap.")):
        await learn(api, (await add(api, name, text))["id"])
    assert [note["agree"] for note in await notes(api)] == [1, 1]
    assert (await learned(api))["conflicts"] == []


async def test_the_users_correction_counts_more_than_a_source(
    api: Api, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "_PAUSE", 0.0)
    source = await add(api, "daftar.md", OTHER)
    provider.json["_Outline"], provider.json["_Lessons"] = [outline()], [lessons(WRONG)]
    await learn(api, source["id"])
    [wrong] = await notes(api)
    await api.post("/api/notes/approve", json={"ids": [wrong["id"]]})
    assert (await api.get("/api/notes", params={"waiting": True})).json() == []
    body = {
        "text": "Dengiz sathida suv 100 gradusda qaynaydi.",
        "kind": "correction",
        "quote": None,
        "topic_id": None,
        "topic": None,
        "corrects": wrong["id"],
        "local_only": False,
    }
    made = (await api.post("/api/notes", json=body)).json()
    assert (made["status"], made["quote"], made["source_id"]) == ("approved", wrong["text"], None)
    assert (await api.get(f"/api/notes/{made['id']}")).json() == made
    begun = await finished(api, await send(api, "Dengiz sathida suv necha gradusda qaynaydi?"))
    recalled = begun["messages"][1]["recalled"]
    assert [item["text"] for item in recalled["notes"]] == ["Dengiz sathida suv 100 gradusda qaynaydi."]
    asked = texts(provider.asked()[-1].messages)[-1][1]
    assert "The user's own words: Dengiz sathida suv 100 gradusda qaynaydi." in asked
    # Something that looks like a password is not kept.
    secret = await api.post(
        "/api/notes", json={**body, "corrects": None, "topic": "x", "text": "parolim: qwerty123!"}
    )
    assert secret.json()["error"]["code"] == "secret"


async def test_own_words_are_compared_with_the_sources(
    api: Api, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "_PAUSE", 0.0)
    source = await add(api, "daftar.md", OTHER)
    provider.json["_Outline"], provider.json["_Lessons"] = [outline()], [lessons(WRONG)]
    await learn(api, source["id"])
    provider.json["_Relations"] = [verdict("conflict", "Daraja boshqa.")]
    body = {
        "text": "Dengiz sathida suv 100 gradusda qaynaydi.",
        "kind": "fact",
        "quote": None,
        "topic_id": None,
        "topic": "Suv",
        "corrects": None,
        "local_only": False,
    }
    await api.post("/api/notes", json=body)
    for _ in range(200):
        if found := (await learned(api))["conflicts"]:
            break
        await asyncio.sleep(0.02)
    assert found[0]["reason"] == "Daraja boshqa."


async def test_private_statements_are_compared_on_this_computer(api: Api, provider: FakeProvider) -> None:
    provider.known = [MODEL, Model("fake", "own", "Own", context=8000, max_output=4000, local=True)]
    await api.get("/api/models", params={"refresh": True})
    provider.json["_Outline"] = [outline(), outline()]
    provider.json["_Picks"] = [{"notes": [{"sentences": [1], "kind": "fact"}]}]
    await learn(api, (await add(api, "daftar.md", OTHER, local_only=True))["id"])
    # The model in the cloud neither sees the private statement, nor is anything lost by that.
    provider.json["_Lessons"] = [lessons(BOILING)]
    public = await add(api, "suv.md", WATER)
    await learn(api, public["id"], model="fake/small")
    assert provider.asked("_Relations") == []
    provider.json["_Relations"] = [verdict("conflict", "Daraja boshqa.")]
    assert len((await api.post("/api/notes/compare")).json()["conflicts"]) == 1
    [asked] = provider.asked("_Relations")
    assert asked.model.name == "own"
    # Once is enough.
    await api.post("/api/notes/compare")
    assert len(provider.asked("_Relations")) == 1
    # Neither does the model in the cloud hear of it in an answer.
    await finished(api, await send(api, "Dengiz sathida suv necha gradusda qaynaydi?", model="fake/small"))
    told = "".join(text for _, text in texts(provider.asked()[-1].messages))
    assert "90" not in re.sub(r'id="\w+"', "", told)


async def test_studying_goes_on_after_a_restart(
    api: Api, provider: FakeProvider, start: Callable[[], Awaitable[Api]], monkeypatch: pytest.MonkeyPatch
) -> None:
    waiting = asyncio.Event()

    async def never(*_: Any, **__: Any) -> Any:
        waiting.set()
        await asyncio.Event().wait()

    source = await add(api, "suv.md", WATER)
    provider.json["_Outline"] = [outline("Fizika", "Suv haqida")]
    with monkeypatch.context() as patch:
        patch.setattr(study, "learn", never)
        body = {"model": None, "language": "uz", "all": False}
        await api.post(f"/api/sources/{source['id']}/study", json=body)
        await waiting.wait()
        provider.json["_Lessons"] = [lessons(BOILING)]
    api = await start()
    after = await settled(api, source["id"])
    assert after["notes"]["draft"] == 1
    # What it is about was not asked a second time.
    assert len(provider.asked("_Outline")) == 1
    assert [topic["name"] for topic in (await learned(api))["subjects"][0]["topics"]] == ["Suv haqida"]
