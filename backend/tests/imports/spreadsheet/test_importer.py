from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.imports.links import ImportLink
from mediary.imports.spreadsheet import import_spreadsheet, run_import
from mediary.library.enums import DatePrecision, PeriodKind, Status
from mediary.library.models import Entry, EntrySession, ImportedScore, Period, Platform, Work
from mediary.library.seed import default_platform_names, seed_platforms


@pytest.fixture
def book(make_xlsx: Any, row: Any) -> Path:
    return make_xlsx(
        {
            "Ancient_history": [
                row("Skyrim", 2011.0, "PC ", None, None, finished=True, rating=3.0, favourite="❤️"),
                row("Toy Story 2", 1999.0, "PSP", None, None, finished=True, rating=2.0),
            ],
            "2022-2024": [
                row("Skyrim", 2011.0, "PC", 100.0, 1.0, finished=True, rating=4.0, favourite="🏆"),
            ],
            "2025": [
                row("Hades", 2020.0, "PC", 25.0, 1.0, dropped=True, rating=5.0, note="Too hard"),
            ],
            "2026": [
                row("Skyrim\n", 2011.0, "PC ", "100", 2.0, started=True),
                row("Bokura", 2022.0, "Switch 2", "3.5", 4.0, started=True, dropped=True),
                row("Witcher IV", "n/a", "PC ", "1700", 10.0),
                row("Persona 4 Revival", 2027.0, "PC ", "1700", 10.0),
                row("Celeste", 2018.0, "Wii", "8", 3.0, finished=True, rating=4.0, favourite="❤️"),
            ],
        }
    )


def _work(db: Session, title: str) -> Work:
    return db.scalars(select(Work).where(Work.original_title == title)).one()


def _count(db: Session, model: type[Any]) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_import_creates_the_library(sessions: sessionmaker[Session], book: Path) -> None:
    with sessions.begin() as db:
        seed_platforms(db)
        report = import_spreadsheet(db, book)

    assert (report.read, report.created, report.updated, report.skipped) == (9, 9, 0, 0)
    assert report.counts["rows 2026"] == 5
    assert report.counts["merged works"] == 1
    assert report.counts["works created"] == 7
    assert report.warnings == []
    assert report.over_cap == []

    with sessions() as db:
        assert _count(db, Work) == 7
        assert _count(db, ImportLink) == 9
        # "PC " is "PC"; no platform was added to the seeded ones.
        assert _count(db, Platform) == len(default_platform_names())

        skyrim = _work(db, "Skyrim")
        assert skyrim.release_date == date(2011, 1, 1)
        assert skyrim.release_precision is DatePrecision.YEAR
        assert skyrim.length == 100.0
        entry = skyrim.entry
        assert entry is not None and entry.priority == 2
        sessions_ = entry.sessions
        assert [s.sequence for s in sessions_] == [1, 2, 3]
        assert [s.period.name for s in sessions_ if s.period] == ["Childhood", "2022", "2026"]
        assert [s.status for s in sessions_] == [
            Status.FINISHED,
            Status.FINISHED,
            Status.IN_PROGRESS,
        ]
        assert [s.quality for s in sessions_] == [6, 8, None]
        assert [s.unsplit for s in sessions_] == [True, True, False]
        assert all(s.start_precision is DatePrecision.UNKNOWN for s in sessions_)
        assert {s.platform.name for s in sessions_ if s.platform} == {"PC"}

        hades = _work(db, "Hades").entry
        assert hades is not None
        session = hades.sessions[0]
        assert (session.status, session.note, session.enjoyment) == (Status.DROPPED, "Too hard", 10)
        assert [(s.value, s.scale_min, s.scale_max) for s in session.imported_scores] == [
            (5.0, 1.0, 5.0)
        ]

        bokura = _work(db, "Bokura")
        assert bokura.length == 3.5
        assert bokura.entry is not None and bokura.entry.sessions[0].status is Status.DROPPED

        witcher = _work(db, "Witcher IV")
        assert (witcher.release_date, witcher.release_precision) == (None, DatePrecision.UNKNOWN)
        assert witcher.length is None
        persona = _work(db, "Persona 4 Revival")
        assert persona.release_date == date(2027, 1, 1) and persona.length is None

        periods = {p.name: p for p in db.scalars(select(Period))}
        assert set(periods) == {"Childhood", "2022", "2025", "2026"}
        # Childhood takes the fixed bucket's dates (library/defaults/periods.toml).
        assert periods["Childhood"].start_date is None
        assert periods["Childhood"].end_date == date(2015, 12, 31)
        assert periods["2025"].kind is PeriodKind.YEARLY

        all_time = db.scalars(select(AllTimeItem)).all()
        assert [item.entry.work.original_title for item in all_time] == ["Skyrim"]
        favourites = {
            (f.period.name, f.session.entry.work.original_title)
            for f in db.scalars(select(PeriodFavourite))
        }
        assert favourites == {("Childhood", "Skyrim"), ("2026", "Celeste")}


