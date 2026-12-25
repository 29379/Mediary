"""Per-MEDIUM settings loaded from defaults/media.toml."""

import tomllib
from collections.abc import Mapping
from functools import cache
from importlib import resources
from typing import Literal

from pydantic import BaseModel, ConfigDict, PositiveFloat, PositiveInt

from mediary.library.enums import Medium

type Size = tuple[PositiveInt, PositiveInt]


class CoverSizes(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    full: Size
    tile: Size
    thumb: Size


class MediumSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    length_unit: Literal["hours", "pages", "minutes"]
    cover_ratio: Size
    cover_sizes: CoverSizes
    hof_all_time_cap: PositiveInt
    # ❤️ cap per PERIOD = clamp(ceil(played / step), min, max) (ADR-0020).
    hof_period_step: PositiveInt
    hof_period_min: PositiveInt
    hof_period_max: PositiveInt
    # Reading speed, for converting pages to estimated hours (books only).
    pages_per_hour: PositiveFloat | None = None
    # The WORK.details key naming its makers (film directors, game developers), shown as the
    # library's Creator column and on search hits. None = the MEDIUM has none yet.
    creator_detail: str | None = None
    # Whether the MEDIUM's SOURCES search "creator title" well (MusicBrainz does; TMDB and
    # Steam search titles only), so enrichment and imports put the creator in the query.
    search_with_creator: bool = False
    # The WORK.details key with its number of parts (album tracks), shown as the library's
    # Parts column. None = the MEDIUM has none.
    parts_detail: str | None = None
    # The WORK.details key with its number of sections (TV seasons), shown as the library's
    # Sections column. None = the MEDIUM has none.
    sections_detail: str | None = None
    # The unit SESSION PROGRESS is counted in when it isn't the LENGTH unit (TV: episodes,
    # while LENGTH is minutes); its total is the WORK's parts. None = `length_unit`.
    progress_unit: str | None = None


def parse_media_settings(values: dict[str, object]) -> dict[Medium, MediumSettings]:
    unknown = set(values) - set(Medium)
    missing = set(Medium) - set(values)
    if unknown or missing:
        raise ValueError(f"media settings: unknown {sorted(unknown)}, missing {sorted(missing)}")
    return {medium: MediumSettings.model_validate(values[medium]) for medium in Medium}


@cache
def load_media_settings() -> Mapping[Medium, MediumSettings]:
    text = resources.files("mediary.library").joinpath("defaults/media.toml").read_text("utf-8")
    return parse_media_settings(tomllib.loads(text))
