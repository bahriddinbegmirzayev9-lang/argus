"""The library: reading sources in the background, keeping them, and searching them."""

import asyncio
import io
import zipfile
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote

import httpx
import pytest
from PIL import Image, ImageDraw

from argus.config import Settings
from argus.errors import ErrorCode, ProviderError
from argus.knowledge import looking, reading
from argus.knowledge.order import own_language, ranges
from argus.knowledge.passages import LEAST, MOST, cut, cut_code
from argus.knowledge.sight import judge
from argus.providers.base import Model

from .support import MODEL, SEEING, FakeProvider, answer, texts
from .test_conversations import finished, send
from .test_files import docx, pdf, picture

type Api = httpx.AsyncClient

RENT = """IJARA SHARTNOMASI

1-modda. Toʻlov
Oylik ijara haqi 4 500 000 soʻm. Toʻlov har oyning 5-sanasigacha qilinadi.

2-modda. Muddat
Shartnoma 2027-yil 31-avgustda tugaydi.
"""


async def settled(api: Api, source_id: str, *tasks: str) -> dict[str, Any]:
    """The source, once nothing is being done with it any more."""
    for _ in range(1500):
        source: dict[str, Any] = (await api.get(f"/api/sources/{source_id}")).json()["source"]
        work = [source["reading"], source["study"] or {"state": "done"}]
        if all(one["state"] not in ("waiting", "running") for one in work):
            return source
        await asyncio.sleep(0.02)
    raise AssertionError(f"still busy: {source}")


async def add(api: Api, name: str = "ijara.txt", content: str | bytes = RENT, **wishes: Any) -> dict[str, Any]:
    """Adds a file, and waits until it has been read."""
    reply = await api.post(
        "/api/sources/file",
        params={"local_only": False, **wishes},
        content=content.encode() if isinstance(content, str) else content,
        headers={"x-file-name": quote(name)},
    )
    assert reply.status_code == 201, reply.text
    return await settled(api, reply.json()["id"])


async def read(api: Api, source_id: str) -> dict[str, Any]:
    return dict((await api.get(f"/api/sources/{source_id}")).json())


def drawing(*lines: str, size: tuple[int, int] = (400, 300), colour: str = "white") -> bytes:
    """A picture that is not blank, and different for different words."""
    image = Image.new("RGB", size, colour)
    draw = ImageDraw.Draw(image)
    for number, line in enumerate(lines):
        draw.text((20, 20 + number * 30), line, fill="black", font_size=24)
    draw.rectangle((10, 150, 200, 250), outline="black", width=4)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


# Cutting


def test_passages_are_the_whole_text() -> None:
    text = "Kirish\n\n" + "\n\n".join(f"## {n}\n{'Bir gap. ' * (n * 17 % 90)}" for n in range(1, 40)) + "\n\n\n"
    pieces = cut(text, paged=False)
    assert "".join(piece.text for piece in pieces) == text
    assert max(len(piece.text) for piece in pieces) <= MOST
    assert all(len(piece.text) >= LEAST for piece in pieces[1:-1])


def test_passages_know_their_page_and_heading() -> None:
    text = "[Page 1]\nIJARA SHARTNOMASI\n1-modda. Tomonlar\nA va B.\n[Page 2]\n2-modda. Toʻlov\nOyiga 3 mln soʻm."
    assert [(piece.page, piece.heading) for piece in cut(text, paged=True)] == [
        (1, "1-modda. Tomonlar"),
        (2, "2-modda. Toʻlov"),
    ]
    # In a text file the same line is only text.
    assert cut(text, paged=False)[0].page is None


def test_chapters_of_a_file_come_before_guessed_headings() -> None:
    text = "[Page 1]\nmatn\n[Page 5]\n1-modda. Boshqa\n[Page 9]\nyana"
    chapters = [("Kirish", 1), ("Ikkinchi bob", 5)]
    assert [(piece.page, piece.heading) for piece in cut(text, paged=True, chapters=chapters)] == [
        (1, "Kirish"),
        (5, "Ikkinchi bob"),
        (9, "Ikkinchi bob"),
    ]


def test_a_comment_in_code_is_no_heading() -> None:
    text = "# Guide\n```python\n# not a heading\nprint(1)\n```\n" + "text " * 100 + "\n# Next\nmore"
    assert [piece.heading for piece in cut(text, paged=False)] == ["Guide", "Next"]


