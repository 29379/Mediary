"""Widget sizes, loaded from defaults/dashboards.toml."""

import tomllib
from functools import cache
from importlib import resources

from pydantic import BaseModel, ConfigDict, PositiveInt


class YearInReviewSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    best: PositiveInt
    gaps: PositiveInt


class DashboardSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    top_n: PositiveInt
    max_top_n: PositiveInt
    year_in_review: YearInReviewSettings


@cache
def load_dashboard_settings() -> DashboardSettings:
    text = (
        resources.files("mediary.dashboards")
        .joinpath("defaults/dashboards.toml")
        .read_text("utf-8")
    )
    return DashboardSettings.model_validate(tomllib.loads(text))
