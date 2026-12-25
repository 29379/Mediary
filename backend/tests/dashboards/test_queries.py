"""Preset widget queries and YEAR IN REVIEW on a seeded library (see library_seed.py)."""

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from mediary.dashboards.facts import Facts, load_facts
from mediary.dashboards.queries import (
    PeriodMode,
    Scope,
    UnknownPeriodError,
    backlog_count,
    counts,
    distributions,
    hof_tables,
    resolve_scope,
    scatter,
    top_by_year,
    top_rank,
)
from mediary.dashboards.year_in_review import year_in_review
from mediary.library.enums import Medium, Status
from mediary.library.models import EntrySession
from mediary.sorting.policy import HofTier
from tests.dashboards.library_seed import Seeded, seed_library

PLAYED = Scope(PeriodMode.PLAYED)
RELEASE = Scope(PeriodMode.RELEASE)


@pytest.fixture
def facts(db: Session, seeded: Seeded) -> Facts:
    return load_facts(db, Medium.GAME)


def _played(seeded: Seeded, name: str) -> Scope:
    return Scope(PeriodMode.PLAYED, period_id=seeded.periods[name], label=name)


def _nonzero(row_counts: object) -> dict[str, int]:
    assert isinstance(row_counts, dict)
    return {status.value: n for status, n in row_counts.items() if n}


def test_resolve_scope(facts: Facts, seeded: Seeded) -> None:
    assert resolve_scope(facts, PeriodMode.PLAYED, None) == PLAYED
    by_name = resolve_scope(facts, PeriodMode.PLAYED, "Childhood")
    by_id = resolve_scope(facts, PeriodMode.PLAYED, str(seeded.periods["Childhood"]))
    assert by_name == by_id == _played(seeded, "Childhood")
    assert resolve_scope(facts, PeriodMode.RELEASE, "2019") == Scope(
        PeriodMode.RELEASE, year=2019, label="2019"
    )
    with pytest.raises(UnknownPeriodError):
        resolve_scope(facts, PeriodMode.PLAYED, "1990s")
    with pytest.raises(ValueError, match="release year"):
        resolve_scope(facts, PeriodMode.RELEASE, "Childhood")


def test_counts_played_by_period_without_backlog(facts: Facts, seeded: Seeded) -> None:
    rows = counts(facts, PLAYED)
    # Echo (Backlog) is in no row: per-period counts are played sessions (stage 30).
    assert [(r.label, _nonzero(r.counts), r.total) for r in rows] == [
        ("Childhood", {"finished": 1}, 1),
        ("2025", {"finished": 3, "dropped": 1}, 4),
        ("2026", {"in_progress": 1, "dropped": 1}, 2),
    ]
    assert rows[0].key == str(seeded.periods["Childhood"])
    assert set(rows[0].counts) == set(Status)  # zeros included
    [only] = counts(facts, _played(seeded, "2026"))
    assert only.label == "2026"
    assert backlog_count(facts, PLAYED) == 1  # shown apart
    assert backlog_count(facts, _played(seeded, "2026")) is None
    assert backlog_count(facts, RELEASE) is None


def test_a_backlog_session_with_a_period_counts_nowhere(db: Session, seeded: Seeded) -> None:
    """An imported Backlog SESSION that still has a PERIOD (before migration 0012) is not
    counted in that PERIOD, nor in its YEAR IN REVIEW."""
    echo = db.get(EntrySession, seeded.sessions["Echo"])
    assert echo is not None
    echo.period_id = seeded.periods["2026"]
    db.flush()
    facts = load_facts(db, Medium.GAME)
    [row] = counts(facts, _played(seeded, "2026"))
    assert _nonzero(row.counts) == {"in_progress": 1, "dropped": 1}
    review = year_in_review(facts, seeded.periods["2026"], best=3, gaps=5)
    assert review.counts[Status.BACKLOG] == 0
    assert backlog_count(facts, PLAYED) == 1