@pytest.mark.parametrize("line", ["a" * 10_000, "so‘z " * 3000, "Bir gap. " * 2000])
def test_a_very_long_line_is_cut_too(line: str) -> None:
    pieces = cut(line, paged=False)
    assert "".join(piece.text for piece in pieces) == line
    assert all(len(piece.text) <= MOST for piece in pieces)


def test_code_is_cut_between_definitions() -> None:
    body = "    total = total + 1  # a remark\n" * 18
    code = f"import os\n\n\ndef first(x):\n{body}\n\ndef second(y):\n{body}\n\nclass Third:\n{body}"
    pieces = cut_code(code, "src/a.py")
    assert "".join(piece.text for piece in pieces) == code
    assert [(piece.heading, piece.line) for piece in pieces] == [("first", 1), ("second", 25), ("Third", 46)]
    lines = code.splitlines()
    assert all(lines[(piece.line or 0) - 1] == piece.text.splitlines()[0] for piece in pieces)
    assert {piece.path for piece in pieces} == {"src/a.py"}


# Small helpers


def test_pages_are_told_as_ranges() -> None:
    assert ranges([5, 3, 4, 9, 9]) == [(3, 5), (9, 9)]
    assert ranges([]) == []


def test_the_language_of_a_text() -> None:
    assert own_language(RENT) == "uz"
    assert own_language("The tenant pays the rent on the first day of every month.") == "en"
    assert own_language("Арендатор платит за квартиру первого числа каждого месяца, и это важно.") == "ru"
    assert own_language("12 34 56", "ru") == "ru"
    assert own_language("Der Mieter zahlt die Miete.", "de") is None


def test_what_a_model_saw() -> None:
    assert judge("EMPTY.").readable and not judge("EMPTY.").text
    assert not judge("**UNREADABLE**").readable
    assert judge("```markdown\n# Bob\nmatn\n```").text == "# Bob\nmatn"
    assert not judge("[unclear] [unclear] va").readable
    seen = judge("Suv [unclear] gradusda qaynaydi va bugʻga aylanadi")
    assert seen.text and seen.unclear
    assert judge("matn", complete=False).unclear


# Keeping


async def test_sources_can_be_added_read_changed_and_deleted(api: Api, settings: Settings) -> None:
    source = await add(api)
    assert (source["name"], source["kind"], source["language"]) == ("ijara.txt", "document", "uz")
    assert (source["enabled"], source["local_only"], source["reading"]["state"]) == (True, False, "done")
    assert source["passages"] == 1 and not source["gaps"] and source["read_at"]
    assert source["kept_chars"] == source["text_chars"] == len(RENT.strip())
    whole = await read(api, source["id"])
    assert "".join(passage["text"] for passage in whole["passages"]) == RENT.strip()

    wanted = {"name": "Uy ijarasi", "local_only": True}
    changed = (await api.patch(f"/api/sources/{source['id']}", json=wanted)).json()
    assert (changed["name"], changed["local_only"], changed["enabled"]) == ("Uy ijarasi", True, True)
    assert [item["name"] for item in (await api.get("/api/sources")).json()] == ["Uy ijarasi"]

    original = await api.get(f"/api/sources/{source['id']}/original")
    assert original.text == RENT and "attachment" in original.headers["content-disposition"]
    folder = settings.library / source["id"]
    assert [path.stat().st_mode & 0o777 for path in folder.iterdir()] == [0o600]

    assert (await api.delete(f"/api/sources/{source['id']}")).status_code == 204
    assert (await api.get(f"/api/sources/{source['id']}")).status_code == 404
    assert (await api.get("/api/sources/search", params={"q": "ijara"})).json()["sources"] == []
    assert not folder.exists()


async def test_the_same_file_is_not_added_twice(api: Api, settings: Settings) -> None:
    source = await add(api)
    again = await api.post(
        "/api/sources/file", params={"local_only": True}, content=RENT.encode(), headers={"x-file-name": "other.txt"}
    )
    assert again.status_code == 409
    assert again.json()["error"] == {"code": "source_known", "detail": source["id"]}
    assert len([path for path in settings.library.iterdir() if not path.name.startswith(".")]) == 1


