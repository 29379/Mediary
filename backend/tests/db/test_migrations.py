from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect

from mediary.db import NotMigratedError, create_db_engine, database_url, require_migrated
from mediary.db.registry import load_metadata

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    return database_url(tmp_path)


@pytest.fixture
def alembic_config(db_url: str) -> Config:
    config = Config(BACKEND_DIR / "alembic.ini")
    config.set_main_option("sqlalchemy.url", db_url)
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture
def engine(db_url: str) -> Engine:
    return create_db_engine(db_url)


def test_upgrade_creates_every_table(alembic_config: Config, engine: Engine) -> None:
    command.upgrade(alembic_config, "head")

    tables = set(inspect(engine).get_table_names())
    assert set(load_metadata().tables) <= tables
    engine.dispose()


def test_migrations_match_the_models(alembic_config: Config, engine: Engine) -> None:
    command.upgrade(alembic_config, "head")

    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), load_metadata())
    engine.dispose()
    assert diff == []


def test_downgrade_round_trip(alembic_config: Config, engine: Engine) -> None:
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")

    assert set(inspect(engine).get_table_names()) == {"alembic_version"}

    command.upgrade(alembic_config, "head")
    assert "entries" in inspect(engine).get_table_names()
    engine.dispose()


def test_require_migrated_refuses_a_database_behind_head(
    alembic_config: Config, engine: Engine
) -> None:
    with pytest.raises(NotMigratedError, match="not migrated"):
        require_migrated(engine)  # empty database

    command.upgrade(alembic_config, "head")
    require_migrated(engine)

    command.downgrade(alembic_config, "-1")
    with pytest.raises(NotMigratedError, match=r"\(at \d{4}, latest \d{4}\)"):
        require_migrated(engine)
    engine.dispose()
