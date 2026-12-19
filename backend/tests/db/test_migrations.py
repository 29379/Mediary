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


def test_0009_adds_library_order_and_moves_spreadsheet_defaults(
    alembic_config: Config, engine: Engine
) -> None:
    """S9.1: the new default policy, with the weights the user tuned on the old one."""
    import json

    from sqlalchemy import text

    from mediary.sorting.settings import load_sort_defaults

    command.upgrade(alembic_config, "0008")
    old_config = {
        "groups": [],
        "sort": [{"key": "score", "descending": False}],
        "weights": {"length": 0.2, "priority": 1.5, "owned": 0.0},
    }
    with engine.begin() as connection:
        for policy_id, name in [("a" * 32, "Spreadsheet order"), ("b" * 32, "Mine")]:
            connection.execute(
                text(
                    "INSERT INTO sort_policies (id, name, config, created_at, updated_at)"
                    " VALUES (:id, :name, :config, '2026-01-01', '2026-01-01')"
                ),
                {"id": policy_id, "name": name, "config": json.dumps(old_config)},
            )
        for scope, policy_id in [("all", "a" * 32), ("game", "a" * 32), ("film", "b" * 32)]:
            connection.execute(
                text(
                    "INSERT INTO sort_policy_defaults (id, scope, policy_id, created_at,"
                    " updated_at) VALUES (:id, :scope, :policy, '2026-01-01', '2026-01-01')"
                ),
                {"id": scope.ljust(32, "0"), "scope": scope, "policy": policy_id},
            )

    command.upgrade(alembic_config, "head")
    with engine.connect() as connection:
        new_id, raw = connection.execute(
            text("SELECT id, config FROM sort_policies WHERE name = 'Library order'")
        ).one()
        scopes = dict(
            connection.execute(text("SELECT scope, policy_id FROM sort_policy_defaults")).all()
        )
    config = json.loads(raw)
    assert scopes == {"all": new_id, "game": new_id, "film": "b" * 32}
    assert config["weights"]["length"] == 0.2  # carried over
    [seeded] = [spec for spec in load_sort_defaults().policy if spec.name == "Library order"]
    assert config["groups"] == seeded.config().model_dump(mode="json")["groups"]
    assert config["groups"][0]["key"] == "in_progress"

    command.downgrade(alembic_config, "0008")
    with engine.connect() as connection:
        scopes = dict(
            connection.execute(text("SELECT scope, policy_id FROM sort_policy_defaults")).all()
        )
        names = set(connection.execute(text("SELECT name FROM sort_policies")).scalars())
    assert scopes == {"all": "a" * 32, "game": "a" * 32, "film": "b" * 32}
    assert names == {"Spreadsheet order", "Mine"}
    engine.dispose()