def test_counts_release_by_year_entry_status(facts: Facts) -> None:
    rows = counts(facts, RELEASE)
    assert [(r.key, _nonzero(r.counts)) for r in rows] == [
        # Bravo counts once, by its latest session (the dropped replay).
        ("2019", {"finished": 2, "dropped": 2, "in_progress": 1}),
        ("2020", {"backlog": 1}),
        ("unknown", {"finished": 1}),
    ]
    assert [r.key for r in counts(facts, Scope(PeriodMode.RELEASE, year=2020))] == ["2020"]


def test_distributions_half_star_buckets(facts: Facts, seeded: Seeded) -> None:
    played = distributions(facts, PLAYED)
    assert [b.rating for b in played.buckets] == list(range(1, 11))
    assert (played.rated, played.unsplit) == (7, 1)
    assert {b.rating: b.quality for b in played.buckets if b.quality} == {
        2: 1,
        3: 1,
        4: 1,
        6: 1,
        8: 1,
        10: 1,
    }
    assert {b.rating: b.enjoyment for b in played.buckets if b.enjoyment} == {
        2: 1,
        3: 1,
        6: 1,
        8: 2,
        9: 1,
        10: 1,
    }
    # Release mode: one representative session per entry (Bravo's replay, not its first run).
    release = distributions(facts, Scope(PeriodMode.RELEASE, year=2019))
    assert release.rated == 5
    assert {b.rating: b.enjoyment for b in release.buckets if b.enjoyment} == {
        2: 1,
        3: 1,
        6: 1,
        8: 1,
        10: 1,
    }
    assert distributions(facts, _played(seeded, "Childhood")).rated == 1


def test_scatter_leaves_out_unsplit_and_half_rated(facts: Facts, seeded: Seeded) -> None:
    plot = scatter(facts, PLAYED)
    assert sorted(p.title for p in plot.points) == ["Alpha", "Bravo", "Bravo", "Foxtrot", "Golf"]
    assert plot.excluded_unsplit == 1  # Charlie; Delta has no quality
    alpha = next(p for p in plot.points if p.title == "Alpha")
    assert (alpha.session_id, alpha.quality, alpha.enjoyment) == (
        seeded.sessions["Alpha"],
        10,
        10,
    )
    assert alpha.cover.generated is False
    golf = next(p for p in plot.points if p.title == "Golf")
    assert golf.cover.generated is True and "title=Golf" in golf.cover.thumb


def test_hof_tables(facts: Facts, seeded: Seeded) -> None:
    tables = hof_tables(facts, PLAYED)
    assert [(i.title, i.tier) for i in tables.all_time] == [("Alpha", HofTier.ALL_TIME)]
    assert [(i.title, i.tier, i.period_name) for i in tables.favourites] == [
        ("Alpha", HofTier.ALL_TIME, None),
        ("Bravo", HofTier.PERIOD, "Childhood"),
    ]
    assert tables.favourites[1].session_id == seeded.sessions["Bravo"]

    in_2025 = hof_tables(facts, _played(seeded, "2025"))
    assert [i.title for i in in_2025.all_time] == ["Alpha"]  # the whole list, always
    assert [(i.title, i.session_id) for i in in_2025.favourites] == [
        ("Alpha", seeded.sessions["Alpha"])
    ]
    assert [i.title for i in hof_tables(facts, _played(seeded, "Childhood")).favourites] == [
        "Bravo"
    ]
    assert [i.title for i in hof_tables(facts, _played(seeded, "2026")).favourites] == []
    by_year = hof_tables(facts, Scope(PeriodMode.RELEASE, year=2019))
    assert [i.title for i in by_year.favourites] == ["Alpha", "Bravo"]
    assert hof_tables(facts, Scope(PeriodMode.RELEASE, year=2020)).favourites == ()


