"""Backups and the FULL EXPORT: make one now, list them, download an export."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import Engine

from mediary.config import Settings
from mediary.export import (
    BackupCorruptError,
    StoredFile,
    backup_database,
    find_export,
    list_backups,
    list_exports,
    write_full_export,
)

router = APIRouter(prefix="/api", tags=["export"])


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


@router.get("/backups")
def get_backups(request: Request) -> list[StoredFile]:
    """Database snapshots in data/backups/, newest first."""
    return list_backups(_settings(request).data_dir)


@router.post("/backups")
def back_up_now(request: Request) -> StoredFile:
    """Snapshot the database now (the oldest snapshots beyond `backups.keep` are deleted).
    500 when the snapshot fails its integrity check (it is kept as `*.corrupt.db`)."""
    settings = _settings(request)
    try:
        stored = backup_database(settings.data_dir, settings.backups.keep)
    except BackupCorruptError as error:
        raise HTTPException(500, str(error)) from None
    if stored is None:
        raise HTTPException(404, "there is no database to back up")
    return stored


@router.get("/exports")
def get_exports(request: Request) -> list[StoredFile]:
    """FULL EXPORT archives in data/exports/, newest first."""
    return list_exports(_settings(request).data_dir)


@router.post("/exports")
def export_now(request: Request) -> StoredFile:
    """Write a FULL EXPORT: every table incl. Private fields, as JSON + a CSV per table."""
    engine: Engine = request.app.state.engine
    settings = _settings(request)
    return write_full_export(engine, settings.data_dir, settings.exports.keep)


@router.get("/exports/{name}", response_class=FileResponse)
def download_export(request: Request, name: str) -> FileResponse:
    path = find_export(_settings(request).data_dir, name)
    if path is None:
        raise HTTPException(404, "no such export")
    return FileResponse(path, media_type="application/zip", filename=path.name)
