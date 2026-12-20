import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from mediary.db import DB_FILE_NAME
from mediary.export import backup_database, list_backups, prune_backups
from mediary.export.backups import backups_dir


def _make_database(data_dir: Path, rows: int) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(data_dir / DB_FILE_NAME)) as db:
        db.execute("CREATE TABLE t (n INTEGER)")
        db.executemany("INSERT INTO t VALUES (?)", [(n,) for n in range(rows)])
        db.commit()


def test_backup_is_a_readable_copy(tmp_path: Path) -> None:
    _make_database(tmp_path, rows=3)

    stored = backup_database(tmp_path, keep=5, now=datetime(2026, 12, 18, 9, 30, 0))

    assert stored is not None
    assert stored.name == "mediary-20261218-093000.db"
    with closing(sqlite3.connect(backups_dir(tmp_path) / stored.name)) as copy:
        assert copy.execute("SELECT count(*) FROM t").fetchone() == (3,)
    assert not list(backups_dir(tmp_path).glob("*.part"))


def test_rotation_keeps_the_newest(tmp_path: Path) -> None:
    _make_database(tmp_path, rows=1)
    start = datetime(2026, 12, 1, 8, 0, 0)

    for day in range(5):
        backup_database(tmp_path, keep=3, now=start + timedelta(days=day))

    assert [b.name for b in list_backups(tmp_path)] == [
        "mediary-20261205-080000.db",
        "mediary-20261204-080000.db",
        "mediary-20261203-080000.db",
    ]


def test_same_second_backups_get_a_counter_and_rotate_in_order(tmp_path: Path) -> None:
    _make_database(tmp_path, rows=1)
    now = datetime(2026, 12, 18, 9, 0, 0)

    names = [backup_database(tmp_path, keep=10, now=now) for _ in range(3)]

    assert [n.name for n in names if n] == [
        "mediary-20261218-090000.db",
        "mediary-20261218-090000-2.db",
        "mediary-20261218-090000-3.db",
    ]
    assert prune_backups(backups_dir(tmp_path), keep=1) == [
        "mediary-20261218-090000.db",
        "mediary-20261218-090000-2.db",
    ]


def test_other_files_are_left_alone(tmp_path: Path) -> None:
    _make_database(tmp_path, rows=1)
    folder = backups_dir(tmp_path)
    folder.mkdir()
    (folder / "keep-me.txt").write_text("x", encoding="utf-8")

    backup_database(tmp_path, keep=1, now=datetime(2026, 12, 18))
    backup_database(tmp_path, keep=1, now=datetime(2026, 12, 19))

    assert sorted(p.name for p in folder.iterdir()) == ["keep-me.txt", "mediary-20261219-000000.db"]


def test_no_database_no_backup(tmp_path: Path) -> None:
    assert backup_database(tmp_path, keep=3) is None
    assert list_backups(tmp_path) == []


def test_prune_counts_only_its_own_timestamped_names(tmp_path: Path) -> None:
    """K.12: one tier list's PNGs never prune another's whose name starts the same."""
    from mediary.export.files import FileKind

    for name in (
        "tierlist-a-20261201-000000.png",
        "tierlist-a-20261202-000000.png",
        "tierlist-a-b-20261203-000000.png",
    ):
        (tmp_path / name).write_bytes(b"x")

    deleted = FileKind("tierlist-a-", ".png").prune(tmp_path, keep=1)

    assert deleted == ["tierlist-a-20261201-000000.png"]
    assert (tmp_path / "tierlist-a-b-20261203-000000.png").exists()
