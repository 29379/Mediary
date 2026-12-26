"""The SQLite connection settings (ADR-0027): foreign keys, WAL and a busy timeout."""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

from mediary.db import DB_FILE_NAME, create_db_engine, database_url
from mediary.db.engine import BUSY_TIMEOUT_MS
from mediary.export import backup_database
from mediary.export.backups import backups_dir


def test_every_connection_uses_wal_a_busy_timeout_and_foreign_keys(tmp_path: Path) -> None:
    engine = create_db_engine(database_url(tmp_path))
    try:
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"
            assert connection.execute(text("PRAGMA busy_timeout")).scalar() == BUSY_TIMEOUT_MS
            assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
    finally:
        engine.dispose()


def test_a_backup_of_a_wal_database_is_one_standalone_file(tmp_path: Path) -> None:
    engine = create_db_engine(database_url(tmp_path))
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE t (n INTEGER)"))
            connection.execute(text("INSERT INTO t VALUES (1), (2)"))
        stored = backup_database(tmp_path, keep=5, now=datetime(2026, 12, 26, 12, 0, 0))
    finally:
        engine.dispose()

    assert stored is not None
    copy_path = backups_dir(tmp_path) / stored.name
    with closing(sqlite3.connect(copy_path)) as copy:
        assert copy.execute("PRAGMA journal_mode").fetchone() == ("delete",)
        assert copy.execute("SELECT count(*) FROM t").fetchone() == (2,)
    assert (tmp_path / DB_FILE_NAME).is_file()
