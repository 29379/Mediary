from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mediary.app import create_app
from mediary.config import Settings, load_settings
from mediary.config.settings import REPO_ROOT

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
