"""Widget sizes, loaded from defaults/dashboards.toml."""

import tomllib
from functools import cache
from importlib import resources

from pydantic import BaseModel, ConfigDict, Field, PositiveInt


class YearInReviewSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    best: PositiveInt
    gaps: PositiveInt


class DashboardSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    top_n: PositiveInt
    max_top_n: PositiveInt
    # Top-N per release year: the quality share s of the blend when the widget sends none.
    top_quality_share: float = Field(ge=0, le=1)
    year_in_review: YearInReviewSettings


@cache
def load_dashboard_settings() -> DashboardSettings:
    text = (
        resources.files("mediary.dashboards")
        .joinpath("defaults/dashboards.toml")
        .read_text("utf-8")
    )
    return DashboardSettings.model_validate(tomllib.loads(text))
