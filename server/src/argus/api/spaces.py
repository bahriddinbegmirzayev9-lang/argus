"""The spatial workspace: its arrangements, and the user's own three-dimensional objects."""

from urllib.parse import unquote

from fastapi import APIRouter, Header, Request
from fastapi.responses import FileResponse, Response

from .. import spaces
from ..schemas import Body, Layout, LayoutText
from ..services import InServices
from .conversations import InPath
from .files import UPLOAD

router = APIRouter()


@router.get("/layouts")
async def list_layouts(services: InServices) -> list[Layout]:
    return await services.database.run(spaces.layouts)


@router.post("/layouts", status_code=201)
async def add_layout(text: LayoutText, services: InServices) -> Layout:
    return await services.database.run(lambda db: spaces.add_layout(db, text))


@router.put("/layouts/{layout_id}")
async def change_layout(layout_id: InPath, text: LayoutText, services: InServices) -> Layout:
    return await services.database.run(lambda db: spaces.change_layout(db, layout_id, text))


@router.delete("/layouts/{layout_id}", status_code=204)
async def remove_layout(layout_id: InPath, services: InServices) -> None:
    await services.database.run(lambda db: spaces.remove_layout(db, layout_id))


@router.get("/bodies")
async def list_bodies(services: InServices) -> list[Body]:
    return await services.bodies.all()


@router.post("/bodies", status_code=201, openapi_extra=UPLOAD)
async def add_body(request: Request, services: InServices, x_file_name: str = Header(max_length=2000)) -> Body:
    """The body is the file itself: STL, OBJ or GLB. Its name is percent-encoded in a header."""
    return await services.bodies.add(unquote(x_file_name), request.stream())


@router.get("/bodies/{body_id}/file", response_class=Response)
async def get_body_file(body_id: InPath, services: InServices) -> Response:
    headers = {"cache-control": "private, max-age=31536000, immutable"}
    return FileResponse(await services.bodies.path(body_id), media_type="application/octet-stream", headers=headers)


@router.delete("/bodies/{body_id}", status_code=204)
async def remove_body(body_id: InPath, services: InServices) -> None:
    await services.bodies.remove(body_id)
