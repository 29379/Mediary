"""SQLite engine and session factory for data/mediary.db."""

from pathlib import Path
from sqlite3 import Connection as SQLiteConnection
from typing import Any

from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event, inspect
from sqlalchemy.orm import Session, sessionmaker

from mediary.config.settings import REPO_ROOT

DB_FILE_NAME = "mediary.db"
MIGRATIONS_DIR = REPO_ROOT / "backend" / "alembic"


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
    def __init__(self, detail: str = "") -> None:
        super().__init__(
            f"the database is not migrated{detail}: run `uv run alembic upgrade head` in backend/"
        )


def migration_heads() -> set[str]:
    return set(ScriptDirectory(str(MIGRATIONS_DIR)).get_heads())


def require_migrated(engine: Engine) -> None:
    """Raise NotMigratedError unless the database is at the latest Alembic revision.

    A database without an `alembic_version` table (only test databases built with
    `create_all`) passes when the schema exists."""
    if not inspect(engine).has_table("alembic_version"):
        if not inspect(engine).has_table("jobs"):
            raise NotMigratedError()
        return
    with engine.connect() as connection:
        current = set(MigrationContext.configure(connection).get_current_heads())
    heads = migration_heads()
    if current != heads:
        at = ", ".join(sorted(current)) or "none"
        raise NotMigratedError(f" (at {at}, latest {', '.join(sorted(heads))})")


def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
