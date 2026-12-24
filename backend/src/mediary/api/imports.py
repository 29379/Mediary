import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, PositiveInt

from mediary.api.deps import Jobs
from mediary.covers.storage import CoverStore
from mediary.imports import (
    enrichment,
    filmweb,
    generic_csv,
    letterboxd,
    rym,
    saved_pages,
    side_dataset,
    spreadsheet,
    steam_owned,
)
from mediary.imports.spreadsheet.shopping import run_shopping_import
from mediary.jobs import JobContext
from mediary.library.enums import Medium
from mediary.metadata.registry import SOURCE_MEDIA
from mediary.security.paths import ImportPathError, checked_import_path, import_roots

router = APIRouter(prefix="/api/imports", tags=["imports"])


class SpreadsheetImport(BaseModel):
    path: str  # the .xlsx file on the PC running the server
    dry_run: bool = False
    covers: bool = False  # also import each row's picture as its COVER


class JobStarted(BaseModel):
    job_id: uuid.UUID


def _import_path(raw: str, request: Request, *, folder_ok: bool = False) -> Path:
    """The path an import may read: under one of `[imports] roots` (422 naming them; network
    paths refused before any filesystem call), and an existing file (or folder)."""
    try:
        path = checked_import_path(raw, import_roots(request.app.state.settings))
    except ImportPathError as error:
        raise HTTPException(422, str(error)) from None
    if folder_ok and not path.exists():
        raise HTTPException(422, f"no file or folder at {raw}")
    if not folder_ok and not path.is_file():
        raise HTTPException(422, f"no file at {raw}")
    return path


@router.post("/spreadsheet", status_code=status.HTTP_202_ACCEPTED)
def import_spreadsheet(body: SpreadsheetImport, request: Request, jobs: Jobs) -> JobStarted:
    """Start a spreadsheet import job. Its result is the ImportReport (poll /api/jobs/{id})."""
    path = _import_path(body.path, request)
    sessions = request.app.state.sessions
    store = CoverStore.for_data_dir(request.app.state.settings.data_dir) if body.covers else None

    def run(_: JobContext) -> dict[str, Any]:
        return spreadsheet.run_import(
            sessions, path, dry_run=body.dry_run, covers=store
        ).as_result()

    return JobStarted(job_id=jobs.submit("import:spreadsheet", run))


class ShoppingImport(BaseModel):
    path: str  # the .xlsx file with the "shoping spree" sheet, on the PC running the server
    dry_run: bool = False


@router.post("/shopping", status_code=status.HTTP_202_ACCEPTED)
def import_shopping(body: ShoppingImport, request: Request, jobs: Jobs) -> JobStarted:
    """Start a SHOPPING LIST import job (SHOPS, budgets, items, PRICE OFFERS); safe to re-run.
    Its result is the ImportReport, whose created / updated / skipped count offers."""
    path = _import_path(body.path, request)
    sessions = request.app.state.sessions

    def run(_: JobContext) -> dict[str, Any]:
        return run_shopping_import(sessions, path, dry_run=body.dry_run).as_result()

    return JobStarted(job_id=jobs.submit("import:shopping", run))


class Enrichment(BaseModel):
    medium: Medium = Medium.GAME  # the MEDIUM whose WORKS are enriched
    limit: PositiveInt | None = None  # at most this many WORKS (all unmatched ones if None)


@router.post("/enrichment", status_code=status.HTTP_202_ACCEPTED)
def enrich_works(body: Enrichment, request: Request, jobs: Jobs) -> JobStarted:
    """Match the MEDIUM's unmatched WORKS to its metadata sources (a job; its result is the
    ImportReport). Unsure matches go to IMPORT REVIEW; decisions made there are applied on the
    next run. 422 for a MEDIUM without sources yet."""
    if body.medium not in SOURCE_MEDIA:
        raise HTTPException(422, f"enriching {body.medium.value} is not supported yet")
    sessions = request.app.state.sessions
    settings = request.app.state.settings
    runner = enrichment.enrichment_runner(body.medium)

    def run(context: JobContext) -> dict[str, Any]:
        report = runner(sessions, settings, limit=body.limit, progress=context.report)
        return report.as_result()

    return JobStarted(job_id=jobs.submit("import:enrichment", run))


class SteamOwnedImport(BaseModel):
    dry_run: bool = False


@router.post("/steam", status_code=status.HTTP_202_ACCEPTED)
def import_steam_owned(body: SteamOwnedImport, request: Request, jobs: Jobs) -> JobStarted:
    """Import owned games and playtime from Steam (a job; its result is the ImportReport).
    Needs `[keys] steam` and `[accounts] steam_id`; the job fails with the reason otherwise.
    Unknown games become Backlog entries, flagged in IMPORT REVIEW."""
    sessions = request.app.state.sessions
    settings = request.app.state.settings

    def run(context: JobContext) -> dict[str, Any]:
        report = steam_owned.run_steam_import(
            sessions, settings, dry_run=body.dry_run, progress=context.report
        )
        return report.as_result()

    return JobStarted(job_id=jobs.submit("import:steam", run))


class SideDatasetFileImport(BaseModel):
    path: str  # the boss .xlsx (sheets "FS Bosses - Database" + "Słownik") or a CSV of items
    dry_run: bool = False


