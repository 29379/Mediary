from pathlib import Path

import pytest
from pydantic import ValidationError

from mediary.config import load_settings
from mediary.config.settings import merge


def test_defaults_without_local_file(tmp_path: Path) -> None:
    settings = load_settings(tmp_path)

    assert settings.server.port == 8765
    assert settings.keys.rawg == ""
    assert settings.data_dir == tmp_path


def test_local_file_overrides_defaults(tmp_path: Path) -> None:
    (tmp_path / "config.local.toml").write_text(
        '[server]\nport = 9000\n[keys]\nrawg = "abc"\n', encoding="utf-8"
    )

    settings = load_settings(tmp_path)

    assert settings.server.port == 9000
    assert settings.server.host == "127.0.0.1"
    assert settings.keys.rawg == "abc"


def test_unknown_key_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "config.local.toml").write_text("[keys]\nrwag = 'typo'\n", encoding="utf-8")

    with pytest.raises(ValidationError):
        load_settings(tmp_path)


def test_merge_does_not_mutate_inputs() -> None:
    base = {"a": {"x": 1, "y": 2}}

    assert merge(base, {"a": {"y": 3}}) == {"a": {"x": 1, "y": 3}}
    assert base == {"a": {"x": 1, "y": 2}}


def test_backups_keep_default_and_minimum(tmp_path: Path) -> None:
    assert load_settings(tmp_path).backups.keep == 10
    (tmp_path / "config.local.toml").write_text("[backups]\nkeep = 0\n", encoding="utf-8")

    with pytest.raises(ValidationError):
        load_settings(tmp_path)