def test_second_run_changes_nothing(sessions: sessionmaker[Session], book: Path) -> None:
    run_import(sessions, book, dry_run=False)
    with sessions() as db:
        before = [_count(db, m) for m in (Work, Entry, EntrySession, ImportedScore, Period)]

    report = run_import(sessions, book, dry_run=False)

    assert (report.created, report.updated, report.skipped) == (0, 0, 9)
    with sessions() as db:
        after = [_count(db, m) for m in (Work, Entry, EntrySession, ImportedScore, Period)]
        assert after == before
        assert _count(db, AllTimeItem) == 1
        assert _count(db, PeriodFavourite) == 2


def test_rerun_updates_changed_rows(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any
) -> None:
    run_import(sessions, make_xlsx({"2026": [row("Celeste", rating=0.0)]}), dry_run=False)

    changed = make_xlsx({"2026": [row("Celeste", finished=True, rating=4.0), row("Tunic")]})
    report = run_import(sessions, changed, dry_run=False)

    assert (report.created, report.updated, report.skipped) == (1, 1, 0)
    with sessions() as db:
        session = db.scalars(select(EntrySession).join(Entry).join(Work)).first()
        assert session is not None
        assert (session.status, session.quality, session.unsplit) == (Status.FINISHED, 8, True)


def test_rerun_keeps_what_enrichment_found(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any
) -> None:
    path = make_xlsx({"2026": [row("Celeste", year=2018.0, hours="1700")]})
    run_import(sessions, path, dry_run=False)
    with sessions.begin() as db:
        work = _work(db, "Celeste")
        work.release_date, work.release_precision = date(2018, 1, 25), DatePrecision.DAY
        work.length = 8.5

    report = run_import(sessions, path, dry_run=False)

    assert report.skipped == 1
    with sessions() as db:
        work = _work(db, "Celeste")
        assert (work.release_date, work.release_precision) == (date(2018, 1, 25), DatePrecision.DAY)
        assert work.length == 8.5
    # A different year in the sheet still wins.
    run_import(sessions, make_xlsx({"2026": [row("Celeste", year=2019.0)]}), dry_run=False)
    with sessions() as db:
        assert _work(db, "Celeste").release_date == date(2019, 1, 1)


def test_rerun_keeps_ratings_split_in_the_app(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any
) -> None:
    path = make_xlsx({"2026": [row("Celeste", finished=True, rating=4.0)]})
    run_import(sessions, path, dry_run=False)
    with sessions.begin() as db:
        session = db.scalars(select(EntrySession)).one()
        session.quality, session.enjoyment, session.unsplit = 9, 6, False

    report = run_import(sessions, path, dry_run=False)

    assert report.skipped == 1
    with sessions() as db:
        session = db.scalars(select(EntrySession)).one()
        assert (session.quality, session.enjoyment, session.unsplit) == (9, 6, False)


def test_rerun_keeps_unsplit_ratings_a_saved_page_pick_set(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any
) -> None:
    """K.9: a conflict pick (still UNSPLIT, site value) survives a sheet re-run; a changed
    sheet score still updates ratings that came from the sheet."""
    path = make_xlsx({"2026": [row("Celeste", finished=True, rating=4.0)]})
    run_import(sessions, path, dry_run=False)
    with sessions.begin() as db:
        session = db.scalars(select(EntrySession)).one()
        session.quality = session.enjoyment = 6  # the Metacritic score, picked in review

    run_import(sessions, path, dry_run=False)
    with sessions() as db:
        session = db.scalars(select(EntrySession)).one()
        assert (session.quality, session.enjoyment, session.unsplit) == (6, 6, True)

    other = make_xlsx({"2026": [row("Tunic", finished=True, rating=2.0)]})
    run_import(sessions, other, dry_run=False)
    run_import(
        sessions, make_xlsx({"2026": [row("Tunic", finished=True, rating=5.0)]}), dry_run=False
    )
    with sessions() as db:
        tunic = db.scalars(
            select(EntrySession).join(Entry).join(Work).where(Work.original_title == "Tunic")
        ).one()
        assert (tunic.quality, tunic.enjoyment) == (10, 10)


