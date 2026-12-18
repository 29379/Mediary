"""Database snapshots in data/backups/ with SQLite's online backup, keeping the newest N."""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from mediary.db import DB_FILE_NAME, utcnow
from mediary.export.files import FileKind, StoredFile, describe

BACKUPS_DIR = "backups"
BACKUP_FILES = FileKind(prefix="mediary-", suffix=".db")


def backups_dir(data_dir: Path) -> Path:
    return data_dir / BACKUPS_DIR


def backup_database(data_dir: Path, keep: int, now: datetime | None = None) -> StoredFile | None:
    """Snapshot data/mediary.db (safe while the server writes), then delete all but the newest
    `keep` snapshots. Returns None when there is no database yet."""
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
    partial.replace(target)
    prune_backups(folder, keep)
    return describe(target)


def prune_backups(folder: Path, keep: int) -> list[str]:
    """Delete the oldest snapshots beyond `keep`; returns the deleted names."""
    old = BACKUP_FILES.paths(folder)[:-keep] if keep > 0 else BACKUP_FILES.paths(folder)
    for path in old:
        path.unlink()
    return [path.name for path in old]


def list_backups(data_dir: Path) -> list[StoredFile]:
    return BACKUP_FILES.list(backups_dir(data_dir))
