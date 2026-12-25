"""Walks through every address of the server, so that a new one cannot forget the rules that hold for all of them."""

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from argus.app import create_app
from argus.config import Settings
from tests.conftest import Api

#: They look at what is asked themselves: only what loosens a rule needs the creator.
DECIDE_THEMSELVES = {
    ("get", "/api/creator"),
    ("post", "/api/creator/off"),
    ("put", "/api/permissions"),
    ("post", "/api/folders"),
    ("patch", "/api/folders"),
}


@pytest.fixture(autouse=True)
def nothing_outside(monkeypatch: pytest.MonkeyPatch) -> None:
    async def resolve(*_: object) -> list[str]:
        raise OSError("No test asks the internet.")

    monkeypatch.setattr("argus.links.fetch.resolve", resolve)


@pytest.fixture
def document(settings: Settings) -> dict[str, Any]:
    return create_app(settings).openapi()


def routes(document: dict[str, Any]) -> Iterator[tuple[str, str, dict[str, Any]]]:
    for path, item in document["paths"].items():
        for method, about in item.items():
            yield method, path, about


def example(schema: dict[str, Any], document: dict[str, Any], deep: int = 0) -> Any:
    """The smallest thing that a schema allows."""
    if name := schema.get("$ref"):
        return example(document["components"]["schemas"][name.rsplit("/", 1)[1]], document, deep + 1)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    for several in ("anyOf", "oneOf", "allOf"):
        if several in schema:
            return example(schema[several][0], document, deep + 1)
    match schema.get("type"):
        case "object":
            given = schema.get("properties", {})
            return {name: example(given[name], document, deep + 1) for name in schema.get("required", [])}
        case "array":
            return [example(schema["items"], document, deep + 1)] * schema.get("minItems", 0)
        case "string":
            return "x" * max(1, schema.get("minLength", 1))
        case "integer" | "number":
            return schema.get("minimum", 1)
        case "boolean":
            return False
    return None


def asked(
    method: str, path: str, about: dict[str, Any], document: dict[str, Any], name_of_all: str | None = None
) -> httpx.Request:
    names = {one["name"]: example(one["schema"], document) for one in about.get("parameters", [])}
    for name in names:
        path = path.replace(f"{{{name}}}", name_of_all or str(names[name]))
    query = {
        one["name"]: names[one["name"]]
        for one in about.get("parameters", [])
        if one["in"] == "query" and one["required"]
    }
    content = about.get("requestBody", {}).get("content", {})
    body = next(iter(content.items()), None)
    headers = {"x-argus": "1", "x-file-name": "a.txt"}
    if body is None:
        return httpx.Request(method, f"http://127.0.0.1:8765{path}", params=query, headers=headers)
    kind, inside = body
    data = json.dumps(example(inside["schema"], document)).encode() if "json" in kind else b"some text"
    headers["content-type"] = kind
    return httpx.Request(method, f"http://127.0.0.1:8765{path}", params=query, headers=headers, content=data)


async def test_nothing_changes_for_another_page(api: Api, document: dict[str, Any]) -> None:
    del api.headers["x-argus"]
    open_ones = []
    for method, path, about in routes(document):
        request = asked(method, path, about, document)
        del request.headers["x-argus"]
        if method != "get" and (await api.send(request)).status_code != 403:
            open_ones.append((method, path))
    assert open_ones == []


async def test_what_is_the_creators_needs_the_creator(api: Api, document: dict[str, Any]) -> None:
    others = {}
    for method, path, about in routes(document):
        marked = any(one["name"] == "x-argus-creator" for one in about.get("parameters", []))
        if not marked or (method, path) in DECIDE_THEMSELVES:
            continue
        answer = await api.send(asked(method, path, about, document))
        if answer.status_code != 403 or answer.json()["error"]["code"] != "creator_only":
            others[f"{method} {path}"] = (answer.status_code, answer.text[:200])
    assert others == {}


async def test_nothing_falls_over(api: Api, settings: Settings, document: dict[str, Any]) -> None:
    """Whatever does not exist, or makes little sense, is answered properly."""
    settings.roots[0].mkdir(parents=True, exist_ok=True)
    # As the browser would see it: with an answer, whatever has happened behind it.
    api._transport.raise_app_exceptions = False  # type: ignore[attr-defined]
    broken = {}
    for method, path, about in routes(document):
        answer = await api.send(asked(method, path, about, document))
        if answer.status_code == 500 or (answer.status_code >= 400 and "code" not in answer.json()["error"]):
            broken[f"{method} {path}"] = (answer.status_code, answer.text[:200])
    assert broken == {}


@pytest.mark.parametrize("odd", ["..%2F..%2F.env", "%2e%2e", "%00", "a" * 300, "%27%3B%20DROP%20TABLE%20files%3B--"])
async def test_odd_names_lead_nowhere(api: Api, settings: Settings, document: dict[str, Any], odd: str) -> None:
    settings.env_file.write_text("DEEPSEEK_API_KEY=not-a-real-one")
    api._transport.raise_app_exceptions = False  # type: ignore[attr-defined]
    wrong = {}
    for method, path, about in routes(document):
        if "{" not in path:
            continue
        answer = await api.send(asked(method, path, about, document, odd))
        refused = 400 <= answer.status_code < 500 or '"no_desktop"' in answer.text
        if not refused or "not-a-real-one" in answer.text:
            wrong[f"{method} {path}"] = (answer.status_code, answer.text[:200])
    assert wrong == {}
