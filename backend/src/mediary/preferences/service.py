"""User preferences: which title comes first and the HALL OF FAME caps (README §5, §11).

Stored as one JSON document; missing values fall back to the defaults (caps: media.toml).
Callers commit; functions only flush.
"""

import logging
from collections.abc import Mapping
from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, PositiveInt, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.hall_of_fame.rules import period_cap
from mediary.library.enums import Medium
from mediary.library.media import MediumSettings, load_media_settings
from mediary.preferences.models import AppSetting

PREFERENCES_KEY = "preferences"


class TitleFirst(StrEnum):
    ORIGINAL = "original"
    POLISH = "polish"


log = logging.getLogger(__name__)
_warned_old_caps: set[str] = set()


class HofCaps(BaseModel):
    """A MEDIUM's caps: the fixed 🏆 cap, and the ❤️ cap rule of `hall_of_fame.rules.period_cap`
    (ceil(played / period_step), kept within [period_min, period_max]; ADR-0020)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    all_time: PositiveInt
    period_step: PositiveInt
    period_min: PositiveInt
    period_max: PositiveInt

    @model_validator(mode="after")
    def _min_within_max(self) -> Self:
        if self.period_min > self.period_max:
            raise ValueError("period_min must not be above period_max")
        return self


class Preferences(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    title_first: TitleFirst = TitleFirst.ORIGINAL
    # Overrides of the media.toml caps; a MEDIUM left out keeps its default.
    hof_caps: dict[Medium, HofCaps] = {}
    # PROTECTED by default (stage 48, ADR-0023): the switch an ENTRY without its own follows;
    # a MEDIUM left out is off, so new entries start unprotected.
    protected_by_default: dict[Medium, bool] = {}

    @field_validator("hof_caps", mode="before")
    @classmethod
    def _drop_fixed_period_caps(cls, value: Any) -> Any:
        """Before stage 45 a MEDIUM's ❤️ cap was one fixed `period` number. It has no step
        equivalent: such an override keeps its 🏆 cap and takes the media.toml ❤️ defaults."""
        if not isinstance(value, dict):
            return value
        result: dict[Any, Any] = {}
        for medium, caps in value.items():
            if isinstance(caps, dict) and "period" in caps:
                if medium not in _warned_old_caps:
                    _warned_old_caps.add(medium)
                    log.warning(
                        "settings: the fixed ❤️ cap %s of %s is no longer used; the period "
                        "cap now follows step / min / max (defaults from media.toml)",
                        caps["period"],
                        medium,
                    )
                defaults = _default_period_fields(Medium(medium))
                caps = {**defaults, **{k: v for k, v in caps.items() if k != "period"}}
            result[medium] = caps
        return result


def _default_period_fields(medium: Medium) -> dict[str, int]:
    settings = load_media_settings()[medium]
    return {
        "period_step": settings.hof_period_step,
        "period_min": settings.hof_period_min,
        "period_max": settings.hof_period_max,
    }


def default_caps(medium: MediumSettings) -> HofCaps:
    return HofCaps(
        all_time=medium.hof_all_time_cap,
        period_step=medium.hof_period_step,
        period_min=medium.hof_period_min,
        period_max=medium.hof_period_max,
    )


def with_all_caps(
    preferences: Preferences, media: Mapping[Medium, MediumSettings] | None = None
) -> Preferences:
    """The preferences with every MEDIUM's caps filled in (what the API shows)."""
    settings = media if media is not None else load_media_settings()
    caps = {
        medium: preferences.hof_caps.get(medium, default_caps(settings[medium]))
        for medium in Medium
    }
    return preferences.model_copy(update={"hof_caps": caps})


def hof_caps(preferences: Preferences, medium: Medium) -> HofCaps:
    return preferences.hof_caps.get(medium) or default_caps(load_media_settings()[medium])


def period_cap_for(caps: HofCaps, played: int) -> int:
    """The ❤️ cap of a PERIOD with `played` distinct played ENTRIES of the MEDIUM."""
    return period_cap(played, caps.period_step, caps.period_min, caps.period_max)


def load_preferences(db: Session) -> Preferences:
    row = db.scalar(select(AppSetting).where(AppSetting.key == PREFERENCES_KEY))
    return Preferences() if row is None else Preferences.model_validate(row.value)


def save_preferences(db: Session, preferences: Preferences) -> Preferences:
    value = preferences.model_dump(mode="json")
    row = db.scalar(select(AppSetting).where(AppSetting.key == PREFERENCES_KEY))
    if row is None:
        db.add(AppSetting(key=PREFERENCES_KEY, value=value))
    else:
        row.value = value
    db.flush()
    return preferences


def display_title(original: str, polish: str | None, preferences: Preferences) -> str:
    """The title shown first: the Polish one when preferred and known."""
    if preferences.title_first is TitleFirst.POLISH and polish:
        return polish
    return original