async def test_files_that_nobody_can_read_are_refused_at_once(api: Api) -> None:
    for data, code in ((b"", "file_empty"), (b"\x7fELF\x02\x01\x01\x00\x00\x00", "file_unsupported")):
        reply = await api.post(
            "/api/sources/file", params={"local_only": True}, content=data, headers={"x-file-name": "a"}
        )
        assert reply.json()["error"]["code"] == code
    assert (await api.get("/api/sources")).json() == []


async def test_a_damaged_file_is_a_failure_and_no_empty_success(api: Api, provider: FakeProvider) -> None:
    source = await add(api, "Kvant fizikasi.pdf", b"%PDF-1.7 broken")
    assert (source["reading"]["state"], source["reading"]["error"]) == ("failed", "file_damaged")
    assert source["read_at"] is None and source["passages"] == 0
    # The model is told that it does not know this book.
    await finished(api, await send(api, "Kvant fizikasi kitobida nima deyilgan?"))
    [(_, asked)] = texts(provider.asked()[0].messages)
    assert "not read yet or not readable" in asked and '"Kvant fizikasi.pdf"' in asked


async def test_a_new_version_takes_the_place_of_the_old_one(api: Api, settings: Settings) -> None:
    source = await add(api)
    await api.patch(f"/api/sources/{source['id']}", json={"name": "Uy ijarasi"})
    begun = await finished(api, await send(api, "Ijara haqi har oy qancha?"))
    [given] = begun["messages"][1]["recalled"]["passages"]

    new = RENT.replace("4 500 000", "5 200 000")
    path = f"/api/sources/{source['id']}/file"
    reply = await api.put(path, content=new.encode(), headers={"x-file-name": "yangi.txt"})
    assert reply.status_code == 200, reply.text
    after = await settled(api, source["id"])
    assert (after["name"], after["reading"]["state"]) == ("Uy ijarasi", "done")
    whole = await read(api, source["id"])
    assert "5 200 000" in whole["passages"][0]["text"] and whole["passages"][0]["id"] != given["passage_id"]
    assert len(list((settings.library / source["id"]).iterdir())) == 1
    found = (await api.get("/api/sources/search", params={"q": "5 200 000"})).json()
    assert found["sources"][0]["source_id"] == source["id"]
    assert (await api.get("/api/sources/search", params={"q": "4 500 000"})).json()["sources"] == []

    # Reading the same thing again changes nothing, so answers still know what they were given.
    await api.post(f"/api/sources/{source['id']}/read")
    await settled(api, source["id"])
    assert (await read(api, source["id"]))["passages"][0]["id"] == whole["passages"][0]["id"]


async def test_what_was_read_stays_if_a_new_version_cannot_be_read(api: Api) -> None:
    source = await add(api)
    broken = b"%PDF-1.7 broken"
    await api.put(f"/api/sources/{source['id']}/file", content=broken, headers={"x-file-name": "yangi.pdf"})
    after = await settled(api, source["id"])
    assert after["reading"]["error"] == "file_damaged" and after["read_at"] == source["read_at"]
    assert "4 500 000" in (await read(api, source["id"]))["passages"][0]["text"]


async def test_explanations_in_the_users_own_words(api: Api, provider: FakeProvider) -> None:
    body = {
        "name": "Toʻlov qoidasi",
        "text": "# Toʻlov\nIjara haqi har oyning 3-sanasida toʻlanadi.",
        "local_only": False,
    }
    reply = await api.post("/api/sources/text", json=body)
    assert reply.status_code == 201, reply.text
    source = await settled(api, reply.json()["id"])
    assert (source["kind"], source["name"], source["passages"]) == ("explanation", "Toʻlov qoidasi", 1)
    begun = await finished(api, await send(api, "Ijara haqi qachon toʻlanadi?"))
    [given] = begun["messages"][1]["recalled"]["passages"]
    assert (given["kind"], given["heading"]) == ("explanation", "Toʻlov")


# In the background


