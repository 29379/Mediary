"""Pure library rules. They work on in-memory model objects and never touch the database."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from mediary.library.enums import DatePrecision, PeriodKind, Status
from mediary.library.models import Entry, EntrySession, Period, Work
from mediary.library.period_settings import load_period_settings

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


def _known(day: date | None, precision: DatePrecision) -> date | None:
    return day if day is not None and precision is not DatePrecision.UNKNOWN else None


def is_dated(session: EntrySession) -> bool:
    """A SESSION with a start or finish date: its PERIOD follows the dates."""
    return (
        _known(session.start_date, session.start_precision) is not None
        or _known(session.finish_date, session.finish_precision) is not None
    )


def _last_day(day: date, precision: DatePrecision) -> date:
    """The last day a date at its precision can mean (a month → its last day)."""
    if precision is DatePrecision.YEAR:
        return date(day.year, 12, 31)
    if precision is DatePrecision.MONTH:
        following = date(day.year + day.month // 12, day.month % 12 + 1, 1)
        return following - timedelta(days=1)
    return day


def session_days(session: EntrySession) -> tuple[date, date] | None:
    """The first and last day a SESSION may span, at its dates' precision: a month counts from
    its 1st to its last day. Only one known date gives a one-day span (no finish date yet: the
    start's day). No known date: None."""
    start = _known(session.start_date, session.start_precision)
    finish = _known(session.finish_date, session.finish_precision)
    if start is None and finish is None:
        return None
    if start is None or finish is None:
        day = start or finish
        assert day is not None
        return day, day
    return start, _last_day(finish, session.finish_precision)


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


def _spans_years_at_year_precision(session: EntrySession) -> bool:
    year = DatePrecision.YEAR
    return (
        (session.start_precision is year or session.finish_precision is year)
        and session.start_date is not None
        and session.finish_date is not None
        and session.start_date.year != session.finish_date.year
    )


def place_span(first: date, last: date, periods: Sequence[Period], older_share: float) -> Period:
    """The PERIOD for a span of days: the newest bucket it touches, unless one earlier bucket
    holds more than `older_share` of its days (owner's rule, 20/12/2026)."""
    days: dict[str, int] = {}
    last_day: dict[str, date] = {}
    day = first
    while day <= last:
        name = period_for_date(day, periods).name
        days[name] = days.get(name, 0) + 1
        last_day[name] = day
        day += timedelta(days=1)
    total = sum(days.values())
    newest = max(last_day, key=lambda name: last_day[name])
    older = [name for name in days if name != newest and days[name] / total > older_share]
    chosen = older[0] if older else newest
    return period_for_date(last_day[chosen], periods)


def assign_period(
    session: EntrySession, periods: Sequence[Period], older_share: float | None = None
) -> Period | None:
    """Put a dated, played SESSION into its PERIOD (README §5). Undated sessions keep their
    hand-set PERIOD; Backlog sessions are never placed automatically.

    A newly created yearly PERIOD reaches the database through the session's cascade.
    """
    span = session_days(session)
    if span is None or session.status is Status.BACKLOG:
        return session.period
    if older_share is None:
        older_share = load_period_settings().placement.older_bucket_share
    first, last = span
    if _spans_years_at_year_precision(session):
        first = last  # year-only dates across years: the newest bucket
    session.period = place_span(first, last, periods, older_share)
    return session.period
