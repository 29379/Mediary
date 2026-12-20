"""SOURCE search across a MEDIUM's SOURCES (QUICK-ADD, IMPORT REVIEW manual search)."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from mediary.api.deps import Db
from mediary.library.enums import DatePrecision, Medium
from mediary.library.media import load_media_settings
from mediary.library.service import entries_by_external_id
from mediary.metadata import search
from mediary.metadata.http import create_http_client

router = APIRouter(prefix="/api/search", tags=["quick-add"])

SEARCH_LIMIT = 5  # hits asked from each SOURCE


class SearchHitOut(BaseModel):
    """One WORK, merged from every SOURCE that found it. `source` + `source_id` is the
    leading hit (send the whole hit as an IMPORT REVIEW `candidate`)."""

    source: str
    source_id: str
    sources: list[str]
    title: str
    polish_title: str | None
    year: int | None
    release_date: date | None
    release_precision: DatePrecision
    external_ids: dict[str, str]
    cover_url: str | None
    kind: str | None
    creators: list[str]  # film directors, game developers (`creator_detail`, media.toml)
    entry_id: uuid.UUID | None  # the ENTRY already holding one of these IDs


class SearchOut(BaseModel):
    hits: list[SearchHitOut]
    warnings: list[str]  # SOURCES that were skipped or failed


@router.get("")
def search_works(
    medium: Medium,
    q: Annotated[str, Query(min_length=2, max_length=200)],
    request: Request,
    db: Db,
) -> SearchOut:
    """Search the MEDIUM's SOURCES and merge hits that share an external ID."""
    make_sources = search.SEARCH_SOURCES.get(medium)
    if make_sources is None:
        raise HTTPException(422, f"searching {medium.value} sources is not supported yet")
    settings = request.app.state.settings
    with create_http_client(settings.data_dir) as http:
        result = search.search_sources(
            make_sources(http, settings.keys),
            q.strip(),
            SEARCH_LIMIT,
            load_media_settings()[medium].creator_detail,
        )
    owners = entries_by_external_id(
        db, [pair for hit in result.hits for pair in hit.external_ids.items()]
    )
    hits = [
        SearchHitOut(
            source=hit.source,
            source_id=hit.source_id,
            sources=list(hit.sources),
            title=hit.title,
            polish_title=hit.polish_title,
            year=hit.year,
            release_date=hit.release_date,
            release_precision=hit.release_precision,
            external_ids=hit.external_ids,
            cover_url=hit.cover_url,
            kind=hit.kind,
            creators=list(hit.creators),
            entry_id=next(
                (owners[pair] for pair in hit.external_ids.items() if pair in owners), None
            ),
        )
        for hit in result.hits
    ]
    return SearchOut(hits=hits, warnings=result.warnings)
