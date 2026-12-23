"""A friend's library as dashboard facts (stage 42): the preset widgets' pure queries
(`mediary.dashboards.queries`) run on it unchanged. Fixed number of queries per call."""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.covers.service import derivative_url
from mediary.dashboards.facts import EntryFact, Facts, FavouriteFact, PeriodFact, SessionFact
from mediary.friends.models import (
    FriendEntryRow,
    FriendHofRow,
    FriendPeriodRow,
    FriendSessionRow,
    FriendWorkRow,
)
from mediary.library.enums import DatePrecision, Medium
from mediary.library.listing import CoverUrls, title_tile_url
from mediary.library.media import load_media_settings
from mediary.preferences.service import display_title, load_preferences
from mediary.sorting.score import estimated_hours


def friend_cover(work: FriendWorkRow, title: str, year: int | None) -> CoverUrls:
    if work.cover_key is not None:
        return CoverUrls(
            derivative_url("thumb", work.cover_key), derivative_url("tile", work.cover_key), False
        )
    return CoverUrls(
        title_tile_url(title, year, work.medium, "thumb"),
        title_tile_url(title, year, work.medium, "tile"),
        True,
    )


def release_year(work: FriendWorkRow) -> int | None:
    known = work.release_date is not None and work.release_precision != DatePrecision.UNKNOWN
    return work.release_date.year if known and work.release_date else None


def load_friend_facts(db: Session, friend_id: uuid.UUID, medium: Medium) -> Facts:
    preferences = load_preferences(db)
    settings = load_media_settings()[medium]
    periods = sorted(
        db.scalars(select(FriendPeriodRow).where(FriendPeriodRow.friend_id == friend_id)),
        key=lambda p: (p.start_date is not None, p.start_date or date.min, p.name),
    )
    period_ids = {p.name: p.id for p in periods}
    pairs = db.execute(
        select(FriendEntryRow, FriendWorkRow)
        .join(FriendWorkRow, FriendWorkRow.id == FriendEntryRow.work_id)
        .where(FriendEntryRow.friend_id == friend_id, FriendWorkRow.medium == medium)
    ).all()
    entry_ids = [entry.id for entry, _ in pairs]
    by_entry: dict[uuid.UUID, list[FriendSessionRow]] = {}
    for s in db.scalars(select(FriendSessionRow).where(FriendSessionRow.entry_id.in_(entry_ids))):
        by_entry.setdefault(s.entry_id, []).append(s)
    entries: list[EntryFact] = []
    for entry, work in pairs:
        sessions = sorted(by_entry.get(entry.id, []), key=lambda s: s.sequence)
        if not sessions:
            continue
        title = display_title(work.original_title, work.polish_title, preferences)
        year = release_year(work)
        entries.append(
            EntryFact(
                id=entry.id,
                title=title,
                release_year=year,
                length_hours=estimated_hours(work.length, settings),
                cover=friend_cover(work, title, year),
                sessions=tuple(
                    SessionFact(
                        id=s.id,
                        sequence=s.sequence,
                        status=s.status,
                        period_id=period_ids.get(s.period) if s.period else None,
                        quality=s.quality,
                        enjoyment=s.enjoyment,
                        unsplit=s.unsplit,
                        finish_date=s.finish_date,
                        progress_hours=None,  # PROGRESS is never shared
                    )
                    for s in sessions
                ),
            )
        )
    hof = list(
        db.scalars(
            select(FriendHofRow).where(
                FriendHofRow.friend_id == friend_id, FriendHofRow.medium == medium
            )
        )
    )
    session_entry = {s.id: e for e, rows in by_entry.items() for s in rows}
    rank = {p.id: i for i, p in enumerate(periods)}
    favourites = sorted(
        (
            FavouriteFact(
                period_ids[h.period], h.session_id, session_entry[h.session_id], h.position
            )
            for h in hof
            if h.kind == "period_favourite"
            and h.session_id in session_entry
            and h.period in period_ids
        ),
        key=lambda f: (rank.get(f.period_id, len(rank)), f.position),
    )
    return Facts(
        medium=medium,
        periods=tuple(PeriodFact(p.id, p.name, p.start_date, p.end_date) for p in periods),
        entries=tuple(entries),
        all_time={h.entry_id: h.position for h in hof if h.kind == "all_time" and h.entry_id},
        favourites=tuple(favourites),
    )
