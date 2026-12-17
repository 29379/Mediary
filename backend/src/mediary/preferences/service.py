"""User preferences: which title comes first and the HALL OF FAME caps (README §5, §11).

Stored as one JSON document; missing values fall back to the defaults (caps: media.toml).
Callers commit; functions only flush.
"""

from collections.abc import Mapping
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, PositiveInt
from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.library.enums import Medium
from mediary.library.media import MediumSettings, load_media_settings
from mediary.preferences.models import AppSetting

PREFERENCES_KEY = "preferences"


class TitleFirst(StrEnum):
    ORIGINAL = "original"
    POLISH = "polish"


class HofCaps(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    all_time: PositiveInt
    period: PositiveInt


class Preferences(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    title_first: TitleFirst = TitleFirst.ORIGINAL
    # Overrides of the media.toml caps; a MEDIUM left out keeps its default.
    hof_caps: dict[Medium, HofCaps] = {}


def default_caps(medium: MediumSettings) -> HofCaps:
    return HofCaps(all_time=medium.hof_all_time_cap, period=medium.hof_period_cap)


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
