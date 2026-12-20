"""PRIORITY SCORE: estimated_hours * w_length + priority * w_priority - owned * w_owned.

Lower = sooner. Unknown LENGTH uses the medium's median, flagged `?` in the breakdown.
"""

import statistics
from collections.abc import Iterable
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from mediary.library.media import MediumSettings

MINUTES_PER_HOUR = 60


class ScoreWeights(BaseModel):
    """The score weights of a SORT POLICY."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    length: float
    priority: float
    owned: float


@dataclass(frozen=True)
class ScoreBreakdown:
    est_hours: float
    # True when the medium median (or 0 without any known length) stood in: shown as `?`.
    length_estimated: bool
    priority: int
    # True when the entry has no PRIORITY and the configured default stood in.
    priority_estimated: bool
    owned: bool
    length_term: float
    priority_term: float
    owned_term: float

    @property
    def total(self) -> float:
        return self.length_term + self.priority_term - self.owned_term


def estimated_hours(length: float | None, medium: MediumSettings) -> float | None:
    """A WORK's LENGTH (in its medium's unit) as hours: pages ÷ reading speed, minutes ÷ 60."""
    if length is None:
        return None
    match medium.length_unit:
        case "hours":
            return length
        case "minutes":
            return length / MINUTES_PER_HOUR
        case "pages":
            if medium.pages_per_hour is None:
                raise ValueError("a medium measured in pages needs pages_per_hour")
            return length / medium.pages_per_hour


def length_from_hours(hours: float, medium: MediumSettings) -> float:
    """The inverse of `estimated_hours`: hours (as SOURCES give LENGTH) in the medium's unit."""
    match medium.length_unit:
        case "hours":
            return hours
        case "minutes":
            return round(hours * MINUTES_PER_HOUR, 2)
        case "pages":
            if medium.pages_per_hour is None:
                raise ValueError("a medium measured in pages needs pages_per_hour")
            return round(hours * medium.pages_per_hour, 2)


def episodes_length(episodes: int, episode_minutes: float) -> float:
    """A TV show's LENGTH in minutes: episodes * episode runtime."""
    return episodes * episode_minutes


def median_hours(hours: Iterable[float | None]) -> float | None:
    """The median of the known lengths; None when none is known."""
    known = [value for value in hours if value is not None]
    return statistics.median(known) if known else None


def priority_score(
    est_hours: float | None,
    priority: int | None,
    *,
    owned: bool,
    weights: ScoreWeights,
    median: float | None,
    unknown_priority: int,
) -> ScoreBreakdown:
    length_estimated = est_hours is None
    hours = (median if median is not None else 0.0) if est_hours is None else est_hours
    used_priority = unknown_priority if priority is None else priority
    return ScoreBreakdown(
        est_hours=hours,
        length_estimated=length_estimated,
        priority=used_priority,
        priority_estimated=priority is None,
        owned=owned,
        length_term=hours * weights.length,
        priority_term=used_priority * weights.priority,
        owned_term=weights.owned if owned else 0.0,
    )
