import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, PositiveInt

from mediary.api.deps import Jobs
from mediary.covers.storage import CoverStore
from mediary.imports import enrichment, spreadsheet
from mediary.jobs import JobContext

router = APIRouter(prefix="/api/imports", tags=["imports"])


class SpreadsheetImport(BaseModel):
    path: str  # the .xlsx file on the PC running the server
    dry_run: bool = False
    covers: bool = False  # also import each row's picture as its COVER


class JobStarted(BaseModel):
    job_id: uuid.UUID


@router.post("/spreadsheet", status_code=status.HTTP_202_ACCEPTED)
def import_spreadsheet(body: SpreadsheetImport, request: Request, jobs: Jobs) -> JobStarted:
    """Start a spreadsheet import job. Its result is the ImportReport (poll /api/jobs/{id})."""
    path = Path(body.path)
    if not path.is_file():
        raise HTTPException(422, f"no file at {body.path}")
    sessions = request.app.state.sessions
    store = CoverStore.for_data_dir(request.app.state.settings.data_dir) if body.covers else None

    def run(_: JobContext) -> dict[str, Any]:
        return spreadsheet.run_import(
            sessions, path, dry_run=body.dry_run, covers=store
        ).as_result()

    return JobStarted(job_id=jobs.submit("import:spreadsheet", run))


class Enrichment(BaseModel):
    limit: PositiveInt | None = None  # at most this many WORKS (all unmatched ones if None)


@router.post("/enrichment", status_code=status.HTTP_202_ACCEPTED)
def enrich_games(body: Enrichment, request: Request, jobs: Jobs) -> JobStarted:
    """Match unmatched game WORKS to metadata sources (a job; its result is the ImportReport).
    Unsure matches go to IMPORT REVIEW; decisions made there are applied on the next run."""
    sessions = request.app.state.sessions
    settings = request.app.state.settings

    def run(context: JobContext) -> dict[str, Any]:
        report = enrichment.run_game_enrichment(
            sessions, settings, limit=body.limit, progress=context.report
        )
        return report.as_result()

    return JobStarted(job_id=jobs.submit("import:enrichment", run))