def test_favourites_by_period_are_chronological_and_count_all_timers(
    facts: Facts, seeded: Seeded
) -> None:
    """S9.1: favourites per PERIOD, oldest first; a 🏆 entry counts in each PERIOD it was
    played in (as on the spreadsheet's yearly sheets)."""

    def groups(scope: Scope) -> list[tuple[str, list[str]]]:
        return [
            (g.period_name, [i.title for i in g.items]) for g in hof_tables(facts, scope).by_period
        ]

    assert groups(PLAYED) == [("Childhood", ["Bravo"]), ("2025", ["Alpha"])]
    [childhood, in_2025] = hof_tables(facts, PLAYED).by_period
    assert in_2025.items[0].tier is HofTier.ALL_TIME
    assert in_2025.items[0].session_id == seeded.sessions["Alpha"]
    assert childhood.items[0].period_name == "Childhood"
    assert groups(_played(seeded, "2025")) == [("2025", ["Alpha"])]
    assert groups(_played(seeded, "2026")) == []
    assert groups(Scope(PeriodMode.RELEASE, year=2020)) == []


def test_top_by_year_rank(facts: Facts, seeded: Seeded) -> None:
    [y2019] = top_by_year(facts, PLAYED, 5)  # 2020 has only a backlog game; Foxtrot no year
    assert y2019.year == 2019
    # 🏆 → ❤️ (Bravo, despite its 1★ replay) → blend → less-weighted → replays → status → title.
    assert [(i.title, i.status) for i in y2019.items] == [
        ("Alpha", Status.FINISHED),
        ("Bravo", Status.DROPPED),
        ("Charlie", Status.FINISHED),
        ("Delta", Status.IN_PROGRESS),
        ("Golf", Status.DROPPED),
    ]
    assert [i.title for i in top_by_year(facts, PLAYED, 2)[0].items] == ["Alpha", "Bravo"]
    # Played in 2025 only: Bravo and Delta were played in other periods.
    [in_2025] = top_by_year(facts, _played(seeded, "2025"), 5)
    assert [i.title for i in in_2025.items] == ["Alpha", "Charlie", "Golf"]
    assert top_by_year(facts, Scope(PeriodMode.RELEASE, year=2020), 5) == []


def test_top_rank_key(facts: Facts) -> None:
    alpha = next(e for e in facts.entries if e.title == "Alpha")
    # 🏆, rated, blend 5★ (10), enjoyment 10 then quality 10 at s = 0.5, 1 played, finished.
    assert top_rank(facts, alpha, alpha.latest) == (0, 0, -10.0, -10, -10, -1, 0, "alpha")


def test_year_in_review(facts: Facts, seeded: Seeded) -> None:
    review = year_in_review(facts, seeded.periods["2025"], best=3, gaps=5)
    assert review.period.name == "2025"
    assert _nonzero(review.counts) == {"finished": 3, "dropped": 1}
    assert [i.title for i in review.finished] == ["Charlie", "Alpha", "Foxtrot"]  # by date
    # Alpha 30 h + Foxtrot 20 h (LENGTH, finished) + Golf 5 h (PROGRESS); Charlie unknown.
    assert (review.hours.total, review.hours.sessions, review.hours.unknown) == (55.0, 3, 1)
    assert [i.title for i in review.favourites] == ["Alpha"]
    assert [i.title for i in review.best] == ["Alpha", "Charlie", "Foxtrot"]
    assert [i.title for i in review.worst] == ["Golf"]
    assert [(i.title, i.quality, i.enjoyment) for i in review.gaps] == [("Foxtrot", 4, 9)]

    childhood = year_in_review(facts, seeded.periods["Childhood"], best=1, gaps=5)
    assert [i.title for i in childhood.favourites] == ["Bravo"]
    assert childhood.hours.unknown == 1  # finished, but no LENGTH or PROGRESS
    assert [(i.title, i.session_id) for i in childhood.gaps] == [
        ("Bravo", seeded.sessions["Bravo"])
    ]


def _count_queries(db: Session) -> int:
    statements: list[str] = []

    def record(*args: object) -> None:
        statements.append(str(args[2]))

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", record)
    try:
        load_facts(db, Medium.GAME)
    finally:
        event.remove(engine, "before_cursor_execute", record)
    return len(statements)


def test_load_facts_query_count_does_not_grow(db: Session) -> None:
    seed_library(db, " a")
    small = _count_queries(db)
    for copy in range(5):
        seed_library(db, f" b{copy}")
    assert _count_queries(db) == small <= 8