def test_period_favourites_over_cap(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any
) -> None:
    rows = [row(f"Game {i}", finished=True, favourite="❤️") for i in range(12)]
    rows += [row(f"Best {i}", finished=True, favourite="🏆") for i in range(11)]

    report = run_import(sessions, make_xlsx({"Ancient_history": rows}), dry_run=False)

    assert [(o.list_name, o.count, o.cap) for o in report.over_cap] == [
        ("🏆 game", 11, 10),
        ("❤️ Childhood game", 12, 6),  # 23 played in Childhood: ceil(23 / 4) = 6
    ]
    with sessions() as db:
        assert _count(db, PeriodFavourite) == 12
        positions = db.scalars(select(AllTimeItem.position).order_by(AllTimeItem.position))
        assert list(positions) == list(range(11))


def test_dry_run_writes_nothing(sessions: sessionmaker[Session], book: Path) -> None:
    report = run_import(sessions, book, dry_run=True)

    assert report.dry_run and report.created == 9
    with sessions() as db:
        assert _count(db, Work) == 0
        assert _count(db, Period) == 0


def test_missing_sheet_and_unknown_platform_are_reported(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any
) -> None:
    path = make_xlsx({"2026": [row("Celeste", platform="GBA")]})
    report = run_import(sessions, path, dry_run=False)

    assert "sheet 'Ancient_history' not found; skipped" in report.warnings
    assert "platform 'GBA' was not in the list; added" in report.warnings
    assert report.created == 1


def test_rerun_keeps_split_years_and_dated_periods(
    sessions: sessionmaker[Session], book: Path
) -> None:
    """Round 3 (periods): the "2022-2024" sheet is spread over 2022-2024 and never comes back;
    a session already in one of those years stays, and a dated session follows its dates."""
    run_import(sessions, book, dry_run=False)
    with sessions.begin() as db:
        skyrim = _work(db, "Skyrim").entry
        hades = _work(db, "Hades").entry
        assert skyrim is not None and hades is not None
        year_2024 = Period(
            name="2024",
            kind=PeriodKind.YEARLY,
            start_date=date(2024, 1, 1),
            end_date=date(2024, 12, 31),
        )
        skyrim.sessions[1].period = year_2024  # moved by hand (or by migration 0011)
        played = hades.sessions[0]
        played.finish_date, played.finish_precision = date(2023, 6, 1), DatePrecision.DAY

    run_import(sessions, book, dry_run=False)

    with sessions() as db:
        skyrim = _work(db, "Skyrim").entry
        hades = _work(db, "Hades").entry
        assert skyrim is not None and hades is not None
        assert skyrim.sessions[1].period is not None
        assert skyrim.sessions[1].period.name == "2024"
        assert hades.sessions[0].period is not None
        assert hades.sessions[0].period.name == "2023"  # not the sheet's 2025
        assert "2022-2024" not in set(db.scalars(select(Period.name)))


def test_backlog_rows_get_no_period_also_on_a_rerun(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any
) -> None:
    """Stage 30 (README §5): a Backlog SESSION has no PERIOD. A Backlog row's ❤️ still lands in
    the sheet's PERIOD (only the favourite names it), and a year with only Backlog rows leaves
    no empty yearly PERIOD behind."""
    book = make_xlsx(
        {
            "2025": [row("Outer Wilds", 2019.0, "PC", "20", 1.0)],
            "2026": [
                row("Celeste", 2018.0, "PC", "8", 3.0, finished=True, rating=4.0),
                row("Hades", 2020.0, "PC", "25", 2.0, favourite="❤️"),
            ],
        }
    )
    run_import(sessions, book, dry_run=False)
    with sessions.begin() as db:
        hades = _work(db, "Hades").entry
        assert hades is not None
        assert hades.sessions[0].status is Status.BACKLOG
        assert hades.sessions[0].period is None
        hearts = list(db.scalars(select(PeriodFavourite)))
        assert [(h.session_id, h.period.name) for h in hearts] == [(hades.sessions[0].id, "2026")]
        assert set(db.scalars(select(Period.name))) == {"2026"}  # no empty "2025"
        # As an older import left it: a Backlog session with its sheet's PERIOD.
        hades.sessions[0].period = db.scalars(select(Period).where(Period.name == "2026")).one()

    report = run_import(sessions, book, dry_run=False)

    with sessions() as db:
        backlog = db.scalars(select(EntrySession).where(EntrySession.status == Status.BACKLOG))
        assert [s.period_id for s in backlog] == [None, None]
        assert _count(db, PeriodFavourite) == 1
    assert report.updated == 1  # Hades lost its PERIOD; the rest is unchanged
