import pytest

from mediary.library.enums import Medium
from mediary.library.media import load_media_settings, parse_media_settings


def test_every_medium_has_settings() -> None:
    settings = load_media_settings()

    assert set(settings) == set(Medium)
    game = settings[Medium.GAME]
    assert game.length_unit == "hours"
    assert game.cover_ratio == (4, 3)
    assert game.cover_sizes.full == (960, 720)
    assert game.cover_sizes.thumb == (120, 90)
    assert (game.hof_all_time_cap, game.hof_period_step) == (10, 4)
    assert (game.hof_period_min, game.hof_period_max) == (1, 10)
    assert settings[Medium.BOOK].pages_per_hour == 40
    assert settings[Medium.ALBUM].cover_ratio == (1, 1)


def test_missing_medium_is_rejected() -> None:
    with pytest.raises(ValueError, match="missing"):
        parse_media_settings({})
