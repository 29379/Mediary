from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.app import create_app
from mediary.config import Settings, load_settings
from mediary.config.settings import REPO_ROOT
from mediary.db import create_db_engine, database_url, session_factory
from mediary.db.registry import load_metadata

REAL_SPREADSHEET = REPO_ROOT / "local_files" / "Gaming backlog.xlsx"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if REAL_SPREADSHEET.is_file():
        return
    skip = pytest.mark.skip(reason=f"{REAL_SPREADSHEET.name} is absent")
    for item in items:
        if "realdata" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings isolated from the real data/ folder and frontend build."""
    return load_settings(tmp_path / "data").model_copy(update={"frontend_dist": tmp_path / "dist"})


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))


@pytest.fixture
def sessions(settings: Settings) -> Iterator[sessionmaker[Session]]:
    """Sessions on a file database (shared across threads) in the isolated data folder."""
    engine = create_db_engine(database_url(settings.data_dir))
    load_metadata().create_all(engine)
    yield session_factory(engine)
    engine.dispose()


@pytest.fixture
def app_client(settings: Settings, sessions: sessionmaker[Session]) -> Iterator[TestClient]:
    """A client with the lifespan running (database open, job worker started)."""
    with TestClient(create_app(settings)) as client:
        yield client
