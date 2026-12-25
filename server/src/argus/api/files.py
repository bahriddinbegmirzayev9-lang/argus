"""Attached files."""

from urllib.parse import unquote

from fastapi import APIRouter, Header, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response

from ..errors import AppError, ErrorCode
from ..files.store import LARGEST
from ..schemas import Attachment
from ..services import InServices
from .conversations import InPath

router = APIRouter()

UPLOAD = {"requestBody": {"content": {"application/octet-stream": {}}, "required": True}}


async def receive(request: Request) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > LARGEST:
            raise AppError(413, ErrorCode.FILE_TOO_LARGE)
    return bytes(data)


@router.post("/files", status_code=201, openapi_extra=UPLOAD)
async def add_file(request: Request, services: InServices, x_file_name: str = Header(max_length=2000)) -> Attachment:
    """The body is the file itself. Its name is percent-encoded in a header."""
    return await services.files.add(unquote(x_file_name), await receive(request))


@router.get("/files/{file_id}", response_class=Response)
async def get_file(file_id: InPath, services: InServices) -> Response:
    """The picture, or the text of a document exactly as models read it."""
    [info] = await services.database.run(lambda db: services.files.info(db, [file_id]))
    headers = {"cache-control": "private, max-age=31536000, immutable"}
    if info.kind == "image":
        path, media_type = services.files.image_path(file_id)
        return FileResponse(path, media_type=media_type, headers=headers)
    texts = await services.database.run(lambda db: services.files.texts(db, [file_id]))
    return PlainTextResponse(texts.get(file_id, ""), headers=headers)


@router.delete("/files/{file_id}", status_code=204)
async def remove_file(file_id: InPath, services: InServices) -> None:
    await services.files.remove_unsent(file_id)
