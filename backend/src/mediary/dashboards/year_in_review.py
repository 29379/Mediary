"""YEAR IN REVIEW for one PERIOD (README §6): pure, over `Facts`. Its unit is a SESSION played
in the PERIOD, so it is always "by period played"."""

import uuid
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from mediary.dashboards.facts import EntryFact, Facts, PeriodFact, SessionFact
from mediary.dashboards.queries import (
    Item,
    PeriodMode,
    Scope,
    UnknownPeriodError,
    hof_tables,
    make_item,
    played_sessions,
)
from mediary.library.enums import Status

# Sessions whose time is counted even without PROGRESS: their LENGTH says how long they took.
_LENGTH_COUNTS = Status.FINISHED
# Sessions that should have hours; without LENGTH or PROGRESS they are counted as unknown.
_HOURS_EXPECTED = (Status.FINISHED, Status.DROPPED)


@dataclass(frozen=True)
class Hours:
    total: float
    sessions: int  # sessions that gave hours
    unknown: int  # finished / dropped sessions with neither LENGTH nor PROGRESS


@dataclass(frozen=True)
class YearInReview:
    period: PeriodFact
    counts: Mapping[Status, int]  # sessions in the PERIOD per STATUS
    finished: tuple[Item, ...]  # by finish date, then title
    hours: Hours
    favourites: tuple[Item, ...]  # the PERIOD's 🏆 entries, then its ❤️ list
    best: tuple[Item, ...]
    worst: tuple[Item, ...]
    gaps: tuple[Item, ...]  # the biggest quality-vs-enjoyment gaps (UNSPLIT left out)


def session_hours(entry: EntryFact, session: SessionFact) -> float | None:
    """PROGRESS when known; a finished SESSION otherwise counts the WORK's LENGTH."""
    if session.progress_hours is not None:
        return session.progress_hours
    if session.status is _LENGTH_COUNTS:
        return entry.length_hours
    return None


def hours(units: list[tuple[EntryFact, SessionFact]]) -> Hours:
    known = [h for e, s in units if (h := session_hours(e, s)) is not None]
    unknown = sum(
        1 for e, s in units if s.status in _HOURS_EXPECTED and session_hours(e, s) is None
    )
    return Hours(round(sum(known), 1), len(known), unknown)


def _mean_rating(session: SessionFact) -> float:
    values = [v for v in (session.quality, session.enjoyment) if v is not None]
    return sum(values) / len(values)


def year_in_review(facts: Facts, period_id: uuid.UUID, *, best: int, gaps: int) -> YearInReview:
    period = next((p for p in facts.periods if p.id == period_id), None)
    if period is None:
        raise UnknownPeriodError(f"no period {period_id!r}")
    units = played_sessions(facts, period.id)

    finished = sorted(
        ((e, s) for e, s in units if s.status is Status.FINISHED),
        key=lambda pair: (
            pair[1].finish_date is None,
            pair[1].finish_date or date.min,
            pair[0].title.casefold(),
        ),
    )
    rated = sorted(
        ((e, s) for e, s in units if s.rated),
        key=lambda pair: (-_mean_rating(pair[1]), pair[0].title.casefold()),
    )
    top = rated[:best]
    top_ids = {s.id for _, s in top}
    bottom = sorted(
        (pair for pair in rated if pair[1].id not in top_ids),
        key=lambda pair: (_mean_rating(pair[1]), pair[0].title.casefold()),
    )[:best]
    split = [
        (e, s)
        for e, s in units
        if not s.unsplit
        and s.quality is not None
        and s.enjoyment is not None
        and s.quality != s.enjoyment
    ]
    widest = sorted(
        split,
        key=lambda pair: (
            -abs((pair[1].enjoyment or 0) - (pair[1].quality or 0)),
            pair[0].title.casefold(),
        ),
    )[:gaps]

    found = Counter(s.status for _, s in units)
    scope = Scope(PeriodMode.PLAYED, period_id=period.id, label=period.name)
    return YearInReview(
        period=period,
        counts={status: found[status] for status in Status},
        finished=tuple(make_item(facts, e, s) for e, s in finished),
        hours=hours(units),
        favourites=hof_tables(facts, scope).favourites,
        best=tuple(make_item(facts, e, s) for e, s in top),
        worst=tuple(make_item(facts, e, s) for e, s in bottom),
        gaps=tuple(make_item(facts, e, s) for e, s in widest),
    )
