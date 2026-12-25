"""Migration 0024 (stage 48, ADR-0023) only adds: `entries.protected` (set on every ENTRY) and
the empty `deleted_entries` table. Every other value of every table is unchanged, and so is
each table's row count. Proved on a fixture database and, when it exists, on a copy of the
owner's real database (`realdata`; the real file is opened read-only and never migrated)."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from mediary.config.settings import REPO_ROOT

BACKEND_DIR = Path(__file__).resolve().parents[2]
REAL_DB = REPO_ROOT / "data" / "mediary.db"

type Tables = dict[str, tuple[list[str], list[tuple[object, ...]]]]


def config_for(db_file: Path) -> Config:
    config = Config(BACKEND_DIR / "alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_file.as_posix()}")
    config.attributes["configure_logger"] = False
    return config


def read_tables(db_file: Path) -> Tables:
    """Every table's columns and rows (all columns, in rowid order)."""
    with sqlite3.connect(db_file) as db:
        names = [
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        tables: Tables = {}
        for name in names:
            cursor = db.execute(f'SELECT * FROM "{name}" ORDER BY rowid')
            columns = [column[0] for column in cursor.description]
            tables[name] = (columns, cursor.fetchall())
    return tables


def without(
    table: tuple[list[str], list[tuple[object, ...]]], column: str
) -> list[tuple[object, ...]]:
    columns, rows = table
    index = columns.index(column)
    return [row[:index] + row[index + 1 :] for row in rows]


def assert_only_added(db_file: Path) -> None:
    """Upgrade 0023 → 0024 on `db_file` and compare everything before and after."""
    before = read_tables(db_file)
    command.upgrade(config_for(db_file), "0024")
    after = read_tables(db_file)

    assert set(after) == set(before) | {"deleted_entries"}
    assert after["deleted_entries"][1] == []
    for name, (columns, rows) in before.items():
        if name == "alembic_version":
            continue
        assert len(after[name][1]) == len(rows), name
        if name == "entries":
            assert after[name][0] == [*columns, "protected"]
            assert without(after[name], "protected") == rows
            assert {row[-1] for row in after[name][1]} <= {1}
        else:
            assert after[name] == (columns, rows), name


def test_0024_only_adds_flags_on_a_fixture_database(tmp_path: Path) -> None:
    db_file = tmp_path / "fixture.db"
    command.upgrade(config_for(db_file), "0023")
    with sqlite3.connect(db_file) as db:
        for number in range(3):
            work, entry = uuid.uuid4().hex, uuid.uuid4().hex
            db.execute(
                "INSERT INTO works (id, created_at, updated_at, medium, original_title, "
                "release_precision, length, details) VALUES (?, '2026-01-01 10:00:00', "
                "'2026-02-02 10:00:00', 'game', ?, 'year', 12.5, '{\"locks\": {}}')",
                (work, f"Game {number}"),
            )
            db.execute(
                "INSERT INTO entries (id, created_at, updated_at, work_id, priority, "
                "custom_fields, hidden_from_friends) VALUES (?, '2026-01-01 10:00:00', "
                "'2026-03-03 10:00:00', ?, 4, '{}', 0)",
                (entry, work),
            )
            db.execute(
                "INSERT INTO sessions (id, created_at, updated_at, entry_id, sequence, status, "
                "start_precision, finish_precision, unsplit, quality, note) VALUES (?, "
                "'2026-01-01 10:00:00', '2026-04-04 10:00:00', ?, 0, 'finished', 'unknown', "
                "'unknown', 0, 8, 'mine')",
                (uuid.uuid4().hex, entry),
            )

    assert_only_added(db_file)

    with sqlite3.connect(db_file) as db:
        assert db.execute("SELECT count(*) FROM entries WHERE protected = 1").fetchone() == (3,)
    command.downgrade(config_for(db_file), "0023")  # down drops only what 0024 added
    assert "protected" not in read_tables(db_file)["entries"][0]


@pytest.mark.realdata
def test_0024_only_adds_flags_on_a_copy_of_the_real_database(tmp_path: Path) -> None:
    if not REAL_DB.is_file():
        pytest.skip("data/mediary.db is absent")
    copy = tmp_path / "real_copy.db"
    source = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)  # read-only
    with sqlite3.connect(copy) as target:
        source.backup(target)
    source.close()
    with sqlite3.connect(copy) as db:
        version = db.execute("SELECT version_num FROM alembic_version").fetchone()
    if version != ("0023",):
        pytest.skip(f"the real database is at {version}, not 0023")

    assert_only_added(copy)
