"""The files with which the page finds hands and faces in the camera's pictures. The pictures stay in the page."""

from fastapi import APIRouter
from fastapi.responses import FileResponse, Response

from ..errors import AppError, ErrorCode
from ..hands import CameraModel, Part
from ..schemas import HandModel
from ..services import InServices, Services


def _routes(part: Part) -> APIRouter:
    routes = APIRouter(prefix=f"/{part}s/model")

    def model(services: Services) -> CameraModel:
        return services.hands if part == "hand" else services.faces

    @routes.get("")
    async def get_model(services: InServices) -> HandModel:
        return model(services).look()

    @routes.post("")
    async def install_model(services: InServices) -> HandModel:
        """Fetches the file from the internet, a few megabytes. Answers when it is there."""
        return await model(services).install()

    @routes.delete("")
    async def remove_model(services: InServices) -> HandModel:
        return model(services).remove()

    @routes.get("/file", response_class=Response)
    async def get_model_file(services: InServices) -> Response:
        if not model(services).look().installed:
            raise AppError(404, ErrorCode.NOT_FOUND)
        headers = {"cache-control": "private, no-cache"}
        return FileResponse(model(services).path, media_type="application/octet-stream", headers=headers)

    return routes


router = APIRouter()
router.include_router(_routes("hand"))
router.include_router(_routes("face"))
