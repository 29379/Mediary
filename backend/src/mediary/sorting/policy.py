"""SORT POLICY: ordered group rules, then sort keys, plus the score weights (README §5).

`sort_items` is pure. It takes plain `SortItem`s (stage 10 builds them from the database) and
returns the groups in policy order, each with its items ordered and their score breakdowns.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mediary.library.enums import DatePrecision, Medium, Status
from mediary.library.media import MediumSettings, load_media_settings
from mediary.sorting.score import ScoreBreakdown, ScoreWeights, estimated_hours, median_hours
from mediary.sorting.score import priority_score as compute_score

OTHER_GROUP_KEY = "other"
OTHER_GROUP_LABEL = "Other"


class HofTier(StrEnum):
    ALL_TIME = "all_time"  # on the medium's ALL-TIME LIST (🏆)
    PERIOD = "period"  # among any PERIOD's FAVOURITES (❤️)


class SortField(StrEnum):
    SCORE = "score"
    QUALITY = "quality"
    ENJOYMENT = "enjoyment"
    TITLE = "title"
    RELEASE_YEAR = "release_year"
    FINISH_DATE = "finish_date"
    ADDED_DATE = "added_date"


class GroupRule(BaseModel):
    """A group. An item matches when every condition the rule sets holds (unset = any)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(min_length=1)
    label: str = Field(min_length=1)
    hof_tier: HofTier | None = None
    status: tuple[Status, ...] | None = None
    unreleased: bool | None = None
    pinned: bool | None = None


