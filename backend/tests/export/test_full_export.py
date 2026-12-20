import csv
import io
import json
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, Engine, func, select
from sqlalchemy.orm import Session

from mediary.db import create_db_engine, database_url, session_factory
from mediary.db.registry import load_metadata
from mediary.export import list_exports, write_full_export
from mediary.export.full_export import csv_safe, exports_dir
from mediary.library.models import EntrySession
from tests.dashboards.library_seed import seed_library

NOTE = 'Private thought: ząb, łódź & "quotes"'


def _seeded_engine(data_dir: Path) -> Engine:
    engine = create_db_engine(database_url(data_dir))
    load_metadata().create_all(engine)
    with session_factory(engine).begin() as db:
        seeded = seed_library(db)
        session = db.get(EntrySession, seeded.sessions["Alpha"])
        assert session is not None
        session.note = NOTE
    return engine


def _counts(engine: Engine) -> dict[str, int]:
    with Session(engine) as db:
        return {
            table.name: db.scalar(select(func.count()).select_from(table)) or 0
            for table in load_metadata().sorted_tables
        }


def _load(engine: Engine, document: dict[str, Any]) -> None:
    """Load an export into a fresh database the way an outside tool would: raw values."""
    metadata = load_metadata()
    with engine.begin() as connection:
        for table in metadata.sorted_tables:
            json_columns = {c.name for c in table.columns if isinstance(c.type, JSON)}
            for row in document["tables"][table.name]:
                values = {
                    k: json.dumps(v) if k in json_columns and v is not None else v
                    for k, v in row.items()
                }
                columns = ", ".join(f'"{k}"' for k in values)
                marks = ", ".join("?" for _ in values)
                connection.exec_driver_sql(
                    f'INSERT INTO "{table.name}" ({columns}) VALUES ({marks})',
                    tuple(values.values()),
                )


def test_export_round_trip(tmp_path: Path) -> None:
    source = _seeded_engine(tmp_path / "data")
    try:
        stored = write_full_export(source, tmp_path / "data", 10, now=datetime(2026, 12, 18, 12, 0))
        expected = _counts(source)
    finally:
        source.dispose()

    assert stored.name == "mediary-export-20261218-120000.zip"
    with zipfile.ZipFile(exports_dir(tmp_path / "data") / stored.name) as archive:
        document = json.loads(archive.read("mediary.json"))
        csv_names = {n for n in archive.namelist() if n.startswith("csv/")}
        sessions_csv = archive.read("csv/sessions.csv").decode("utf-8-sig")

    assert document["format"] == "mediary-full-export"
    assert document["format_version"] == 1
    assert csv_names == {f"csv/{name}.csv" for name in expected}
    assert sum(expected.values()) > 0
    # Private fields are in the export.
    assert NOTE in [row["note"] for row in document["tables"]["sessions"]]
    csv_rows = list(csv.DictReader(io.StringIO(sessions_csv)))
    assert len(csv_rows) == expected["sessions"]
    assert NOTE in [row["note"] for row in csv_rows]

    fresh = create_db_engine(database_url(tmp_path / "fresh"))
    try:
        load_metadata().create_all(fresh)
        _load(fresh, document)
        assert _counts(fresh) == expected
        with session_factory(fresh)() as db:
            notes = db.scalars(select(EntrySession.note)).all()
        assert NOTE in notes
    finally:
        fresh.dispose()


def test_exports_are_listed_newest_first(tmp_path: Path) -> None:
    engine = _seeded_engine(tmp_path)
    try:
        write_full_export(engine, tmp_path, 10, now=datetime(2026, 12, 17))
        write_full_export(engine, tmp_path, 10, now=datetime(2026, 12, 18))
    finally:
        engine.dispose()

    assert [e.name for e in list_exports(tmp_path)] == [
        "mediary-export-20261218-000000.zip",
        "mediary-export-20261217-000000.zip",
    ]


def test_only_the_newest_exports_are_kept(tmp_path: Path) -> None:
    """K.12: exports no longer pile up."""
    engine = _seeded_engine(tmp_path)
    try:
        for day in (16, 17, 18):
            write_full_export(engine, tmp_path, 2, now=datetime(2026, 12, day))
    finally:
        engine.dispose()

    assert [e.name for e in list_exports(tmp_path)] == [
        "mediary-export-20261218-000000.zip",
        "mediary-export-20261217-000000.zip",
    ]


def test_csv_cells_that_excel_would_run_are_prefixed(tmp_path: Path) -> None:
    engine = _seeded_engine(tmp_path)
    formula = '=HYPERLINK("http://evil.example","x")'
    with session_factory(engine).begin() as db:
        session = db.scalars(select(EntrySession)).first()
        assert session is not None
        session.note = formula
    stored = write_full_export(engine, tmp_path, keep=5, now=datetime(2026, 12, 20, 10, 0, 0))
    engine.dispose()

    with zipfile.ZipFile(exports_dir(tmp_path) / stored.name) as archive:
        document = json.loads(archive.read("mediary.json"))
        text = archive.read("csv/sessions.csv").decode("utf-8-sig")
    notes = [row["note"] for row in csv.DictReader(io.StringIO(text))]

    assert "'" + formula in notes
    assert formula not in notes
    assert formula in [row["note"] for row in document["tables"]["sessions"]]


def test_csv_safe() -> None:
    for text in ("=1+1", "+1", "-1", "@SUM(A1)", "\tx", "\rx"):
        assert csv_safe(text) == "'" + text
    for text in ("Outer Wilds", "1-2", "", "'quoted"):
        assert csv_safe(text) == text
