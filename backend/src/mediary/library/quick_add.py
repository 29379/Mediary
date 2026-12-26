"""QUICK-ADD (README §11): a new ENTRY in one step, then metadata and a COVER in the background.

`quick_add` creates the WORK, ENTRY and SESSION: a Backlog session (with an optional
PRIORITY), or a done one (finished or dropped today, so it lands in today's PERIOD, with both
ratings and a note). `complete_entry` is the background part: enrichment of that one WORK,
then a cover fetch from the IDs it now has.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from mediary.config import Settings
from mediary.covers.pipeline import CoverPipeline, cover_sources
from mediary.covers.service import entry_covers
from mediary.covers.storage import CoverStore
from mediary.imports.enrichment import enrich_work
from mediary.library import protection, service
from mediary.library.enums import DatePrecision, Medium, Status
from mediary.library.models import Entry, Work
from mediary.metadata.http import create_http_client
from mediary.metadata.registry import SOURCE_MEDIA, length_source, match_sources
from mediary.metadata.types import MetadataSource

type Progress = Callable[[float, str], None]

DONE_STATUSES = frozenset({Status.FINISHED, Status.DROPPED})
# The MEDIA QUICK-ADD supports: those with SOURCES to search and enrich from.
QUICK_ADD_MEDIA: frozenset[Medium] = SOURCE_MEDIA


@dataclass(frozen=True)
class Done:
    """A WORK already finished or dropped: rated (stars, 0.5-5) and noted at once."""

    status: Status = Status.FINISHED
    quality: float | None = None
    enjoyment: float | None = None
    note: str | None = None


def quick_add(db: Session, new: service.NewWork, done: Done | None, today: date) -> Entry:
    """Create the ENTRY. A done one is finished today, which places it in today's PERIOD."""
    if done is not None and done.status not in DONE_STATUSES:
        raise ValueError(f"a done entry is finished or dropped, not {done.status.value}")
    entry = service.create_entry(db, new)
    if done is not None:
        changes: dict[str, Any] = {
            "status": done.status,
            "finish_date": today,
            "finish_precision": DatePrecision.DAY,
        }
        if done.quality is not None:
            changes["quality"] = done.quality
        if done.enjoyment is not None:
            changes["enjoyment"] = done.enjoyment
        if done.note:
            changes["note"] = done.note
        service.update_session(db, entry.sessions[0], changes)
    return entry


def complete_entry(
    sessions: sessionmaker[Session],
    sources: list[MetadataSource],
    length_source: MetadataSource | None,
    pipeline: CoverPipeline,
    work_id: uuid.UUID,
    entry_id: uuid.UUID,
    progress: Progress | None = None,
    *,
    manual: bool = False,
    new: bool = False,
) -> dict[str, Any]:
    """Enrich the new WORK, then fetch its cover. The result holds both outcomes.

    `manual` is the entry page's Enrich / refresh (stage 29): every SOURCE is asked and
    its details replace the stored ones (`enrich_work(..., manual=True)`), and a cover is fetched
    only when the entry has none. `new` is the completion of an ENTRY that QUICK-ADD or an
    import has just created: its MEDIUM's protected default doesn't hold it back, only its own
    switch does (ADR-0027)."""
    with sessions() as db:
        # PROTECTED (stage 48): left alone
        if protection.entry_is_protected(db, entry_id, new=new):
            return {"enrichment": None, "cover": None, "protected": True}
    if progress is not None:
        progress(0.0, "metadata")
    report = enrich_work(sessions, sources, length_source, work_id, manual=manual, new=new)
    result: dict[str, Any] = {"enrichment": report.as_result(), "cover": None}
    if manual and _has_cover(sessions, entry_id):
        return result
    if progress is not None:
        progress(0.5, "cover")
    result["cover"] = pipeline.fetch(entry_id, new=new).as_dict()
    return result


def _has_cover(sessions: sessionmaker[Session], entry_id: uuid.UUID) -> bool:
    with sessions() as db:
        return any(c.current and not c.rejected for c in entry_covers(db, entry_id))


def run_complete_entry(
    sessions: sessionmaker[Session],
    settings: Settings,
    work_id: uuid.UUID,
    entry_id: uuid.UUID,
    progress: Progress | None = None,
    *,
    manual: bool = False,
    new: bool = False,
) -> dict[str, Any]:
    """`complete_entry` with the WORK's MEDIUM's real SOURCES and one HTTP client for both."""
    with sessions() as db:
        work = db.get(Work, work_id)
        medium = work.medium if work is not None else Medium.GAME
    with create_http_client(settings.data_dir) as http:
        pipeline = CoverPipeline(
            sessions,
            CoverStore.for_data_dir(settings.data_dir),
            http,
            cover_sources(http, settings.keys),
        )
        return complete_entry(
            sessions,
            match_sources(medium, http, settings.keys),
            length_source(medium, http),
            pipeline,
            work_id,
            entry_id,
            progress,
            manual=manual,
            new=new,
        )
