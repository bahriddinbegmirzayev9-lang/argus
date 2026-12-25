"""Learning from places on the web. No test here leaves this computer: a made-up web answers the requests."""

import asyncio
import io
import tarfile
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from argus.config import Settings
from argus.errors import AppError, ErrorCode
from argus.links import fetch as module
from argus.links import site
from argus.links.addresses import archives, understand
from argus.links.fetch import is_public

from .support import FakeProvider, texts
from .test_conversations import finished, send
from .test_files import pdf
from .test_library import drawing, read, settled

type Api = httpx.AsyncClient

ARTICLE = """<!doctype html><html lang="uz"><head><title>Fotosintez nima?</title>
<meta name="author" content="A. Olimov"><meta property="article:modified_time" content="2026-11-03T10:00:00Z"></head>
<body><nav><a href="/">Bosh sahifa</a><a href="/bot">Botanika</a></nav>
<article><h1>Fotosintez nima?</h1><p>Fotosintez — oʻsimliklar yorugʻlik yordamida karbonat angidrid va suvdan
glukoza hosil qiladigan jarayon. U asosan barglarda, xloroplastlarda kechadi.</p>
<h2>Bosqichlari</h2><p>Yorugʻlik bosqichida suv parchalanadi va kislorod ajraladi. Qorongʻilik bosqichida
karbonat angidriddan shakar hosil boʻladi.</p><img src="sxema.png" width="600"></article>
<footer>Barcha huquqlar himoyalangan. Cookie siyosati.</footer></body></html>"""


class Web:
    """A small internet. Hosts that are not in it do not exist."""

    def __init__(self) -> None:
        self.pages: dict[str, httpx.Response | Callable[[], httpx.Response]] = {}
        self.hosts = {"maktab.uz": ["93.184.216.34"], "codeload.github.com": ["140.82.121.9"]}
        #: What a search on a host says, by its words.
        self.found: dict[tuple[str, str], Callable[[], httpx.Response]] = {}
        self.asked: list[str] = []
        self.requests: list[httpx.Request] = []

    def put(
        self, address: str, content: str | bytes, media_type: str = "text/html; charset=utf-8", **more: Any
    ) -> None:
        data = content.encode() if isinstance(content, str) else content
        self.pages[address] = httpx.Response(200, content=data, headers={"content-type": media_type, **more})

    def answer(self, request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        # The connection goes to the address that was checked, but the site is asked by its name.
        assert request.url.host in self.hosts[host.partition(":")[0]]
        assert request.extensions["sni_hostname"] == host.partition(":")[0]
        address = f"{request.url.scheme}://{host}{request.url.raw_path.decode()}"
        self.asked.append(address)
        self.requests.append(request)
        found = self.pages.get(address) or self.found.get((host, request.url.params.get("gsrsearch", "")))
        if found is None:
            return httpx.Response(404, text="nothing here")
        if callable(found):
            return found()
        return httpx.Response(found.status_code, content=found.content, headers=found.headers)


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> Web:
    made = Web()

    async def resolve(host: str, _: int) -> list[str]:
        if host not in made.hosts:
            raise OSError("unknown")
        return made.hosts[host]

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(made.answer), headers={"user-agent": module.AGENT})

    monkeypatch.setattr(module, "resolve", resolve)
    monkeypatch.setattr(module, "new_client", client)
    monkeypatch.setattr(site, "PAUSE", 0.0)
    return made


async def link(api: Api, address: str, **wishes: Any) -> dict[str, Any]:
    reply = await api.post("/api/sources/link", json={"address": address, "local_only": False, **wishes})
    assert reply.status_code == 201, reply.text
    return await settled(api, reply.json()["id"])


# Addresses


