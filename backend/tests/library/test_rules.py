from datetime import date

import pytest
from sqlalchemy.orm import Session

from mediary.library.enums import DatePrecision, Medium, PeriodKind, Status
from mediary.library.models import Entry, EntrySession, Period, Work
from mediary.library.rules import (
    assign_period,
    dates_in_order,
    ensure_yearly_period,
    entry_status,
    latest_session,
    new_entry,
    period_for_date,
    queue_replay,
    rating_to_stars,
    representative_ratings,
    stars_to_rating,
)


def make_entry() -> Entry:
    return new_entry(Work(medium=Medium.GAME, original_title="Outer Wilds"))


def test_new_entry_gets_one_backlog_session() -> None:
    entry = new_entry(Work(medium=Medium.GAME, original_title="Skyrim"), priority=3)

    assert [(s.sequence, s.status) for s in entry.sessions] == [(1, Status.BACKLOG)]
    assert entry.priority == 3


def test_queue_replay_adds_a_backlog_session_after_the_latest() -> None:
    entry = make_entry()
    entry.sessions[0].status = Status.FINISHED

    replay = queue_replay(entry)

    assert replay.sequence == 2
    assert replay.status == Status.BACKLOG
    assert entry.sessions[-1] is replay


def test_entry_status_is_the_latest_sessions() -> None:
    entry = make_entry()
    entry.sessions[0].status = Status.FINISHED
    assert entry_status(entry) == Status.FINISHED

    queue_replay(entry)
    assert entry_status(entry) == Status.BACKLOG


def test_latest_session_uses_sequence_not_list_order() -> None:
    sessions = [EntrySession(sequence=3), EntrySession(sequence=1), EntrySession(sequence=2)]

    assert latest_session(sessions).sequence == 3
    with pytest.raises(ValueError, match="at least one session"):
        latest_session([])


def test_entry_ratings_come_from_the_latest_rated_session() -> None:
    entry = make_entry()
    assert representative_ratings(entry) is None

    first = entry.sessions[0]
    first.quality, first.enjoyment = 8, 6
    queue_replay(entry)  # unrated replay does not hide the earlier ratings

    ratings = representative_ratings(entry)
    assert ratings is not None
    assert (ratings.session, ratings.quality, ratings.enjoyment) == (first, 8, 6)

    replay = entry.sessions[-1]
    replay.enjoyment = 10
    ratings = representative_ratings(entry)
    assert ratings is not None
    assert (ratings.session, ratings.quality, ratings.enjoyment) == (replay, None, 10)


def test_star_conversion() -> None:
    assert stars_to_rating(0.5) == 1
    assert stars_to_rating(3.5) == 7
    assert rating_to_stars(10) == 5.0
    for bad in (0, 0.25, 5.5):
        with pytest.raises(ValueError, match="half steps"):
            stars_to_rating(bad)
    with pytest.raises(ValueError, match="1-10"):
        rating_to_stars(11)


def test_yearly_period_is_created_once() -> None:
    created = ensure_yearly_period(2025, [])

    assert (created.name, created.kind) == ("2025", PeriodKind.YEARLY)
    assert (created.start_date, created.end_date) == (date(2025, 1, 1), date(2025, 12, 31))
    assert ensure_yearly_period(2025, [created]) is created


def test_dated_session_goes_to_the_narrowest_containing_period() -> None:
    childhood = Period(name="Childhood", kind=PeriodKind.CUSTOM)
    range_2022_2024 = Period(
        name="2022-2024", start_date=date(2022, 1, 1), end_date=date(2024, 12, 31)
    )
    year_2023 = ensure_yearly_period(2023, [])
    periods = [childhood, range_2022_2024, year_2023]

    assert period_for_date(date(2023, 6, 1), periods) is year_2023
    assert period_for_date(date(2022, 6, 1), periods) is range_2022_2024


def test_dated_session_without_a_period_creates_a_yearly_one() -> None:
    session = EntrySession(
        sequence=1, finish_date=date(2026, 3, 1), finish_precision=DatePrecision.MONTH
    )

    period = assign_period(session, [Period(name="Childhood")])

    assert period is not None
    assert period.name == "2026"
    assert session.period is period


def _played(
    start: date | None, sp: DatePrecision, finish: date | None, fp: DatePrecision
) -> EntrySession:
    return EntrySession(
        sequence=1,
        status=Status.FINISHED,
        start_date=start,
        start_precision=sp,
        finish_date=finish,
        finish_precision=fp,
    )


def _bucket(session: EntrySession, periods: list[Period] | None = None) -> str:
    placed = assign_period(session, periods or [], older_share=0.75)
    assert placed is not None
    return placed.name