async def test_work_goes_on_after_a_restart(api: Api, start: Callable[[], Awaitable[Api]]) -> None:
    waiting = asyncio.Event()

    async def never(*_: object) -> None:
        waiting.set()
        await asyncio.Event().wait()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(reading.Reader, "read", never)
        reply = await api.post(
            "/api/sources/file", params={"local_only": False}, content=RENT.encode(), headers={"x-file-name": "a.txt"}
        )
        assert reply.status_code == 201, reply.text
        await waiting.wait()
        [now] = (await api.get("/api/work")).json()
        assert (now["source_id"], now["work"]["state"]) == (reply.json()["id"], "running")
        assert now["work"]["stage"] == "reading"
    # From here on it can be read, and the server that starts now goes on with it at once.
    api = await start()
    source = await settled(api, reply.json()["id"])
    assert source["reading"]["state"] == "done" and source["passages"] == 1
    assert (await api.get("/api/work")).json() == []


async def test_work_can_be_stopped_and_begun_again(api: Api) -> None:
    waiting = asyncio.Event()

    async def never(*_: object) -> None:
        waiting.set()
        await asyncio.Event().wait()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(reading.Reader, "read", never)
        reply = await api.post(
            "/api/sources/file", params={"local_only": False}, content=RENT.encode(), headers={"x-file-name": "a.txt"}
        )
        assert reply.status_code == 201, reply.text
        await waiting.wait()
        path = f"/api/sources/{reply.json()['id']}"
        stopped = (await api.post(f"{path}/stop")).json()
        assert (stopped["reading"]["state"], stopped["read_at"]) == ("stopped", None)
    await api.post(f"{path}/read")
    assert (await settled(api, reply.json()["id"]))["reading"]["state"] == "done"


async def test_stop_everything_ends_reading_too(api: Api) -> None:
    waiting = asyncio.Event()

    async def never(*_: object) -> None:
        waiting.set()
        await asyncio.Event().wait()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(reading.Reader, "read", never)
        for name in ("a", "b", "c"):
            await api.post(
                "/api/sources/file", params={"local_only": False}, content=name * 50, headers={"x-file-name": name}
            )
        await waiting.wait()
        await api.post("/api/stop", params={"library": False})
        assert len((await api.get("/api/work")).json()) == 3
        await api.post("/api/stop")
        assert {one["reading"]["state"] for one in (await api.get("/api/sources")).json()} == {"stopped"}


# Pictures, and pages that are pictures


async def test_a_picture_is_described_by_a_model(api: Api, provider: FakeProvider, settings: Settings) -> None:
    provider.looks = ["Fotosintez sxemasi\n\nBarg quyosh nuri, suv va karbonat angidriddan glukoza hosil qiladi."]
    source = await add(api, "sxema.png", drawing("Fotosintez"))
    assert (source["kind"], source["pictures"], source["reading"]["state"]) == ("picture", 1, "done")
    whole = await read(api, source["id"])
    assert whole["passages"][0]["origin"] == "seen"
    [shown] = whole["pictures"]
    assert shown["passage_id"] == whole["passages"][0]["id"]
    got = await api.get(f"/api/sources/{source['id']}/pictures/{shown['id']}")
    assert got.headers["content-type"] == "image/png" and got.content[:4] == b"\x89PNG"
    # The answer is told that a model only saw this.
    await finished(api, await send(api, "Barg glukozani nimadan hosil qiladi?"))
    assert "described from a picture" in texts(provider.asked()[0].messages)[0][1]
    assert provider.looked()[0].model.id == SEEING.id


async def test_a_private_picture_is_not_shown_to_a_model_elsewhere(api: Api, provider: FakeProvider) -> None:
    source = await add(api, "sxema.png", drawing("Pasport"), local_only=True)
    assert (source["reading"]["state"], source["reading"]["error"]) == ("failed", "no_sight")
    assert provider.requests == []
    # With a model on this computer that can see it works.
    provider.known = [
        MODEL,
        SEEING,
        Model("fake", "eye", "Eye", context=8000, max_output=4000, vision=True, local=True),
    ]
    provider.looks = ["Pasport nusxasi, seriyasi AA bilan boshlanadi."]
    await api.get("/api/models", params={"refresh": True})
    await api.post(f"/api/sources/{source['id']}/read")
    assert (await settled(api, source["id"]))["reading"]["state"] == "done"
    assert {request.model.name for request in provider.requests} == {"eye"}


