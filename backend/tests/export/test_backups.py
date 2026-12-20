import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from mediary.db import DB_FILE_NAME
from mediary.export import BackupCorruptError, backup_database, backups, list_backups, prune_backups
from mediary.export.backups import backups_dir, integrity_problem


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


def _corrupt(database: Path) -> None:
    """Overwrite the middle of a multi-page database (its table's b-tree pages)."""
    with closing(sqlite3.connect(database)) as db:
        db.execute("CREATE TABLE big (n INTEGER PRIMARY KEY, text TEXT)")
        db.execute("CREATE INDEX big_text ON big (text)")
        db.executemany("INSERT INTO big VALUES (?, ?)", [(n, f"row {n}" * 20) for n in range(3000)])
        db.commit()
    data = bytearray(database.read_bytes())
    for offset in range(len(data) // 3, len(data) // 3 * 2, 4096):
        data[offset + 8 : offset + 200] = b"\xff" * 192
    database.write_bytes(bytes(data))


def test_a_corrupted_database_fails_the_integrity_check(tmp_path: Path) -> None:
    good = tmp_path / "good.db"
    with closing(sqlite3.connect(good)) as db:
        db.execute("CREATE TABLE t (n INTEGER)")
        db.commit()
    bad = tmp_path / "bad.db"
    with closing(sqlite3.connect(bad)) as db:
        db.execute("CREATE TABLE t (n INTEGER)")
        db.commit()
    _corrupt(bad)

    assert integrity_problem(good) is None
    assert integrity_problem(bad) is not None


def test_a_failed_snapshot_is_kept_as_corrupt_and_nothing_rotates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_database(tmp_path, rows=3)
    start = datetime(2026, 12, 18, 9, 0, 0)
    for minute in range(2):
        backup_database(tmp_path, keep=2, now=start + timedelta(minutes=minute))
    monkeypatch.setattr(backups, "integrity_problem", lambda _: "page 3: btree damaged")

    with pytest.raises(BackupCorruptError, match="page 3") as error:
        backup_database(tmp_path, keep=2, now=start + timedelta(minutes=5))

    assert error.value.stored.name == "mediary-20261218-090500.corrupt.db"
    names = sorted(path.name for path in backups_dir(tmp_path).iterdir())
    assert names == [
        "mediary-20261218-090000.db",
        "mediary-20261218-090100.db",
        "mediary-20261218-090500.corrupt.db",
    ]
    # The next good snapshot rotates the good ones; the corrupt one is never pruned.
    monkeypatch.undo()
    backup_database(tmp_path, keep=2, now=start + timedelta(minutes=6))
    names = sorted(path.name for path in backups_dir(tmp_path).iterdir())
    assert names == [
        "mediary-20261218-090100.db",
        "mediary-20261218-090500.corrupt.db",
        "mediary-20261218-090600.db",
    ]
