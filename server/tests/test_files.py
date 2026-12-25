import io
import json
import zipfile
import zlib
from pathlib import Path

import httpx
import pytest
from PIL import Image

from argus.config import Settings
from argus.errors import AppError
from argus.files.extract import extract
from argus.files.pictures import EDGE
from argus.files.reading import clean
from argus.files.store import clean_name

from .support import FakeProvider, answer
from .test_conversations import finished, send

DOCUMENT = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def pdf(*pages: str) -> bytes:
    """A small but complete PDF, written by hand."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b""]
    kids = []
    for text in pages:
        stream = zlib.compress(f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1"))
        kids.append(len(objects) + 1)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R /Resources << /Font "
            b"<< /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> >>" % (len(objects) + 2)
        )
        objects.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream" % (len(stream), stream))
    objects[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(kids), b" ".join(b"%d 0 R" % k for k in kids))
    data, places = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        places.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    data += b"".join(b"%010d 00000 n \n" % place for place in places)
    return data + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, table)


def docx(body: str, prologue: str = "") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        xml = f'<?xml version="1.0"?>{prologue}<w:document xmlns:w="{DOCUMENT}"><w:body>{body}</w:body></w:document>'
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


def picture(kind: str, size: tuple[int, int] = (40, 20), mode: str = "RGB", **options: object) -> bytes:
    buffer = io.BytesIO()
    Image.new(mode, size, (200, 30, 30, 128)[: len(mode)] if mode != "P" else 1).save(buffer, kind, **options)
    return buffer.getvalue()


async def refused(data: bytes) -> str:
    with pytest.raises(AppError) as caught:
        await extract(data)
    return caught.value.code.value


async def test_pdf_pages_are_numbered() -> None:
    found, _ = await extract(pdf("First page here", "", "Third page here"))
    assert (found["kind"], found["pages"]) == ("document", 3)
    assert found["text"] == "[Page 1]\nFirst page here\n\n[Page 3]\nThird page here"


def test_the_usual_bullet_of_pdf_files_becomes_a_real_one() -> None:
    assert clean("\uf0b7 Band\r\n\x00\uf0b7\tYana") == "• Band\n•\tYana"


async def test_pdf_without_text_or_with_a_password() -> None:
    assert await refused(pdf("", "")) == "file_no_text"
    from pypdf import PdfWriter

    for password, expected in (("secret", "file_locked"), ("", None)):
        writer = PdfWriter(clone_from=io.BytesIO(pdf("Hidden but readable")))
        writer.encrypt(password, "owner", algorithm="AES-256")
        buffer = io.BytesIO()
        writer.write(buffer)
        if expected:
            assert await refused(buffer.getvalue()) == expected
        else:
            assert "Hidden but readable" in (await extract(buffer.getvalue()))[0]["text"]


async def test_word_documents() -> None:
    def paragraph(text: str, properties: str = "") -> str:
        return f"<w:p><w:pPr>{properties}</w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>"

    table = f"<w:tbl><w:tr><w:tc>{paragraph('a')}</w:tc><w:tc>{paragraph('b')}</w:tc></w:tr></w:tbl>"
    found, _ = await extract(
        docx(
            paragraph("Sarlavha", '<w:pStyle w:val="Heading1"/>')
            + paragraph("Oddiy matn")
            + paragraph("  Band", "<w:numPr/>")  # Some programs put blanks between the bullet and the text.
            + table
        )
    )
    assert found["text"] == "# Sarlavha\nOddiy matn\n- Band\n| a | b |"


async def test_hostile_and_unknown_files_are_refused() -> None:
    bomb = '<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;">]>'
    assert await refused(docx("<w:p><w:r><w:t>&b;</w:t></w:r></w:p>", bomb)) == "file_damaged"
    other = io.BytesIO()
    with zipfile.ZipFile(other, "w") as archive:
        archive.writestr("a.txt", "x")
    assert await refused(other.getvalue()) == "file_unsupported"
    assert await refused(b"") == "file_empty"
    assert await refused(b"   \n ") == "file_empty"
    assert await refused(b"\x7fELF\x02\x01\x01\x00\x00\x00") == "file_unsupported"
    assert await refused(b"%PDF-1.7 broken") == "file_damaged"
    assert await refused(b"\x89PNG broken") == "file_damaged"


async def test_a_picture_that_claims_to_be_enormous_is_refused() -> None:
    header = b"IHDR" + (60000).to_bytes(4) + (60000).to_bytes(4) + b"\x08\x02\x00\x00\x00"
    data = b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4) + header + zlib.crc32(header).to_bytes(4)
    assert await refused(data + b"\x00\x00\x00\x00IDAT" + zlib.crc32(b"IDAT").to_bytes(4)) == "file_too_large"


@pytest.mark.parametrize(
    ("data", "text"),
    [
        ("Oʻzbekcha — matn\r\nikki".encode(), "Oʻzbekcha — matn\nikki"),
        ("\ufeffBOM bilan".encode(), "BOM bilan"),
        ("Юникод".encode("utf-16"), "Юникод"),
        ("Старый русский файл".encode("cp1251"), "Старый русский файл"),
        ("Café déjà vu".encode("cp1252"), "Café déjà vu"),
        (b"a\x1b[31mred\x07", "a[31mred"),
    ],
)
async def test_text_in_many_encodings(data: bytes, text: str) -> None:
    assert (await extract(data))[0]["text"] == text


async def test_photos_lose_their_location_and_stand_upright() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # Taken with the camera on its side.
    exif[0x010F] = "SecretCameraMaker"
    exif.get_ifd(0x8825)[1] = "N"
    data = picture("JPEG", (400, 200), exif=exif)
    assert b"SecretCameraMaker" in data
    found, stored = await extract(data)
    assert (found["media_type"], found["width"], found["height"]) == ("image/jpeg", 200, 400)
    assert b"SecretCameraMaker" not in stored
    with Image.open(io.BytesIO(stored)) as image:
        assert not dict(image.getexif())


async def test_pictures_are_made_smaller_and_lose_transparency() -> None:
    found, stored = await extract(picture("PNG", (5000, 1000), "RGBA"))
    assert (found["width"], found["height"], found["media_type"]) == (EDGE, 410, "image/png")
    with Image.open(io.BytesIO(stored)) as image:
        assert image.mode == "RGB" and image.getpixel((5, 5))[0] > 220  # type: ignore[index]
    for kind in ("GIF", "WEBP", "BMP", "TIFF"):
        assert (await extract(picture(kind)))[0]["kind"] == "image"


async def test_a_file_travels_with_a_message(api: httpx.AsyncClient, provider: FakeProvider) -> None:
    provider.scripts = [answer("Read it")]
    headers = {"x-file-name": "hisobot%20%E2%84%961.txt"}
    added = await api.post("/api/files", content="Maxfiy raqam 42", headers=headers)
    assert added.status_code == 201, added.text
    info = added.json()
    assert (info["name"], info["text_chars"], info["text_cut"]) == ("hisobot №1.txt", 15, False)
    assert (await api.get(f"/api/files/{info['id']}")).text == "Maxfiy raqam 42"
    done = await finished(api, await send(api, "", attachments=[info["id"]]))
    assert done["messages"][0]["attachments"] == [info]
    assert "Maxfiy raqam 42" in provider.requests[0].messages[1].text
    assert (await api.delete(f"/api/files/{info['id']}")).status_code == 409
    await api.delete(f"/api/conversations/{done['id']}")
    assert (await api.get(f"/api/files/{info['id']}")).status_code == 404


async def test_pictures_need_a_model_that_can_see(
    api: httpx.AsyncClient, provider: FakeProvider, settings: Settings
) -> None:
    added = (await api.post("/api/files", content=picture("PNG"), headers={"x-file-name": "a.png"})).json()
    stored = settings.files / f"{added['id']}.png"
    assert stored.stat().st_mode & 0o777 == 0o600
    shown = await api.get(f"/api/files/{added['id']}")
    assert shown.headers["content-type"] == "image/png" and shown.content == stored.read_bytes()
    body = {
        "conversation_id": None,
        "parent_id": None,
        "text": "Look",
        "attachments": [added["id"]],
        "thinking": None,
        "uses_memory": True,
    }
    refusal = await api.post("/api/messages", json={**body, "model": "fake/small"})
    assert (refusal.status_code, refusal.json()["error"]["code"]) == (409, "no_vision")
    assert (await api.get("/api/conversations")).json()["conversations"] == []
    done = await finished(api, await send(api, "Look", attachments=[added["id"]], model="fake/seeing"))
    assert provider.requests[0].messages[1].images[0].data == stored.read_bytes()
    await api.delete(f"/api/conversations/{done['id']}")
    assert not stored.exists()


async def test_a_file_can_be_taken_back(api: httpx.AsyncClient, settings: Settings) -> None:
    added = (await api.post("/api/files", content=picture("PNG"), headers={"x-file-name": "a.png"})).json()
    assert (await api.delete(f"/api/files/{added['id']}")).status_code == 204
    assert (await api.get(f"/api/files/{added['id']}")).status_code == 404


def test_names_are_only_names() -> None:
    assert clean_name("../../etc/passwd") == "passwd"
    assert clean_name("C:\\Users\\me\\a.txt") == "a.txt"
    assert clean_name("\x00\n") == "file"
    long = clean_name("x" * 300 + ".pdf")
    assert len(long) == 120 and long.endswith(".pdf")


async def test_the_reader_has_no_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    """The process that opens untrusted files must not inherit the server's environment."""
    import asyncio

    seen: list[object] = []
    real = asyncio.create_subprocess_exec

    async def spy(*command: str, **options: object) -> object:
        seen.append(options["env"])
        return await real(*command, **options)  # type: ignore[arg-type]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-secret-secret")
    await extract(b"text")
    assert seen == [{"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}]


def test_the_interface_types_are_up_to_date(settings: Settings) -> None:
    """`web/src/api/openapi.json` must match the server. If this fails, run `npm --prefix web run api`."""
    from argus.app import create_app

    stored = Path(__file__).parents[2] / "web" / "src" / "api" / "openapi.json"
    if stored.exists():
        assert json.loads(stored.read_text()) == create_app(settings, []).openapi()
