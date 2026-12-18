from pathlib import Path

import pytest

from tests.imports.side_dataset.workbooks import MakeBosses, bosses_factory


@pytest.fixture
def make_bosses(tmp_path: Path) -> MakeBosses:
    """Write a workbook with the boss items sheet and the dictionary sheet."""
    return bosses_factory(tmp_path)
