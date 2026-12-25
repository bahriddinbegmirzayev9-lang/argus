"""Backups, and everything in one file."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Path
from fastapi.responses import FileResponse, Response
from starlette.background import BackgroundTask

from ..export import export
from ..schemas import Backup, BackupOverview, BackupPolicy
from ..services import InServices
from .creator import IN_CREATOR_MODE

router = APIRouter()

type BackupId = Annotated[str, Path(pattern=r"^[0-9a-z-]{10,60}$")]


@router.get("/backups")
async def list_backups(services: InServices) -> BackupOverview:
    return await services.backups.overview()


@router.post("/backups", status_code=201)
async def make_backup(services: InServices) -> Backup:
    return await services.backups.make()


@router.put("/backups/policy")
async def change_backups(wanted: BackupPolicy, services: InServices) -> BackupPolicy:
    return await services.backups.set_policy(wanted)


@router.delete("/backups/{backup_id}", status_code=204)
async def delete_backup(backup_id: BackupId, services: InServices) -> None:
    await services.backups.delete(backup_id)


@router.post("/backups/{backup_id}/restore", status_code=204, dependencies=IN_CREATOR_MODE)
async def restore_backup(backup_id: BackupId, services: InServices) -> None:
    """Goes back to a backup. This changes the rules too, so it needs Creator Mode."""
    await services.restore(backup_id)


@router.get("/export", response_class=Response)
async def export_everything(services: InServices) -> Response:
    path = await export(services.database, services.files)
    return FileResponse(
        path,
        media_type="application/zip",
        filename=f"argus-{date.today().isoformat()}.zip",
        headers={"cache-control": "no-store"},
        background=BackgroundTask(path.unlink, missing_ok=True),
    )
