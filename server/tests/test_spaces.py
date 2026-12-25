"""The spatial workspace: arrangements come back exactly, and objects are what they say they are."""

import struct
from typing import Any

import httpx
import pytest

from argus import spaces
from argus.config import Settings

type Api = httpx.AsyncClient

CORE = {"kind": "core", "id": "core", "x": 400, "y": 200, "w": 400, "h": 400}
NOTE = {"kind": "note", "id": "n1", "x": 20, "y": 40, "w": 320, "h": 240, "text": "Xarid: non, sut"}
BODY = {
    "kind": "body", "id": "b1", "x": 900, "y": 40, "w": 340, "h": 380, "shape": "cone", "body_id": None,
    "yaw": 0.4, "pitch": -0.25, "roll": 0.0, "zoom": 1.35,
}  # fmt: skip


def arrangement(**values: Any) -> dict[str, Any]:
    return {"name": "Dars", "width": 1280, "height": 720, "items": [CORE, NOTE, BODY], **values}


def stl(triangles: int) -> bytes:
    return b"\0" * 80 + struct.pack("<I", triangles) + b"\1" * (50 * triangles)


async def test_an_arrangement_comes_back_exactly(api: Api) -> None:
    made = (await api.post("/api/layouts", json=arrangement())).json()
    assert {name: made[name] for name in arrangement()} == arrangement()
    moved = arrangement(name="Dars 2", items=[NOTE, {**CORE, "x": 0}])
    changed = (await api.put(f"/api/layouts/{made['id']}", json=moved)).json()
    assert (changed["name"], changed["items"], changed["created_at"]) == (
        "Dars 2",
        moved["items"],
        made["created_at"],
    )
    other = (await api.post("/api/layouts", json=arrangement(name="Ish", items=[]))).json()
    assert [one["name"] for one in (await api.get("/api/layouts")).json()] == ["Dars 2", "Ish"]
    assert (await api.delete(f"/api/layouts/{other['id']}")).status_code == 204
    assert (await api.delete(f"/api/layouts/{other['id']}")).status_code == 404
    assert (await api.put(f"/api/layouts/{other['id']}", json=moved)).status_code == 404


@pytest.mark.parametrize(
    "wrong",
    [
        {"name": "  "},
        {"items": [CORE, {**CORE, "id": "core2"}]},
        {"items": [NOTE, NOTE]},
        {"items": [{**NOTE, "kind": "camera"}]},
        {"items": [{**NOTE, "text": "x" * 20_001}]},
        {"items": [{**BODY, "zoom": 0}]},
        {"items": [{**CORE, "text": "a field that the core does not have"}]},
        {"width": 0},
    ],
)
async def test_what_is_no_arrangement(api: Api, wrong: dict[str, Any]) -> None:
    assert (await api.post("/api/layouts", json=arrangement(**wrong))).status_code == 422


async def test_there_are_not_too_many_of_them(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(spaces, "MOST_LAYOUTS", 1)
    monkeypatch.setattr(spaces, "MOST_BODIES", 1)
    for expected in (201, 409):
        assert (await api.post("/api/layouts", json=arrangement())).status_code == expected
        sent = await api.post("/api/bodies", content=stl(1), headers={"x-file-name": "a.stl"})
        assert sent.status_code == expected


def test_what_a_file_holds() -> None:
    assert spaces.kind_of(stl(3)[:512], len(stl(3))) == "stl"
    assert spaces.kind_of(stl(3)[:512], len(stl(3)) + 1) is None
    assert spaces.kind_of(b"solid kub\n facet normal 0 0 1\n", 400) == "stl"
    assert spaces.kind_of(b"# Blender\no Kub\nv 1.0 -1.0 0.5\nv 1 1 1\n", 400) == "obj"
    assert spaces.kind_of(b"glTF\x02\0\0\0", 400) == "glb"
    for other in (b"%PDF-1.7", b"solid ground is good\n", b"velocity 1 2", b"\x89PNG\r\n", b"<html>"):
        assert spaces.kind_of(other, 400) is None


async def test_the_users_own_objects(api: Api, settings: Settings) -> None:
    data = stl(2)
    headers = {"x-file-name": "..%2F..%2Fg%CA%BBildirak.stl"}
    sent = await api.post("/api/bodies", content=data, headers=headers)
    body = sent.json()
    assert (sent.status_code, body["name"], body["kind"], body["size"]) == (201, "gʻildirak.stl", "stl", len(data))
    assert (await api.get("/api/bodies")).json() == [body]
    assert (await api.get(f"/api/bodies/{body['id']}/file")).content == data
    # A backup has it too.
    made = (await api.post("/api/backups")).json()
    assert (settings.data_dir / "backups" / made["id"] / "bodies" / body["id"] / "body").read_bytes() == data
    assert (await api.delete(f"/api/bodies/{body['id']}")).status_code == 204
    assert not (settings.bodies / body["id"]).exists()
    for gone in (await api.get(f"/api/bodies/{body['id']}/file"), await api.delete(f"/api/bodies/{body['id']}")):
        assert gone.status_code == 404


async def test_something_else_is_not_kept(api: Api, settings: Settings) -> None:
    for name, data, code in (("model.stl", b"<html>hello</html>", "file_unsupported"), ("a.obj", b"", "file_empty")):
        refused = await api.post("/api/bodies", content=data, headers={"x-file-name": name})
        assert refused.json()["error"]["code"] == code
    assert (await api.get("/api/bodies")).json() == []
    assert not [path for path in settings.bodies.rglob("*") if path.is_file()]