@pytest.mark.parametrize(
    ("text", "kind", "address"),
    [
        ("docs.python.org/3/", "page", "https://docs.python.org/3/"),
        ("https://a.uz/b?utm_source=x&id=5#qism", "page", "https://a.uz/b?id=5"),
        ("https://youtu.be/dQw4w9WgXcQ?si=abc", "video", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
        ("https://m.youtube.com/watch?list=1&v=dQw4w9WgXcQ", "video", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
        ("https://www.youtube.com/@kanal", "page", "https://www.youtube.com/@kanal"),
        ("github.com/ali/hisob.git", "repository", "https://github.com/ali/hisob"),
        ("https://github.com/ali/hisob/issues/3", "page", "https://github.com/ali/hisob/issues/3"),
        ("https://github.com/features/actions", "page", "https://github.com/features/actions"),
    ],
)
def test_what_an_address_leads_to(text: str, kind: str, address: str) -> None:
    found = understand(text)
    assert (found.kind, found.address) == (kind, address)


@pytest.mark.parametrize(
    "text",
    ["", "salom", "localhost:8765", "javascript:alert(1)", "file:///etc/passwd", "https://u:p@a.uz", "ftp://a.uz"],
)
def test_what_is_no_address_of_the_web(text: str) -> None:
    with pytest.raises(AppError) as error:
        understand(text)
    assert error.value.code is ErrorCode.ADDRESS_INVALID


def test_a_folder_of_a_repository() -> None:
    found = understand("https://github.com/ali/hisob/tree/yangi/2/docs")
    assert archives(found) == [
        ("https://codeload.github.com/ali/hisob/tar.gz/yangi", "2/docs"),
        ("https://codeload.github.com/ali/hisob/tar.gz/yangi/2", "docs"),
        ("https://codeload.github.com/ali/hisob/tar.gz/yangi/2/docs", ""),
    ]


_INSIDE = (
    "127.0.0.1 10.0.0.5 192.168.1.1 169.254.169.254 100.64.0.1 0.0.0.0 224.0.0.1 ::1 fe80::1 fd00::1"
    " ::ffff:192.168.1.1 64:ff9b::c0a8:101 2002:c0a8:101::1"
)


@pytest.mark.parametrize("address", _INSIDE.split())
def test_places_inside_a_network(address: str) -> None:
    assert not is_public(address)


def test_places_on_the_internet() -> None:
    assert is_public("93.184.216.34") and is_public("2606:4700::1111") and is_public("64:ff9b::5db8:d822")


# Pages


async def test_an_article_is_read_without_what_is_around_it(api: Api, web: Web, provider: FakeProvider) -> None:
    web.put("https://maktab.uz/fotosintez", ARTICLE)
    source = await link(api, "maktab.uz/fotosintez?utm_source=tg")
    assert (source["name"], source["author"], source["kind"]) == ("Fotosintez nima?", "A. Olimov", "page")
    assert (source["language"], source["version"], source["original"]) == ("uz", "2026-11-03", False)
    assert source["address"] == "https://maktab.uz/fotosintez"
    text = "".join(passage["text"] for passage in (await read(api, source["id"]))["passages"])
    assert "xloroplastlarda" in text and "Bosh sahifa" not in text and "Cookie" not in text
    # The picture is not fetched, and nobody is led to believe that it was.
    assert source["gaps"] == [{"what": "picture", "why": "not_seen", "count": 1, "ranges": [], "names": []}]
    [request] = web.requests
    assert request.headers["user-agent"].startswith("Argus/")
    assert not {"cookie", "referer", "accept-language", "authorization"} & set(request.headers)

    begun = await finished(api, await send(api, "Fotosintezda kislorod qaysi bosqichda ajraladi?"))
    assert begun["messages"][1]["recalled"]["passages"][0]["source"] == "Fotosintez nima?"
    assert "[1] Fotosintez nima?" in texts(provider.asked()[0].messages)[0][1]

    again = await api.post(
        "/api/sources/link", json={"address": "https://maktab.uz/fotosintez#a", "local_only": True}
    )
    assert again.json()["error"] == {"code": "source_known", "detail": source["id"]}


async def test_the_name_of_the_site_is_no_part_of_a_title(api: Api, web: Web) -> None:
    head = "<!doctype html><title>Barg tuzilishi — Vikipediya</title>"
    body = "<h1><span>2. </span>Barg <i>tuzilishi</i></h1><p>" + "Barg oʻsimlikning muhim aʼzosi. " * 8
    web.put("https://maktab.uz/barg", head + body)
    source = await link(api, "maktab.uz/barg")
    assert source["name"] == "Barg tuzilishi — Vikipediya"  # The heading has a number that the title lacks.
    assert "# 2. Barg tuzilishi" in (await read(api, source["id"]))["passages"][0]["text"]
    web.put("https://maktab.uz/gul", head.replace("Barg", "Gul") + "<h1>Gul tuzilishi</h1><p>" + "Gul haqida. " * 20)
    assert (await link(api, "maktab.uz/gul"))["name"] == "Gul tuzilishi"


async def test_a_page_is_read_again(api: Api, web: Web) -> None:
    web.put("https://maktab.uz/a", ARTICLE)
    source = await link(api, "maktab.uz/a")
    web.put("https://maktab.uz/a", ARTICLE.replace("barglarda", "poyalarda"))
    await api.post(f"/api/sources/{source['id']}/read")
    assert (await settled(api, source["id"]))["reading"]["state"] == "done"
    assert "poyalarda" in str(await read(api, source["id"]))
    # If the site is gone, what was read stays.
    web.pages.clear()
    await api.post(f"/api/sources/{source['id']}/read")
    assert (await settled(api, source["id"]))["reading"]["error"] == "page_missing"
    assert "poyalarda" in str(await read(api, source["id"]))


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (lambda: httpx.Response(403), "site_refused"),
        (lambda: httpx.Response(429), "site_busy"),
        (lambda: httpx.Response(500), "site_busy"),
        (lambda: httpx.Response(503, headers={"cf-mitigated": "challenge"}), "site_refused"),
        (lambda: httpx.Response(302, headers={"location": "/yopiq"}), "site_refused"),
        (lambda: httpx.Response(302, headers={"location": "http://192.168.1.1/"}), "address_private"),
        (lambda: httpx.Response(302, headers={"location": "file:///etc/passwd"}), "address_invalid"),
        (
            lambda: httpx.Response(200, html="<title>x</title><script></script><script></script>"),
            "page_needs_scripts",
        ),
        (lambda: httpx.Response(200, html="<title>x</title><p>Tez orada</p>"), "page_empty"),
    ],
)
async def test_pages_that_cannot_be_read(
    api: Api, web: Web, answer: Callable[[], httpx.Response], error: str
) -> None:
    web.pages["https://maktab.uz/yopiq"] = answer
    source = await link(api, "maktab.uz/yopiq")
    assert (source["reading"]["state"], source["reading"]["error"]) == ("failed", error)
    assert source["read_at"] is None


