"""The dynamic ❤️ cap (stage 45, ADR-0020): rule, count query, one heart per entry."""

import pytest
from sqlalchemy.orm import Session

from mediary.hall_of_fame.rules import add_period_favourite, period_cap
from mediary.hall_of_fame.service import played_counts
from mediary.library.enums import Medium, PeriodKind, Status
from mediary.library.models import Entry, EntrySession, Period, Work
from mediary.library.rules import new_entry


@pytest.mark.parametrize(
    ("played", "step", "low", "high", "cap"),
    [
        (0, 4, 1, 10, 1),
        (1, 4, 1, 10, 1),
        (4, 4, 1, 10, 1),
        (5, 4, 1, 10, 2),
        (8, 4, 1, 10, 2),
        (16, 4, 1, 10, 4),
        (36, 4, 1, 10, 9),
        (37, 4, 1, 10, 10),
        (100, 4, 1, 10, 10),
        (5, 3, 1, 10, 2),
        (7, 3, 1, 10, 3),
        (37, 6, 1, 10, 7),
        (100, 6, 1, 10, 10),
        (0, 4, 3, 10, 3),
        (8, 4, 3, 10, 3),
        (13, 4, 3, 10, 4),
        (50, 4, 1, 10, 10),
        (3, 4, 1, 10, 1),
    ],
)
def test_period_cap(played: int, step: int, low: int, high: int, cap: int) -> None:
    assert period_cap(played, step, low, high) == cap


def _game(db: Session, title: str, medium: Medium = Medium.GAME) -> Entry:
    entry = new_entry(Work(medium=medium, original_title=title))
    db.add(entry)
    return entry


def _play(entry: Entry, period: Period | None, status: Status) -> EntrySession:
    session = EntrySession(sequence=len(entry.sessions) + 1, status=status, period=period)
    entry.sessions.append(session)
    return session


def test_played_counts(db: Session) -> None:
    year = Period(name="2024", kind=PeriodKind.YEARLY)
    other = Period(name="2025", kind=PeriodKind.YEARLY)
    db.add_all([year, other])
    finished = _game(db, "Finished")
    finished.sessions[0].status, finished.sessions[0].period = Status.FINISHED, year
    _play(finished, year, Status.FINISHED)  # a replay in the same PERIOD counts once
    _play(finished, other, Status.FINISHED)
    dropped = _game(db, "Dropped")
    dropped.sessions[0].status, dropped.sessions[0].period = Status.DROPPED, year
    backlog = _game(db, "Backlog")  # its one Backlog session counts nowhere
    backlog.sessions[0].period = year
    film = _game(db, "A film", Medium.FILM)
    film.sessions[0].status, film.sessions[0].period = Status.FINISHED, year
    db.flush()

    assert played_counts(db, Medium.GAME) == {year.id: 2, other.id: 1}
    assert played_counts(db, Medium.FILM) == {year.id: 1}


def test_a_heart_moves_between_sessions_of_one_entry() -> None:
    year = Period(name="2024", kind=PeriodKind.YEARLY)
    game = new_entry(Work(medium=Medium.GAME, original_title="Replayed"))
    game.sessions[0].status = Status.FINISHED
    replay = _play(game, year, Status.FINISHED)
    other = new_entry(Work(medium=Medium.GAME, original_title="Other"))
    items = [add_period_favourite([], year, other.sessions[0], cap=2)]
    items.append(add_period_favourite(items, year, game.sessions[0], cap=2))

    moved = add_period_favourite(items, year, replay, cap=2)  # the list is full: no new slot

    assert moved is items[1]
    assert (moved.session, moved.position) == (replay, 1)