@router.post("/side-dataset", status_code=status.HTTP_202_ACCEPTED)
def import_side_dataset(body: SideDatasetFileImport, request: Request, jobs: Jobs) -> JobStarted:
    """Import the boss SIDE DATASET (a job). Its result is a `SideDatasetImport`: the report,
    plus, on a re-import, the changes to confirm via `/api/side-datasets/{id}/import-changes`."""
    path = _import_path(body.path, request)
    sessions = request.app.state.sessions

    def run(_: JobContext) -> dict[str, Any]:
        result = side_dataset.run_import(sessions, path, dry_run=body.dry_run)
        return result.model_dump(mode="json")

    return JobStarted(job_id=jobs.submit("import:side-dataset", run))


class SavedPagesImport(BaseModel):
    site: Literal["glitchwave", "metacritic", "hltb"]
    path: str  # a saved page, or a folder of them, on the PC running the server
    dry_run: bool = False


@router.post("/saved-pages", status_code=status.HTTP_202_ACCEPTED)
def import_saved_pages(body: SavedPagesImport, request: Request, jobs: Jobs) -> JobStarted:
    """Import scores from saved Glitchwave / Metacritic / HLTB pages (a job; its result is the
    ImportReport). Unsure matches and rating conflicts go to IMPORT REVIEW."""
    path = _import_path(body.path, request, folder_ok=True)
    sessions = request.app.state.sessions

    def run(_: JobContext) -> dict[str, Any]:
        report = saved_pages.run_saved_pages_import(sessions, body.site, path, dry_run=body.dry_run)
        return report.as_result()

    return JobStarted(job_id=jobs.submit(f"import:{body.site}", run))


class FilmImport(BaseModel):
    path: str  # the export file on the PC running the server
    dry_run: bool = False


@router.post("/letterboxd", status_code=status.HTTP_202_ACCEPTED)
def import_letterboxd(body: FilmImport, request: Request, jobs: Jobs) -> JobStarted:
    """Import the Letterboxd export ZIP (or its unpacked folder) into the films (a job; its
    result is the ImportReport). New films then get TMDB metadata and a poster; unsure
    matches and rating conflicts go to IMPORT REVIEW."""
    path = _import_path(body.path, request, folder_ok=True)
    sessions = request.app.state.sessions
    settings = request.app.state.settings

    def run(context: JobContext) -> dict[str, Any]:
        report = letterboxd.run_letterboxd_import(
            sessions, settings, path, dry_run=body.dry_run, progress=context.report
        )
        return report.as_result()

    return JobStarted(job_id=jobs.submit("import:letterboxd", run))


@router.post("/filmweb", status_code=status.HTTP_202_ACCEPTED)
def import_filmweb(body: FilmImport, request: Request, jobs: Jobs) -> JobStarted:
    """Import a CSV made with `filmweb-export` into the films and TV shows (rows whose
    `title_type` is a TV show become TV; a job, its result is the ImportReport). New works then
    get TMDB / TVmaze metadata and a poster; unsure matches and rating conflicts go to IMPORT
    REVIEW."""
    path = _import_path(body.path, request)
    sessions = request.app.state.sessions
    settings = request.app.state.settings

    def run(context: JobContext) -> dict[str, Any]:
        report = filmweb.run_filmweb_import(
            sessions, settings, path, dry_run=body.dry_run, progress=context.report
        )
        return report.as_result()

    return JobStarted(job_id=jobs.submit("import:filmweb", run))


@router.post("/rym", status_code=status.HTTP_202_ACCEPTED)
def import_rym(body: FilmImport, request: Request, jobs: Jobs) -> JobStarted:
    """Import RateYourMusic's `/musicexport` CSV into the albums (a job; its result is the
    ImportReport). New albums then get MusicBrainz metadata and a cover; unsure matches and
    rating conflicts go to IMPORT REVIEW."""
    path = _import_path(body.path, request)
    sessions = request.app.state.sessions
    settings = request.app.state.settings

    def run(context: JobContext) -> dict[str, Any]:
        report = rym.run_rym_import(
            sessions, settings, path, dry_run=body.dry_run, progress=context.report
        )
        return report.as_result()

    return JobStarted(job_id=jobs.submit("import:rym", run))


class CsvImport(BaseModel):
    path: str  # the CSV on the PC running the server (docs/generic_csv.md)
    file_id: str  # the stable name its rows are keyed under, e.g. "goodreads"
    scale: str | None = None  # the file's rating scale ("1-10"); default generic_csv.toml's
    dry_run: bool = False


@router.post("/csv", status_code=status.HTTP_202_ACCEPTED)
def import_generic_csv(body: CsvImport, request: Request, jobs: Jobs) -> JobStarted:
    """Import a file in the generic CSV template, any MEDIUM (a job; its result is the
    ImportReport). Invalid rows are listed with their row numbers; new entries then get
    metadata and a cover where their MEDIUM has SOURCES; unsure matches and rating conflicts
    go to IMPORT REVIEW. 422 for a bad file id or scale."""
    try:
        generic_csv.check_file_id(body.file_id)
        generic_csv.parse_scale(body.scale or generic_csv.load_generic_csv_settings().default_scale)
    except generic_csv.GenericCsvError as error:
        raise HTTPException(422, str(error)) from None
    path = _import_path(body.path, request)
    sessions = request.app.state.sessions
    settings = request.app.state.settings

    def run(context: JobContext) -> dict[str, Any]:
        report = generic_csv.run_csv_import(
            sessions,
            settings,
            path,
            file_id=body.file_id,
            scale=body.scale,
            dry_run=body.dry_run,
            progress=context.report,
        )
        return report.as_result()

    return JobStarted(job_id=jobs.submit("import:csv", run))
