from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session

from mediary.db import create_db_engine, session_factory
from mediary.db.registry import load_metadata
from tests.dashboards.library_seed import Seeded, seed_library


@pytest.fixture
def db() -> Iterator[Session]:
    """An in-memory database with every table."""
    engine = create_db_engine("sqlite:///:memory:")
    load_metadata().create_all(engine)
    with session_factory(engine)() as session:
        yield session
    engine.dispose()


@pytest.fixture
def seeded(db: Session) -> Seeded:
    return seed_library(db)
