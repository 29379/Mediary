import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel

from mediary.api.deps import Jobs
from mediary.imports import spreadsheet
from mediary.jobs import JobContext

router = APIRouter(prefix="/api/imports", tags=["imports"])


class SpreadsheetImport(BaseModel):
    path: str  # the .xlsx file on the PC running the server
    dry_run: bool = False


class JobStarted(BaseModel):
    job_id: uuid.UUID


@router.post("/spreadsheet", status_code=status.HTTP_202_ACCEPTED)
def import_spreadsheet(body: SpreadsheetImport, request: Request, jobs: Jobs) -> JobStarted:
    """Start a spreadsheet import job. Its result is the ImportReport (poll /api/jobs/{id})."""
    path = Path(body.path)
    if not path.is_file():
        raise HTTPException(422, f"no file at {body.path}")
    sessions = request.app.state.sessions

    def run(_: JobContext) -> dict[str, Any]:
        return spreadsheet.run_import(sessions, path, dry_run=body.dry_run).as_result()

    return JobStarted(job_id=jobs.submit("import:spreadsheet", run))
