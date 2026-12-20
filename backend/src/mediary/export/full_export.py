"""FULL EXPORT: every table, Private fields included, as JSON plus a CSV per table, zipped
into data/exports/. Values are written as SQLite stores them (UUIDs as 32 hex digits, times
as ISO text, ratings as 1-10 half stars), so nothing is lost; JSON columns become JSON."""

import csv
import io
import json
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, Connection, Engine, Table, inspect

from mediary import __version__
from mediary.db import utcnow
from mediary.db.registry import load_metadata
from mediary.export.files import FileKind, StoredFile, describe

EXPORTS_DIR = "exports"
EXPORT_FILES = FileKind(prefix="mediary-export-", suffix=".zip")
FORMAT = "mediary-full-export"
FORMAT_VERSION = 1
JSON_NAME = "mediary.json"

ABOUT = """Mediary FULL EXPORT

mediary.json  every table: {"tables": {"<table>": [{"<column>": value, ...}, ...]}}
csv/*.csv     the same rows, one file per table (UTF-8; JSON columns as JSON text;
              an empty cell can mean an empty text or no value, mediary.json tells them apart;
              a text starting with = + - @, tab or CR gets a leading ' so Excel shows it as
              text, not a formula; mediary.json has the exact text)

Values are as stored: ids are UUIDs as 32 hex digits, times are naive UTC,
ratings are 1-10 (half stars x 2). Private fields (e.g. the thoughts notes) are included.
"""

Row = dict[str, Any]


def exports_dir(data_dir: Path) -> Path:
    return data_dir / EXPORTS_DIR


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _read_table(connection: Connection, table: Table) -> list[Row]:
    names = [column.name for column in table.columns]
    json_columns = {column.name for column in table.columns if isinstance(column.type, JSON)}
    order = ", ".join(_quote(column.name) for column in table.primary_key.columns)
    statement = f"SELECT {', '.join(_quote(name) for name in names)} FROM {_quote(table.name)}"
    if order:
        statement += f" ORDER BY {order}"
    rows: list[Row] = []
    for values in connection.exec_driver_sql(statement):
        row = dict(zip(names, values, strict=True))
        for name in json_columns:
            if isinstance(row[name], str):
                row[name] = json.loads(row[name])
        rows.append(row)
    return rows


def _schema_revision(connection: Connection) -> str | None:
    if not inspect(connection).has_table("alembic_version"):
        return None
    value = connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
    return str(value) if value is not None else None


def collect_export(engine: Engine, now: datetime) -> dict[str, Any]:
    """The whole export document, read in one transaction (a consistent snapshot)."""
    metadata = load_metadata()
    with engine.connect() as connection:
        tables = {table.name: _read_table(connection, table) for table in metadata.sorted_tables}
        revision = _schema_revision(connection)
    return {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "app_version": __version__,
        "schema_revision": revision,
        "exported_at": now.isoformat(timespec="seconds"),
        "tables": tables,
    }


# A text cell starting with one of these is a formula to Excel; the CSVs prefix it with `'`
# (the JSON stays exact).
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(text: str) -> str:
    return "'" + text if text.startswith(FORMULA_STARTS) else text


def _csv_cell(value: Any) -> Any:
    if isinstance(value, dict | list):
        return csv_safe(json.dumps(value, ensure_ascii=False))
    if isinstance(value, str):
        return csv_safe(value)
    return value


def table_csv(rows: list[Row], columns: list[str]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_csv_cell(row[name]) for name in columns])
    return buffer.getvalue()


def write_full_export(
    engine: Engine, data_dir: Path, keep: int, now: datetime | None = None
) -> StoredFile:
    """Write `data/exports/mediary-export-<time>.zip`, keep the newest `keep` (K.12) and
    describe the new one."""
    now = now or utcnow()
    document = collect_export(engine, now)
    folder = exports_dir(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    target = EXPORT_FILES.new_path(folder, now)
    partial = target.with_name(target.name + ".part")
    columns = {
        name: [c.name for c in table.columns] for name, table in load_metadata().tables.items()
    }
    with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.txt", ABOUT)
        archive.writestr(JSON_NAME, json.dumps(document, ensure_ascii=False, indent=1))
        for name, rows in document["tables"].items():
            # utf-8-sig: Excel reads the BOM and shows Polish letters correctly.
            archive.writestr(f"csv/{name}.csv", table_csv(rows, columns[name]).encode("utf-8-sig"))
    partial.replace(target)
    EXPORT_FILES.prune(folder, keep)
    return describe(target)


def list_exports(data_dir: Path) -> list[StoredFile]:
    return EXPORT_FILES.list(exports_dir(data_dir))


def find_export(data_dir: Path, name: str) -> Path | None:
    return EXPORT_FILES.find(exports_dir(data_dir), name)