async def test_a_name_that_leads_into_the_own_network_is_refused(api: Api, web: Web) -> None:
    web.hosts["yomon.uz"] = ["93.184.216.34", "127.0.0.1"]
    web.put("https://yomon.uz/", ARTICLE)
    assert (await link(api, "yomon.uz"))["reading"]["error"] == "address_private"
    assert (await link(api, "yoq.uz"))["reading"]["error"] == "site_unreachable"
    assert web.asked == []


async def test_a_redirection_is_followed(api: Api, web: Web) -> None:
    web.pages["https://maktab.uz/eski"] = lambda: httpx.Response(301, headers={"location": "/yangi"})
    web.put("https://maktab.uz/yangi", ARTICLE)
    assert (await link(api, "maktab.uz/eski"))["address"] == "https://maktab.uz/yangi"


# Files


async def test_a_file_on_the_web(api: Api, web: Web, settings: Settings) -> None:
    book = pdf("Fizika asoslari haqida kitob", "Ikkinchi sahifa")
    web.put(
        "https://maktab.uz/fayl/Fizika%20asoslari.pdf",
        book,
        "application/pdf",
        **{"last-modified": "Tue, 03 Nov 2026 10:00:00 GMT"},
    )
    source = await link(api, "https://maktab.uz/fayl/Fizika%20asoslari.pdf")
    assert (source["name"], source["kind"], source["pages"]) == ("Fizika asoslari.pdf", "document", 2)
    assert (source["version"], source["original"], source["size"]) == ("2026-11-03", True, len(book))
    assert (await api.get(f"/api/sources/{source['id']}/original")).content == book
    assert (await api.get(f"/api/sources/{source['id']}/pages/1")).status_code == 200
    # Reading it again does not leave the former file behind.
    await api.post(f"/api/sources/{source['id']}/read")
    await settled(api, source["id"])
    async with asyncio.timeout(5):
        while len(list((settings.library / source["id"]).iterdir())) > 1:  # noqa: ASYNC110
            await asyncio.sleep(0.01)
    assert (await api.get(f"/api/sources/{source['id']}/original")).content == book


async def test_a_picture_on_the_web(api: Api, web: Web, provider: FakeProvider) -> None:
    web.put("https://maktab.uz/sxema.png", drawing("Barg"), "image/png")
    provider.looks = ["Barg kesimi: epidermis va mezofill koʻrsatilgan sxema."]
    source = await link(api, "maktab.uz/sxema.png")
    assert (source["kind"], source["name"], source["reading"]["state"]) == ("picture", "sxema.png", "done")


# Several pages


def lesson(name: str, *leads: str) -> str:
    links = "".join(f'<a href="{lead}">{lead}</a> ' for lead in leads)
    text = f"{name} haqida dars. " + f"{name} juda muhim mavzu, uni yaxshi oʻrganish kerak. " * 5
    head = f"<!doctype html><html><head><title>{name}</title></head>"
    return f"{head}<body><nav>{links}</nav><h1>{name}</h1><p>{text}</p></body></html>"


