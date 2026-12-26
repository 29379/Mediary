"""Database snapshots in data/backups/ with SQLite's online backup, keeping the newest N."""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from mediary.db import DB_FILE_NAME, utcnow
from mediary.export.files import FileKind, StoredFile, describe

BACKUPS_DIR = "backups"
BACKUP_FILES = FileKind(prefix="mediary-", suffix=".db")
CORRUPT_SUFFIX = ".corrupt.db"


class BackupCorruptError(Exception):
    """The new snapshot failed `PRAGMA integrity_check`. It was kept as `*.corrupt.db`, outside
    the rotation, and no older snapshot was deleted."""

    def __init__(self, stored: StoredFile, problem: str) -> None:
        super().__init__(
            f"the new backup {stored.name} failed its integrity check ({problem}); the database "
            "may be damaged: older backups were kept, restore one or check data/mediary.db"
        )
        self.stored = stored
        self.problem = problem


def integrity_problem(path: Path) -> str | None:
    """None when SQLite's integrity check passes, else its first finding."""
    try:
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as db:
            rows = db.execute("PRAGMA integrity_check").fetchall()
    except sqlite3.DatabaseError as error:
        return str(error)
    findings = [str(row[0]) for row in rows]
    return None if findings == ["ok"] else findings[0]


def backups_dir(data_dir: Path) -> Path:
    return data_dir / BACKUPS_DIR


def backup_database(data_dir: Path, keep: int, now: datetime | None = None) -> StoredFile | None:
    """Snapshot data/mediary.db (safe while the server writes), check the snapshot's
    integrity, then delete all but the newest `keep` snapshots. Returns None when there is no
    database yet; raises `BackupCorruptError` (deleting nothing) when the check fails."""
    database = data_dir / DB_FILE_NAME
    if not database.is_file():
        return None
    folder = backups_dir(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    target = BACKUP_FILES.new_path(folder, now or utcnow())
    partial = target.with_name(target.name + ".part")
    with (
        closing(sqlite3.connect(database)) as source,
        closing(sqlite3.connect(partial)) as copy,
    ):
        source.backup(copy)
        # The live database runs in WAL (ADR-0027); a snapshot stays one standalone file.
        copy.execute("PRAGMA journal_mode=DELETE")
    problem = integrity_problem(partial)
    if problem is not None:
        corrupt = target.with_name(target.name.removesuffix(BACKUP_FILES.suffix) + CORRUPT_SUFFIX)
        partial.replace(corrupt)
        raise BackupCorruptError(describe(corrupt), problem)
    partial.replace(target)
    prune_backups(folder, keep)
    return describe(target)


def prune_backups(folder: Path, keep: int) -> list[str]:
    """Delete the oldest snapshots beyond `keep`; returns the deleted names."""
    return BACKUP_FILES.prune(folder, keep)


def list_backups(data_dir: Path) -> list[StoredFile]:
    return BACKUP_FILES.list(backups_dir(data_dir))
