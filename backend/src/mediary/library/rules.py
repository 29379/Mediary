"""Pure library rules. They work on in-memory model objects and never touch the database."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from mediary.library.enums import DatePrecision, PeriodKind, Status
from mediary.library.models import Entry, EntrySession, Period, Work

MIN_RATING = 1  # 0.5 stars
MAX_RATING = 10  # 5 stars


@dataclass(frozen=True)
class Ratings:
    """An ENTRY's representative ratings: those of its latest rated SESSION."""

    session: EntrySession
    quality: int | None
    enjoyment: int | None


def stars_to_rating(stars: float) -> int:
    """0.5-5 stars in half steps → the stored 1-10."""
    rating = stars * 2
    if not rating.is_integer() or not MIN_RATING <= rating <= MAX_RATING:
        raise ValueError(f"rating must be 0.5-5 in half steps, got {stars}")
    return int(rating)


def rating_to_stars(rating: int) -> float:
    if not MIN_RATING <= rating <= MAX_RATING:
        raise ValueError(f"stored rating must be 1-10, got {rating}")
    return rating / 2


def latest_session(sessions: Sequence[EntrySession]) -> EntrySession:
    if not sessions:
        raise ValueError("an entry always has at least one session")
    return max(sessions, key=lambda session: session.sequence)


def entry_status(entry: Entry) -> Status:
    """An ENTRY's STATUS is its latest SESSION's."""
    return latest_session(entry.sessions).status


def representative_ratings(entry: Entry) -> Ratings | None:
    """The latest SESSION with any rating represents the ENTRY; None if none is rated."""
    rated = [s for s in entry.sessions if s.quality is not None or s.enjoyment is not None]
    if not rated:
        return None
    session = latest_session(rated)
    return Ratings(session=session, quality=session.quality, enjoyment=session.enjoyment)


def new_entry(work: Work, *, priority: int | None = None) -> Entry:
    """A new ENTRY starts with one Backlog SESSION."""
    return Entry(
        work=work,
        priority=priority,
        sessions=[EntrySession(sequence=1, status=Status.BACKLOG)],
    )


def queue_replay(entry: Entry) -> EntrySession:
    """Queuing a replay adds a new Backlog SESSION after the latest one."""
    session = EntrySession(
        sequence=latest_session(entry.sessions).sequence + 1, status=Status.BACKLOG
    )
    entry.sessions.append(session)
    return session


def yearly_period(year: int) -> Period:
    return Period(
        name=str(year),
        kind=PeriodKind.YEARLY,
        start_date=date(year, 1, 1),
        end_date=date(year, 12, 31),
    )


def ensure_yearly_period(year: int, periods: Sequence[Period]) -> Period:
    """The existing yearly PERIOD for `year`, or a new one (not yet added to the database)."""
    for period in periods:
        if period.kind == PeriodKind.YEARLY and period.start_date == date(year, 1, 1):
            return period
    return yearly_period(year)


_PRECISION_RANK = {DatePrecision.DAY: 3, DatePrecision.MONTH: 2, DatePrecision.YEAR: 1}


def dates_in_order(
    start: date | None,
    start_precision: DatePrecision,
    finish: date | None,
    finish_precision: DatePrecision,
) -> bool:
    """A SESSION may not finish before it starts. The dates are compared at the coarser of the
    two precisions (start 12/2026 and finish 2026 are in order); an unknown date always is."""
    if start is None or finish is None:
        return True
    ranks = (_PRECISION_RANK.get(start_precision, 0), _PRECISION_RANK.get(finish_precision, 0))
    coarser = min(ranks)
    if coarser == 0:
        return True

    def key(day: date) -> tuple[int, ...]:
        return (day.year, day.month, day.day)[:coarser]

    return key(start) <= key(finish)


def session_date(session: EntrySession) -> date | None:
    """The date that places a SESSION in a PERIOD: the finish date, else the start date."""
    if session.finish_date is not None and session.finish_precision != DatePrecision.UNKNOWN:
        return session.finish_date
    if session.start_date is not None and session.start_precision != DatePrecision.UNKNOWN:
        return session.start_date
    return None


def _span_days(period: Period) -> float:
    if period.start_date is None or period.end_date is None:
        return float("inf")
    return (period.end_date - period.start_date).days


def _contains(period: Period, day: date) -> bool:
    if period.start_date is None and period.end_date is None:
        return False  # undated periods are never matched by date
    after_start = period.start_date is None or period.start_date <= day
    before_end = period.end_date is None or day <= period.end_date
    return after_start and before_end


def period_for_date(day: date, periods: Sequence[Period]) -> Period:
    """The narrowest dated PERIOD containing `day`; a new yearly PERIOD when none does."""
    containing = [period for period in periods if _contains(period, day)]
    if not containing:
        return ensure_yearly_period(day.year, periods)
    return min(containing, key=lambda period: (_span_days(period), period.name))


def assign_period(session: EntrySession, periods: Sequence[Period]) -> Period | None:
    """Put a dated SESSION into its PERIOD. Undated sessions keep their hand-set PERIOD.

    A newly created yearly PERIOD reaches the database through the session's cascade.
    """
    day = session_date(session)
    if day is not None:
        session.period = period_for_date(day, periods)
    return session.period