class SortKey(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    key: SortField
    descending: bool = False


class SortPolicyConfig(BaseModel):
    """What a SORT POLICY stores (as JSON)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    groups: tuple[GroupRule, ...]
    sort: tuple[SortKey, ...]
    weights: ScoreWeights

    @model_validator(mode="after")
    def _unique_group_keys(self) -> Self:
        keys = [group.key for group in self.groups]
        if len(set(keys)) != len(keys) or OTHER_GROUP_KEY in keys:
            raise ValueError(f"group keys must be unique and not {OTHER_GROUP_KEY!r}")
        return self


@dataclass(frozen=True)
class SortItem:
    """What sorting needs to know about one ENTRY."""

    entry_id: uuid.UUID
    medium: Medium
    title: str
    release_date: date | None
    release_precision: DatePrecision
    length: float | None  # in the medium's unit
    priority: int | None
    owned: bool
    status: Status  # the latest SESSION's
    quality: int | None  # representative ratings, 1-10
    enjoyment: int | None
    finish_date: date | None
    added: datetime
    all_time: bool = False
    period_favourite: bool = False
    pin_position: int | None = None


@dataclass(frozen=True)
class SortedItem:
    item: SortItem
    breakdown: ScoreBreakdown


@dataclass(frozen=True)
class Group:
    key: str
    label: str
    items: tuple[SortedItem, ...]


def release_year(item: SortItem) -> int | None:
    if item.release_date is None or item.release_precision is DatePrecision.UNKNOWN:
        return None
    return item.release_date.year


def is_unreleased(item: SortItem, today: date) -> bool:
    """UNRELEASED: the release date is unknown or lies after `today`, at its precision."""
    released = item.release_date
    if released is None or item.release_precision is DatePrecision.UNKNOWN:
        return True
    if item.release_precision is DatePrecision.YEAR:
        return released.year > today.year
    if item.release_precision is DatePrecision.MONTH:
        return (released.year, released.month) > (today.year, today.month)
    return released > today


def matches(rule: GroupRule, item: SortItem, today: date) -> bool:
    if rule.hof_tier is HofTier.ALL_TIME and not item.all_time:
        return False
    if rule.hof_tier is HofTier.PERIOD and not item.period_favourite:
        return False
    if rule.status is not None and item.status not in rule.status:
        return False
    if rule.unreleased is not None and is_unreleased(item, today) != rule.unreleased:
        return False
    return rule.pinned is None or (item.pin_position is not None) == rule.pinned


def _sort_value(field: SortField, entry: SortedItem) -> object:
    item = entry.item
    match field:
        case SortField.SCORE:
            return entry.breakdown.total
        case SortField.QUALITY:
            return item.quality
        case SortField.ENJOYMENT:
            return item.enjoyment
        case SortField.TITLE:
            return item.title.casefold()
        case SortField.RELEASE_YEAR:
            return release_year(item)
        case SortField.FINISH_DATE:
            return item.finish_date
        case SortField.ADDED_DATE:
            return item.added


def _stable_sort(entries: list[SortedItem], sort_key: SortKey) -> list[SortedItem]:
    """A stable sort on one key with missing values last in either direction."""
    values = {id(entry): _sort_value(sort_key.key, entry) for entry in entries}
    present = [entry for entry in entries if values[id(entry)] is not None]
    missing = [entry for entry in entries if values[id(entry)] is None]
    present.sort(key=lambda entry: values[id(entry)], reverse=sort_key.descending)  # type: ignore[arg-type,return-value]
    return present + missing


def order_group(entries: Sequence[SortedItem], keys: Sequence[SortKey]) -> list[SortedItem]:
    """Pins first in pin order; the rest by the sort keys, ties by title, then release year."""
    pinned = sorted(
        (entry for entry in entries if entry.item.pin_position is not None),
        key=lambda entry: (entry.item.pin_position, entry.item.title.casefold()),
    )
    rest = [entry for entry in entries if entry.item.pin_position is None]
    # Apply the least significant key first; each stable pass keeps the earlier order on ties.
    rest.sort(key=lambda entry: str(entry.item.entry_id))
    tie_breaks = (SortKey(key=SortField.TITLE), SortKey(key=SortField.RELEASE_YEAR))
    for sort_key in reversed((*keys, *tie_breaks)):
        rest = _stable_sort(rest, sort_key)
    return pinned + rest


def score_items(
    items: Sequence[SortItem],
    weights: ScoreWeights,
    *,
    unknown_priority: int,
    media: Mapping[Medium, MediumSettings] | None = None,
) -> list[SortedItem]:
    """Each item with its PRIORITY SCORE; unknown lengths take their medium's median."""
    settings = media if media is not None else load_media_settings()
    hours = {item.entry_id: estimated_hours(item.length, settings[item.medium]) for item in items}
    medians = {
        medium: median_hours(hours[item.entry_id] for item in items if item.medium is medium)
        for medium in {item.medium for item in items}
    }
    return [
        SortedItem(
            item=item,
            breakdown=compute_score(
                hours[item.entry_id],
                item.priority,
                owned=item.owned,
                weights=weights,
                median=medians[item.medium],
                unknown_priority=unknown_priority,
            ),
        )
        for item in items
    ]


def sort_items(
    items: Sequence[SortItem],
    policy: SortPolicyConfig,
    *,
    today: date,
    unknown_priority: int,
    media: Mapping[Medium, MediumSettings] | None = None,
) -> list[Group]:
    """The non-empty groups in policy order (plus a trailing "Other"), items ordered."""
    scored = score_items(items, policy.weights, unknown_priority=unknown_priority, media=media)
    buckets: dict[str, list[SortedItem]] = {rule.key: [] for rule in policy.groups}
    other: list[SortedItem] = []
    for entry in scored:
        rule = next((r for r in policy.groups if matches(r, entry.item, today)), None)
        (buckets[rule.key] if rule is not None else other).append(entry)

    groups = [
        Group(rule.key, rule.label, tuple(order_group(buckets[rule.key], policy.sort)))
        for rule in policy.groups
        if buckets[rule.key]
    ]
    if other:
        groups.append(
            Group(OTHER_GROUP_KEY, OTHER_GROUP_LABEL, tuple(order_group(other, policy.sort)))
        )
    return groups
