"""DELETED ENTRIES (stage 48, ADR-0023; thin, logic in mediary.library.deletions): the
"Deleted by you" list in Settings, and Restore, which lets the next import bring one back."""

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict

from mediary.api.deps import Db
from mediary.library import deletions
from mediary.library.enums import Medium

router = APIRouter(prefix="/api/deleted-entries", tags=["deleted entries"])


class DeletedEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    medium: Medium
    title: str
    year: int | None
    keys: list[str]  # what importers knew it by: link:<importer>:<key>, id:<source>:<value>
    deleted_at: datetime


@router.get("")
def list_deleted(db: Db) -> list[DeletedEntryOut]:
    """Every ENTRY the owner deleted, newest first."""
    return [DeletedEntryOut.model_validate(row) for row in deletions.list_deleted(db)]


@router.post("/{record_id}/restore", status_code=204, responses={404: {"description": "not found"}})
def restore_deleted(record_id: uuid.UUID, db: Db) -> Response:
    """Forget the deletion: the next run of its importer may create the ENTRY again."""
    if not deletions.restore(db, record_id):
        raise HTTPException(404, "no such deleted entry")
    return Response(status_code=204)