def test_a_span_over_two_years_goes_to_the_newer_one_unless_75_percent_is_older() -> None:
    """Round 3 period rule: newest bucket, unless one earlier bucket has > 75 % of the days."""
    day = DatePrecision.DAY
    # 1-28 Dec + 1-3 Jan: 28 of 31 days (90 %) in 2024.
    assert _bucket(_played(date(2024, 12, 1), day, date(2025, 1, 3), day)) == "2024"
    # 1 Nov - 31 Mar: 61 of 151 days in 2025 (40 %) → the newer 2026.
    assert _bucket(_played(date(2025, 11, 1), day, date(2026, 3, 31), day)) == "2026"
    # Exactly 75 % is not more than 75 %: the newer bucket. 1-3 Jan 2026 + 2025-12-23..31.
    assert _bucket(_played(date(2025, 12, 23), day, date(2026, 1, 3), day)) == "2026"


def test_month_and_year_precision_spans() -> None:
    month, year = DatePrecision.MONTH, DatePrecision.YEAR
    # 11/2025 → 3/2026 counts 1 Nov to 31 Mar: 2026.
    assert _bucket(_played(date(2025, 11, 1), month, date(2026, 3, 1), month)) == "2026"
    # 12/2024 → 1/2025 at month precision: 31 + 31 days, the newer one.
    assert _bucket(_played(date(2024, 12, 1), month, date(2025, 1, 1), month)) == "2025"
    # Year-only dates across years: the newest bucket, whatever the share.
    assert _bucket(_played(date(2020, 1, 1), year, date(2024, 1, 1), year)) == "2024"


def test_only_a_start_date_uses_its_bucket() -> None:
    session = _played(date(2025, 11, 5), DatePrecision.DAY, None, DatePrecision.UNKNOWN)
    assert _bucket(session) == "2025"


def test_fixed_buckets_take_their_years() -> None:
    childhood = Period(name="Childhood", end_date=date(2015, 12, 31))
    middle = Period(name="2016-2021", start_date=date(2016, 1, 1), end_date=date(2021, 12, 31))
    periods = [childhood, middle]
    day = DatePrecision.DAY
    assert _bucket(_played(date(2009, 3, 1), day, date(2009, 4, 1), day), periods) == "Childhood"
    assert _bucket(_played(date(2018, 3, 1), day, date(2018, 4, 1), day), periods) == "2016-2021"
    # Nov 2015 - Jan 2016: the newer bucket (2016-2021) unless Childhood holds > 75 %.
    assert _bucket(_played(date(2015, 11, 1), day, date(2016, 1, 10), day), periods) == "Childhood"
    assert _bucket(_played(date(2015, 12, 20), day, date(2016, 1, 31), day), periods) == "2016-2021"
    assert _bucket(_played(date(2023, 1, 1), day, date(2023, 2, 1), day), periods) == "2023"


def test_backlog_sessions_are_not_placed() -> None:
    session = _played(date(2025, 1, 1), DatePrecision.DAY, None, DatePrecision.UNKNOWN)
    session.status = Status.BACKLOG
    assert assign_period(session, []) is None


def test_undated_session_keeps_its_hand_set_period() -> None:
    childhood = Period(name="Childhood")
    session = EntrySession(sequence=1, period=childhood)

    assert assign_period(session, [childhood]) is childhood


def test_new_yearly_period_is_saved_with_the_session(db: Session) -> None:
    entry = make_entry()
    session = entry.sessions[0]
    session.status = Status.FINISHED
    session.finish_date, session.finish_precision = date(2026, 5, 4), DatePrecision.DAY
    assign_period(session, [])
    db.add(entry)
    db.commit()

    stored = db.query(Period).one()
    assert stored.name == "2026"
    assert db.get(EntrySession, session.id) is not None
    assert session.period_id == stored.id


D, M, Y, U = DatePrecision.DAY, DatePrecision.MONTH, DatePrecision.YEAR, DatePrecision.UNKNOWN


@pytest.mark.parametrize(
    ("start", "start_precision", "finish", "finish_precision", "expected"),
    [
        (date(2026, 12, 1), M, date(1900, 1, 1), Y, False),  # S13.2: Dec 2026 → 1900
        (date(2025, 3, 2), D, date(2025, 3, 1), D, False),
        (date(2025, 3, 20), D, date(2025, 3, 1), M, True),  # same month at the coarser precision
        (date(2026, 12, 1), M, date(2026, 1, 1), Y, True),  # same year
        (date(2025, 1, 1), D, date(2025, 1, 1), D, True),
        (date(2026, 1, 1), D, None, U, True),
        (date(2026, 1, 1), U, date(1990, 1, 1), D, True),
    ],
)
def test_dates_in_order(
    start: date | None,
    start_precision: DatePrecision,
    finish: date | None,
    finish_precision: DatePrecision,
    expected: bool,
) -> None:
    assert dates_in_order(start, start_precision, finish, finish_precision) is expected
