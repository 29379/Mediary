"""Design tree A5: data from a SOURCE whose terms cap how long it may be kept (TMDB: 6 months)
is refreshed in the background when its entry page is opened after that time.

`refresh_days` in metadata_sources.toml names those SOURCES. Enrichment stores the day the
data was fetched in WORK.details (`fetched_on_key`); a WORK with an ID from such a SOURCE and
no day, or an older one, is stale. The refresh re-reads the SOURCE's details (its HTTP cache
expires at the same age, so the request goes out) and overwrites the detail keys it gives;
titles, dates and LENGTH are only filled when empty, since the user may have edited them, and
locked fields (`mediary.library.locks`) are never changed.
"""

import uuid
from collections.abc import Collection, Mapping, Sequence
from datetime import date
from typing import Any

from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.config import Settings
from mediary.imports.matching import MatchSettings, load_match_settings
from mediary.imports.report import ImportReport
from mediary.library import locks, protection
from mediary.library.media import load_media_settings
from mediary.library.models import Work
from mediary.metadata.http import create_http_client
from mediary.metadata.registry import match_sources
from mediary.metadata.settings import load_metadata_settings
from mediary.metadata.types import MetadataSource, SourceError, WorkCandidate, fetched_on_key
from mediary.sorting.score import length_from_hours

IMPORTER = "refresh"


def stale_sources(
    ids: Collection[str],
    details: Mapping[str, Any],
    today: date,
    refresh_days: Mapping[str, int] | None = None,
) -> list[str]:
    """The SOURCES (of `ids`) whose data in `details` is older than their `refresh_days`."""
    limits = load_metadata_settings().refresh_days if refresh_days is None else refresh_days
    stale: list[str] = []
    for source, days in limits.items():
        if source not in ids:
            continue
        try:
            fetched = date.fromisoformat(str(details.get(fetched_on_key(source))))
        except ValueError:
            fetched = None
        if fetched is None or (today - fetched).days >= days:
            stale.append(source)
    return stale


def refresh_work(
    sessions: sessionmaker[Session],
    sources: Sequence[MetadataSource],
    work_id: uuid.UUID,
    *,
    settings: MatchSettings | None = None,
) -> ImportReport:
    """Re-read every given SOURCE the WORK has an ID for and store what it says."""
    settings = settings or load_match_settings()
    report = ImportReport(importer=IMPORTER, read=1)
    with sessions() as db:
        row = db.get(Work, work_id, options=[selectinload(Work.external_ids)])
        ids = {e.source: e.value for e in row.external_ids} if row else {}
    found: list[WorkCandidate] = []
    for source in sources:
        if source.disabled_reason:
            report.warn(f"{source.name} skipped: {source.disabled_reason}")
        elif source.name in ids:
            try:
                candidate = source.details(ids[source.name])
            except SourceError as error:
                report.warn(str(error))
                continue
            if candidate is not None:
                found.append(candidate)
    if not found:
        report.skipped = 1
        return report
    with sessions.begin() as db:
        work = db.get(Work, work_id)
        if work is None:  # deleted while the job ran
            report.skipped = 1
            return report
        if protection.work_is_protected(db, work_id):  # PROTECTED (stage 48): left alone
            report.count(protection.SKIPPED)
            report.skipped = 1
            return report
        _apply(work, found, settings, report.count)
    report.updated = 1
    return report


def _apply(
    work: Work,
    found: Sequence[WorkCandidate],
    settings: MatchSettings,
    kept: locks.Kept | None = None,
) -> None:
    """Store what the SOURCES said; locked fields keep the user's value."""
    details = dict(work.details)
    fetched_creators = None  # for creators the user edited (kept, only their fetched value)
    for key in settings.detail_keys:
        value = next((c.details[key] for c in found if c.details.get(key)), None)
        if value is not None and locks.is_creator_locked(work, key):
            fetched_creators = value
        elif value is not None:
            details[key] = value
    work.details = details
    if fetched_creators is not None:
        locks.write(work, locks.CREATORS, fetched_creators, kept)
    polish = next((c.polish_title for c in found if c.polish_title), None)
    if work.polish_title is None and polish is not None:
        locks.write(work, "polish_title", polish, kept)
    hours = next((c.length_hours for c in found if c.length_hours), None)
    if work.length is None and hours:
        length = length_from_hours(hours, load_media_settings()[work.medium])
        locks.write(work, "length", length, kept)


def run_refresh(
    sessions: sessionmaker[Session], settings: Settings, work_id: uuid.UUID, names: Collection[str]
) -> dict[str, Any]:
    """`refresh_work` with the real clients of the WORK's MEDIUM, only those named."""
    with sessions() as db:
        work = db.get(Work, work_id)
        medium = work.medium if work else None
    if medium is None:
        return ImportReport(importer=IMPORTER, skipped=1).as_result()
    with create_http_client(settings.data_dir) as http:
        sources = [s for s in match_sources(medium, http, settings.keys) if s.name in names]
        return refresh_work(sessions, sources, work_id).as_result()
