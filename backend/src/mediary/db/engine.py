"""SQLite engine and session factory for data/mediary.db."""

from pathlib import Path
from sqlite3 import Connection as SQLiteConnection
from typing import Any

from sqlalchemy import Engine, create_engine, event, inspect
from sqlalchemy.orm import Session, sessionmaker

DB_FILE_NAME = "mediary.db"


def database_url(data_dir: Path) -> str:
    return f"sqlite:///{(data_dir / DB_FILE_NAME).as_posix()}"


def _enable_foreign_keys(dbapi_connection: Any, _: Any) -> None:
    if isinstance(dbapi_connection, SQLiteConnection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_db_engine(url: str) -> Engine:
    """An engine with SQLite foreign keys on. Creates the database folder when needed."""
    if url.startswith("sqlite:///") and url != "sqlite:///:memory:":
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url)
    event.listen(engine, "connect", _enable_foreign_keys)
    return engine


class NotMigratedError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("the database is not migrated: run `uv run alembic upgrade head`")


def require_migrated(engine: Engine) -> None:
    """Raise NotMigratedError unless Alembic has created the schema."""
    if not inspect(engine).has_table("jobs"):
        raise NotMigratedError()


def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
