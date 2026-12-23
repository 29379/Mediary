"""One MEDIUM's library as plain, frozen facts for the dashboard queries.

`load_facts` runs a fixed number of queries whatever the library size (no N+1): preferences,
periods, entries with their work and sessions, current covers, and the HALL OF FAME lists.
Everything after it (`queries`, `year_in_review`) is pure.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import cached_property

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from mediary.covers.models import Cover
from mediary.covers.service import derivative_url
from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.library.enums import DatePrecision, Medium, Status
from mediary.library.listing import CoverUrls, title_tile_url
from mediary.library.media import load_media_settings
from mediary.library.models import Copy, Entry, EntrySession, Period, Work
from mediary.library.service import period_order
from mediary.preferences.service import display_title, load_preferences
from mediary.sorting.score import estimated_hours


@dataclass(frozen=True)
class PeriodFact:
    id: uuid.UUID
    name: str
    start_date: date | None
    end_date: date | None


@dataclass(frozen=True)
class SessionFact:
    id: uuid.UUID
    sequence: int
    status: Status
    period_id: uuid.UUID | None
    quality: int | None  # 1-10 (half stars)
    enjoyment: int | None
    unsplit: bool
    finish_date: date | None
    progress_hours: float | None  # PROGRESS converted to hours

    @property
    def rated(self) -> bool:
        return self.quality is not None or self.enjoyment is not None


@dataclass(frozen=True)
class EntryFact:
    id: uuid.UUID
    title: str  # by the title-language preference
    release_year: int | None  # None when the release date is unknown
    length_hours: float | None  # LENGTH converted to hours
    cover: CoverUrls
    sessions: tuple[SessionFact, ...]  # by sequence; never empty

    @property
    def latest(self) -> SessionFact:
        return self.sessions[-1]

    @property
    def representative(self) -> SessionFact | None:
        """The latest rated SESSION represents the ENTRY's ratings (as in the library)."""
        rated = [s for s in self.sessions if s.rated]
        return rated[-1] if rated else None


@dataclass(frozen=True)
class FavouriteFact:
    """A SESSION on a PERIOD's ❤️ list (it may be another period than the session's own)."""

    period_id: uuid.UUID
    session_id: uuid.UUID
    entry_id: uuid.UUID
    position: int


@dataclass(frozen=True)
class Facts:
    medium: Medium
    periods: tuple[PeriodFact, ...]  # undated first, then by start date (as in the UI)
    entries: tuple[EntryFact, ...]
    all_time: Mapping[uuid.UUID, int]  # entry id → 🏆 position
    favourites: tuple[FavouriteFact, ...]  # by period order, then position

    @cached_property
    def favourite_entry_ids(self) -> frozenset[uuid.UUID]:
        return frozenset(f.entry_id for f in self.favourites)

    def period(self, period_id: uuid.UUID) -> PeriodFact | None:
        return next((p for p in self.periods if p.id == period_id), None)


def _cover(key: str | None, title: str, year: int | None, medium: Medium) -> CoverUrls:
    if key is not None:
        return CoverUrls(derivative_url("thumb", key), derivative_url("tile", key), False)
    return CoverUrls(
        title_tile_url(title, year, medium, "thumb"),
        title_tile_url(title, year, medium, "tile"),
        True,
    )


def _on_platform(
    sessions: tuple[SessionFact, ...],
    platforms: Mapping[uuid.UUID, uuid.UUID | None],
    owned: bool,
    platform_id: uuid.UUID,
) -> tuple[SessionFact, ...]:
    """The PLATFORM filter (stage 39): a SESSION counts when it was played on the PLATFORM, or
    when it names no PLATFORM and the ENTRY has a COPY on it."""
    return tuple(
        s
        for s in sessions
        if platforms.get(s.id) == platform_id or (platforms.get(s.id) is None and owned)
    )


def load_facts(db: Session, medium: Medium, platform_id: uuid.UUID | None = None) -> Facts:
    """One MEDIUM's facts; with `platform_id`, only the SESSIONS on that PLATFORM (see
    `_on_platform`) and the ENTRIES that keep at least one."""
    preferences = load_preferences(db)
    settings = load_media_settings()[medium]
    periods = sorted(db.scalars(select(Period)), key=period_order)
    entries = db.scalars(
        select(Entry)
        .join(Work, Work.id == Entry.work_id)
        .where(Work.medium == medium)
        .options(joinedload(Entry.work), selectinload(Entry.sessions))
    ).unique()
    covers: dict[uuid.UUID, str | None] = dict(
        db.execute(
            select(Cover.entry_id, Cover.derivative_key).where(
                Cover.current.is_(True), Cover.rejected.is_(False)
            )
        ).all()
    )
    all_time = dict(
        db.execute(
            select(AllTimeItem.entry_id, AllTimeItem.position).where(AllTimeItem.medium == medium)
        ).all()
    )
    favourite_rows = db.execute(
        select(
            PeriodFavourite.period_id,
            PeriodFavourite.session_id,
            EntrySession.entry_id,
            PeriodFavourite.position,
        )
        .join(EntrySession, EntrySession.id == PeriodFavourite.session_id)
        .where(PeriodFavourite.medium == medium)
    ).all()
    owned: set[uuid.UUID] = set()
    if platform_id is not None:
        owned = set(db.scalars(select(Copy.entry_id).where(Copy.platform_id == platform_id)))
    rank = {period.id: index for index, period in enumerate(periods)}
    favourites = sorted(
        (FavouriteFact(*row) for row in favourite_rows),
        key=lambda f: (rank.get(f.period_id, len(rank)), f.position),
    )

    facts: list[EntryFact] = []
    for entry in entries:
        work = entry.work
        known = work.release_date is not None and work.release_precision != DatePrecision.UNKNOWN
        year = work.release_date.year if known and work.release_date else None
        title = display_title(work.original_title, work.polish_title, preferences)
        sessions = tuple(
            SessionFact(
                id=s.id,
                sequence=s.sequence,
                status=s.status,
                period_id=s.period_id,
                quality=s.quality,
                enjoyment=s.enjoyment,
                unsplit=s.unsplit,
                finish_date=s.finish_date,
                progress_hours=estimated_hours(s.progress, settings),
            )
            for s in sorted(entry.sessions, key=lambda s: s.sequence)
        )
        if platform_id is not None:
            sessions = _on_platform(
                sessions,
                {s.id: s.platform_id for s in entry.sessions},
                entry.id in owned,
                platform_id,
            )
            if not sessions:
                continue
        facts.append(
            EntryFact(
                id=entry.id,
                title=title,
                release_year=year,
                length_hours=estimated_hours(work.length, settings),
                cover=_cover(covers.get(entry.id), title, year, medium),
                sessions=sessions,
            )
        )
    if platform_id is not None:
        kept = {f.id for f in facts}
        kept_sessions = {s.id for f in facts for s in f.sessions}
        all_time = {e: pos for e, pos in all_time.items() if e in kept}
        favourites = [f for f in favourites if f.session_id in kept_sessions]
    return Facts(
        medium=medium,
        periods=tuple(PeriodFact(p.id, p.name, p.start_date, p.end_date) for p in periods),
        entries=tuple(facts),
        all_time=all_time,
        favourites=tuple(favourites),
    )
