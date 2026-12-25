"""Migration 0025 (stage 49, ADR-0025): a ❤️ row whose SESSION is in another PERIOD leaves it.
It moves along for a 🏆 ENTRY (unless that ENTRY already has a ❤️ there), else it is deleted.
Rows of sessions with no PERIOD stay, and touched lists are renumbered. Also checked on a copy of
the owner's real database (`realdata`; the real file is opened read-only and never migrated)."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command

from tests.db.test_0024_protected import REAL_DB, config_for, read_tables

STAMP = "'2026-01-01 10:00:00', '2026-01-01 10:00:00'"
STRAY = (
    "SELECT count(*) FROM hof_period_favourites f JOIN sessions s ON s.id = f.session_id"
    " WHERE s.period_id IS NOT NULL AND s.period_id <> f.period_id"
)


def _id() -> str:
    return uuid.uuid4().hex


def _entry(db: sqlite3.Connection, title: str) -> str:
    work, entry = _id(), _id()
    db.execute(
        "INSERT INTO works (id, created_at, updated_at, medium, original_title, "
        f"release_precision, details) VALUES (?, {STAMP}, 'game', ?, 'year', '{{}}')",
        (work, title),
    )
    db.execute(
        "INSERT INTO entries (id, created_at, updated_at, work_id, custom_fields, "
        f"hidden_from_friends) VALUES (?, {STAMP}, ?, '{{}}', 0)",
        (entry, work),
    )
    return entry


def _session(
    db: sqlite3.Connection,
    entry: str,
    period: str | None,
    sequence: int = 0,
    status: str = "finished",
) -> str:
    session = _id()
    db.execute(
        "INSERT INTO sessions (id, created_at, updated_at, entry_id, sequence, status, "
        f"start_precision, finish_precision, unsplit, period_id) VALUES (?, {STAMP}, ?, ?, ?, "
        "'unknown', 'unknown', 0, ?)",
        (session, entry, sequence, status, period),
    )
    return session


def _heart(db: sqlite3.Connection, period: str, session: str, position: int) -> None:
    db.execute(
        "INSERT INTO hof_period_favourites (id, created_at, updated_at, period_id, medium, "
        f"session_id, position) VALUES (?, {STAMP}, ?, 'game', ?, ?)",
        (_id(), period, session, position),
    )


def _hearts(db: sqlite3.Connection) -> list[tuple[str, str, int]]:
    """(period name, title, position) of every ❤️, in list order."""
    return db.execute(
        "SELECT p.name, w.original_title, f.position FROM hof_period_favourites f"
        " JOIN periods p ON p.id = f.period_id JOIN sessions s ON s.id = f.session_id"
        " JOIN entries e ON e.id = s.entry_id JOIN works w ON w.id = e.work_id"
        " ORDER BY p.name, f.position"
    ).fetchall()


def test_0025_moves_or_removes_stray_hearts(tmp_path: Path) -> None:
    db_file = tmp_path / "fixture.db"
    command.upgrade(config_for(db_file), "0024")
    with sqlite3.connect(db_file) as db:
        y2023, y2024 = _id(), _id()
        for period, name in ((y2023, "2023"), (y2024, "2024")):
            db.execute(
                "INSERT INTO periods (id, name, kind, created_at, updated_at) "
                f"VALUES (?, ?, 'yearly', {STAMP})",
                (period, name),
            )
        plain, trophy, kept, backlog, twice, there = (
            _entry(db, title) for title in ("Plain", "Trophy", "Kept", "Backlog", "Twice", "There")
        )
        for position, entry in enumerate((trophy, twice)):
            db.execute(
                "INSERT INTO hof_all_time (id, created_at, updated_at, medium, entry_id, "
                f"position) VALUES (?, {STAMP}, 'game', ?, ?)",
                (_id(), entry, position),
            )
        # 2023's list: Plain and Trophy moved to 2024, Kept still in 2023, Backlog has no
        # PERIOD, Twice moved to 2024 where its other session already holds the ❤️.
        _heart(db, y2023, _session(db, plain, y2024), 0)
        _heart(db, y2023, _session(db, trophy, y2024), 1)
        _heart(db, y2023, _session(db, kept, y2023), 2)
        _heart(db, y2023, _session(db, backlog, None, status="backlog"), 3)
        _heart(db, y2023, _session(db, twice, y2024, sequence=1), 4)
        _heart(db, y2024, _session(db, there, y2024), 0)
        _heart(db, y2024, _session(db, twice, y2024, sequence=0), 1)

    command.upgrade(config_for(db_file), "0025")

    with sqlite3.connect(db_file) as db:
        assert _hearts(db) == [
            ("2023", "Kept", 0),
            ("2023", "Backlog", 1),
            ("2024", "There", 0),
            ("2024", "Twice", 1),
            ("2024", "Trophy", 2),
        ]
        assert db.execute(STRAY).fetchone() == (0,)
    command.downgrade(config_for(db_file), "0024")  # down changes nothing


@pytest.mark.realdata
def test_0025_on_a_copy_of_the_real_database(tmp_path: Path) -> None:
    if not REAL_DB.is_file():
        pytest.skip("data/mediary.db is absent")
    copy = tmp_path / "real_copy.db"
    source = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)  # read-only
    with sqlite3.connect(copy) as target:
        source.backup(target)
    source.close()
    with sqlite3.connect(copy) as db:
        version = db.execute("SELECT version_num FROM alembic_version").fetchone()
    if version != ("0024",):
        pytest.skip(f"the real database is at {version}, not 0024")
    before = read_tables(copy)

    command.upgrade(config_for(copy), "0025")

    after = read_tables(copy)
    with sqlite3.connect(copy) as db:
        assert db.execute(STRAY).fetchone() == (0,)
    for name, table in before.items():
        if name not in {"alembic_version", "hof_period_favourites", "tombstones"}:
            assert after[name] == table, name
    removed = len(before["hof_period_favourites"][1]) - len(after["hof_period_favourites"][1])
    assert removed >= 0
    # Each deleted ❤️ leaves a TOMBSTONE (ADR-0019 trigger), so friends drop it too.
    columns, rows = after["tombstones"]
    added = rows[len(before["tombstones"][1]) :]
    assert rows[: len(before["tombstones"][1])] == before["tombstones"][1]
    assert len(added) == removed
    assert {row[columns.index("kind")] for row in added} <= {"period_favourite"}