async def test_a_site_with_its_chapters(api: Api, web: Web) -> None:
    start = "https://maktab.uz/kurs/"
    web.put(
        start, lesson("Kirish", "bir.html", "ikki.html", "/boshqa/", "https://yoq.uz/", "fayl.zip", "maxfiy/a.html")
    )
    web.put(f"{start}bir.html", lesson("Ildiz", "ikki.html#qism", "./", "uch/"))
    web.put(f"{start}ikki.html", lesson("Barg", "yoqolgan.html"))
    web.put(f"{start}uch/", lesson("Gul", "index.html"))
    web.put("https://maktab.uz/robots.txt", "User-agent: *\nDisallow: /kurs/maxfiy/\n", "text/plain")
    source = await link(api, start, follow=True)
    assert (source["name"], source["files"], source["kind"]) == ("Kirish", 4, "page")
    passages = (await read(api, source["id"]))["passages"]
    assert [(p["path"], p["heading"]) for p in passages] == [
        (None, "Kirish"),
        ("bir.html", "Ildiz"),
        ("ikki.html", "Barg"),
        ("uch/", "Gul"),
    ]
    assert {(gap["why"], *gap["names"]) for gap in source["gaps"]} == {
        ("unreachable", "yoqolgan.html"),
        ("too_many", "maxfiy/a.html"),
    }
    assert not any("maxfiy" in address or "boshqa" in address for address in web.asked)

    web.asked.clear()
    alone = await link(api, f"{start}bir.html")
    assert alone["files"] is None and web.asked == [f"{start}bir.html"]


async def test_a_site_is_not_read_without_end(api: Api, web: Web, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(site, "MOST_PAGES", 5)
    for number in range(9):
        web.put(f"https://maktab.uz/k/{number}", lesson(f"Dars {number}", f"{number + 1}", f"{number + 2}"))
    source = await link(api, "https://maktab.uz/k/0", follow=True)
    assert source["files"] == 5
    assert [gap["why"] for gap in source["gaps"]] == ["too_many"]


# Repositories


def repository(files: dict[str, str], commit: str = "a1" * 20) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(
        fileobj=buffer, mode="w:gz", format=tarfile.PAX_FORMAT, pax_headers={"comment": commit}
    ) as archive:
        for name, text in files.items():
            entry = tarfile.TarInfo(f"hisob-{commit[:7]}/{name}")
            entry.size = len(text.encode())
            archive.addfile(entry, io.BytesIO(text.encode()))
    return buffer.getvalue()


FILES = {
    "README.md": "# Hisob\nIjara haqini hisoblaydigan dastur.",
    "src/hisob.py": "def rent(area: int) -> int:\n    return area * 90_000\n",
    "docs/qoida.md": "# Qoida\nHar oyning 5-sanasida hisoblanadi.",
}


async def test_a_repository(api: Api, web: Web) -> None:
    web.put("https://codeload.github.com/ali/hisob/tar.gz/HEAD", repository(FILES), "application/x-gzip")
    source = await link(api, "github.com/ali/hisob")
    assert (source["kind"], source["name"], source["files"]) == ("repository", "ali/hisob", 3)
    assert (source["version"], source["address"]) == ("a1" * 20, "https://github.com/ali/hisob")
    passages = (await read(api, source["id"]))["passages"]
    assert [(p["path"], p["line"], p["heading"]) for p in passages] == [
        ("README.md", 1, "Hisob"),
        ("src/hisob.py", 1, "rent"),
        ("docs/qoida.md", 1, "Qoida"),
    ]


async def test_a_folder_on_a_branch_with_a_slash(api: Api, web: Web) -> None:
    web.put("https://codeload.github.com/ali/hisob/tar.gz/yangi/2", repository(FILES), "application/x-gzip")
    source = await link(api, "https://github.com/ali/hisob/tree/yangi/2/docs")
    assert (source["files"], source["name"]) == (1, "ali/hisob/2/docs")
    assert [p["path"] for p in (await read(api, source["id"]))["passages"]] == ["docs/qoida.md"]
    assert (await link(api, "https://github.com/ali/yoq"))["reading"]["error"] == "page_missing"


async def test_one_file_of_a_repository(api: Api, web: Web) -> None:
    web.hosts["raw.githubusercontent.com"] = ["185.199.108.133"]
    code = "import math\n\n\ndef rent(area):\n    return area\n"
    web.put("https://raw.githubusercontent.com/ali/hisob/main/src/hisob.py", code, "text/plain")
    source = await link(api, "https://github.com/ali/hisob/blob/main/src/hisob.py#L4")
    assert (source["name"], source["kind"]) == ("hisob.py", "document")
    assert source["address"] == "https://github.com/ali/hisob/blob/main/src/hisob.py"
    assert [(p["line"], p["heading"]) for p in (await read(api, source["id"]))["passages"]] == [(1, "rent")]