async def test_pages_without_text_are_looked_at(
    api: Api, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(looking, "AT_ONCE", 1)
    provider.looks = ["# Suv\nSuv 100 gradusda qaynaydi.", "UNREADABLE"]
    source = await add(api, "skan.pdf", pdf_of_pictures(drawing("Birinchi bet"), drawing("Ikkinchi bet"), None))
    assert (source["reading"]["state"], source["pages"]) == ("done", 3)
    # The empty page was not shown to anybody.
    assert len(provider.looked()) == 2
    whole = await read(api, source["id"])
    assert [(p["page"], p["origin"], p["heading"]) for p in whole["passages"]] == [(1, "seen", "Suv")]
    assert source["gaps"] == [{"what": "page", "why": "unclear", "count": 1, "ranges": [[2, 2]], "names": []}]


async def test_pages_are_not_looked_at_without_permission(api: Api, provider: FakeProvider) -> None:
    source = await add(api, "skan.pdf", pdf_of_pictures(drawing("Bet")), look=False)
    assert (source["reading"]["state"], source["reading"]["error"]) == ("failed", "file_no_text")
    assert provider.requests == []


async def test_a_long_scan_goes_on_where_it_was(
    api: Api, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(looking, "AT_ONCE", 1)
    provider.looks = ["Birinchi bet matni shu yerda.", ProviderError(ErrorCode.NO_BALANCE)]
    source = await add(api, "skan.pdf", pdf_of_pictures(*(drawing(f"Bet {n}") for n in range(1, 5))))
    assert (source["reading"]["state"], source["reading"]["error"]) == ("done", "no_balance")
    assert source["gaps"] == [{"what": "page", "why": "not_seen", "count": 3, "ranges": [[2, 4]], "names": []}]
    assert source["passages"] == 1
    provider.requests.clear()
    provider.looks = [f"{n}-bet matni shu yerda." for n in range(2, 5)]
    await api.post(f"/api/sources/{source['id']}/read")
    after = await settled(api, source["id"])
    assert (after["reading"]["error"], after["gaps"], after["passages"]) == (None, [], 4)
    assert len(provider.looked()) == 3


async def test_a_page_can_be_looked_at_as_it_is(api: Api) -> None:
    source = await add(api, "kitob.pdf", pdf("Salom dunyo", "Ikkinchi sahifa"))
    page = await api.get(f"/api/sources/{source['id']}/pages/2")
    assert page.headers["content-type"] == "image/jpeg"
    with Image.open(io.BytesIO(page.content)) as image:
        assert max(image.size) == 1800
    text = await add(api)
    assert (await api.get(f"/api/sources/{text['id']}/pages/1")).status_code == 404


def pdf_of_pictures(*pages: bytes | None) -> bytes:
    """What a scanner makes: each page is one picture. None is an empty sheet."""
    sheets = []
    for data in pages:
        sheet = Image.new("RGB", (620, 877), (250, 250, 248))
        if data is not None:
            with Image.open(io.BytesIO(data)) as drawn:
                sheet.paste(drawn, (80, 80))
        sheets.append(sheet)
    buffer = io.BytesIO()
    sheets[0].save(buffer, "PDF", save_all=True, append_images=sheets[1:])
    return buffer.getvalue()


def epub(*chapters: str, title: str = "Botanika", pictures: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr(
            "META-INF/container.xml",
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
            '<rootfile full-path="OEBPS/book.opf"/></rootfiles></container>',
        )
        items = "".join(
            f'<item id="c{n}" href="text/c{n}.xhtml" media-type="application/xhtml+xml"/>'
            for n in range(len(chapters))
        )
        spine = "".join(f'<itemref idref="c{n}"/>' for n in range(len(chapters)))
        archive.writestr(
            "OEBPS/book.opf",
            '<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f"<dc:title>{title}</dc:title><dc:creator>A. Olimov</dc:creator><dc:language>uz</dc:language></metadata>"
            f"<manifest>{items}</manifest><spine>{spine}</spine></package>",
        )
        for number, chapter in enumerate(chapters):
            archive.writestr(f"OEBPS/text/c{number}.xhtml", f"<html><body>{chapter}</body></html>")
        for name, data in (pictures or {}).items():
            archive.writestr(f"OEBPS/images/{name}", data)
    return buffer.getvalue()


async def test_books_with_their_chapters_and_diagrams(api: Api, provider: FakeProvider) -> None:
    provider.looks = ["Barg kesimi: ustki epidermis, mezofill, ostki epidermis."]
    book = epub(
        "<h1>Ildiz</h1><p>Ildiz suvni soʻradi.</p>",
        '<h1>Barg</h1><p>Barg tuzilishi rasmda.</p><img src="../images/barg.png" alt=""/>'
        '<img src="../images/belgi.png"/><p>Mezofill fotosintez qiladi.</p>',
        pictures={"barg.png": drawing("Barg"), "belgi.png": drawing("x", size=(40, 40))},
    )
    source = await add(api, "kitob.epub", book)
    assert (source["name"], source["author"], source["language"]) == ("Botanika", "A. Olimov", "uz")
    whole = await read(api, source["id"])
    assert "[Picture" not in "".join(passage["text"] for passage in whole["passages"])
    [seen] = [passage for passage in whole["passages"] if passage["origin"] == "seen"]
    assert "epidermis" in seen["text"] and seen["heading"] == "Barg"
    assert [shown["passage_id"] for shown in whole["pictures"]] == [seen["id"]]
    assert len(provider.looked()) == 1  # Symbols are not worth a look.


async def test_diagrams_that_nobody_looked_at_are_counted(api: Api) -> None:
    book = epub('<p>Matn bor.</p><img src="../images/a.png"/>', pictures={"a.png": drawing("A")})
    source = await add(api, "kitob.epub", book, look=False)
    assert source["gaps"] == [{"what": "picture", "why": "not_seen", "count": 1, "ranges": [], "names": []}]
    assert source["passages"] == 1


async def test_word_documents_with_diagrams(api: Api, provider: FakeProvider) -> None:
    provider.looks = ["Suv aylanishi: bugʻlanish, bulut, yomgʻir."]
    relations = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId7" Type="http://x/image" Target="media/image1.png"/></Relationships>'
    )
    blip = (
        '<w:p><w:r><w:t>Rasm quyida</w:t></w:r><w:r><w:drawing xmlns:a="http://schemas.openxmlformats.org/drawingml/'
        '2006/main"><a:blip xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'r:embed="rId7"/></w:drawing></w:r></w:p>'
    )
    buffer = io.BytesIO(docx(blip))
    with zipfile.ZipFile(buffer, "a") as archive:
        archive.writestr("word/_rels/document.xml.rels", relations)
        archive.writestr("word/media/image1.png", drawing("Suv"))
    source = await add(api, "dars.docx", buffer.getvalue())
    whole = await read(api, source["id"])
    assert [(passage["origin"], passage["text"].strip()) for passage in whole["passages"]] == [
        ("text", "Rasm quyida"),
        ("seen", "Suv aylanishi: bugʻlanish, bulut, yomgʻir."),
    ]
    # The same file attached to a message is only its text.
    attached = await api.post("/api/files", content=buffer.getvalue(), headers={"x-file-name": "dars.docx"})
    assert attached.json()["text_chars"] == len("Rasm quyida")


# Source code


async def test_an_archive_of_source_code(api: Api) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("loyiha-main/README.md", "# Hisoblagich\nBu dastur ijara haqini hisoblaydi.")
        archive.writestr(
            "loyiha-main/src/rent.py", "import math\n\n\ndef monthlyRent(area):\n    return area * 90_000\n"
        )
        archive.writestr("loyiha-main/node_modules/x/index.js", "module.exports = 1")
        archive.writestr("loyiha-main/logo.png", b"\x89PNG\x00\x00")
        archive.writestr("loyiha-main/package-lock.json", "{}")
    source = await add(api, "loyiha.zip", buffer.getvalue())
    assert (source["kind"], source["files"]) == ("repository", 2)
    assert {gap["why"]: gap["names"] for gap in source["gaps"]} == {
        "foreign": ["node_modules/x/index.js"],
        "binary": ["logo.png"],
        "generated": ["package-lock.json"],
    }
    whole = await read(api, source["id"])
    assert [(p["path"], p["line"], p["heading"]) for p in whole["passages"]] == [
        ("README.md", 1, "Hisoblagich"),
        ("src/rent.py", 1, "monthlyRent"),
    ]
    # Names in code are found by the words that they are made of.
    found = (await api.get("/api/sources/search", params={"q": "monthly rent"})).json()["sources"]
    assert found[0]["hits"][0]["path"] == "src/rent.py"


# Searching


async def test_words_are_found_in_names_and_text(api: Api) -> None:
    rent = await add(api)
    other = await add(api, "sklad.md", "# Склад\nОтветственный за склад: Тимур.")

    async def search(query: str) -> list[dict[str, Any]]:
        return list((await api.get("/api/sources/search", params={"q": query})).json()["sources"])

    [found] = await search("ижара ҳақи")
    assert found["source_id"] == rent["id"]
    assert "ijara haqi" in "".join(part["text"] for part in found["hits"][0]["fragments"])
    # Endings do not matter, although the text only has "shartnoma" and "Toʻlov".
    [found] = await search("shartnomalar to'lovi")
    assert found["source_id"] == rent["id"]
    assert {part["text"] for hit in found["hits"] for part in hit["fragments"] if part["hit"]} >= {"Toʻlov"}
    [found] = await search("sklad")
    assert found["source_id"] == other["id"]
    assert [part["text"] for part in found["name"] if part["hit"]] == ["sklad"]
    assert await search("yoʻq bunday soʻz") == []


# Using them for answers


async def test_an_answer_gets_the_passages_that_fit(api: Api, provider: FakeProvider) -> None:
    source = await add(api)
    begun = await finished(api, await send(api, "Ijara haqi har oy qancha?"))
    [given] = begun["messages"][1]["recalled"]["passages"]
    assert (given["number"], given["source"], given["source_id"]) == (1, "ijara.txt", source["id"])
    [(_, asked)] = texts(provider.asked()[0].messages)
    marker = begun["messages"][1]["id"]
    assert f'<sources id="{marker}">' in asked and "[1] ijara.txt" in asked and "4 500 000" in asked
    assert "Ijara haqi har oy qancha?" in asked
    assert (await api.get("/api/sources")).json()[0]["used_count"] == 1

    # What was given once is still there for the next question, and is not looked up again.
    later = await finished(api, await send(api, "Ijara shartnomasi qachon tugaydi?", begun))
    assert later["messages"][3]["recalled"] is None
    assert "4 500 000" in texts(provider.asked()[1].messages)[0][1]


async def test_a_private_source_is_only_counted(api: Api, provider: FakeProvider) -> None:
    await add(api, local_only=True)
    begun = await finished(api, await send(api, "Ijara haqi har oy qancha?"))
    recalled = begun["messages"][1]["recalled"]
    assert recalled.pop("withheld") == 1 and not any(recalled.values())
    assert "4 500 000" not in str(provider.requests)


async def test_a_source_that_is_withdrawn_is_no_longer_sent(api: Api, provider: FakeProvider) -> None:
    source = await add(api)
    begun = await finished(api, await send(api, "Ijara haqi har oy qancha?"))
    await api.patch(f"/api/sources/{source['id']}", json={"local_only": True})
    provider.requests.clear()
    await finished(api, await send(api, "Rahmat, tushunarli", begun))
    assert "4 500 000" not in str([request.messages for request in provider.requests])


async def test_a_deleted_source_leaves_the_answers_too(api: Api) -> None:
    source = await add(api)
    begun = await finished(api, await send(api, "Ijara haqi har oy qancha?"))
    await api.delete(f"/api/sources/{source['id']}")
    now = (await api.get(f"/api/conversations/{begun['id']}")).json()
    assert now["messages"][1]["recalled"] is None


async def test_passages_leave_room_for_the_conversation(api: Api, provider: FakeProvider) -> None:
    long = "\n\n".join(f"Ijara haqi {n}-oy uchun. " + "Ijara haqi haqida gap. " * 40 for n in range(30))
    await add(api, "long.txt", long)
    provider.scripts = [answer("ok")]
    begun = await finished(api, await send(api, "Ijara haqi qancha?"))
    given = begun["messages"][1]["recalled"]["passages"]
    # A fifth of the model's context at most.
    assert 1 <= len(given) <= 8
    assert sum(len(item["text"]) for item in given) / 2 < SEEING.context


async def test_pictures_can_be_blank(api: Api, provider: FakeProvider) -> None:
    provider.looks = ["UNREADABLE"]
    source = await add(api, "boʻsh.png", picture("PNG", (300, 300)))
    assert (source["reading"]["state"], source["reading"]["error"]) == ("failed", "file_no_text")
