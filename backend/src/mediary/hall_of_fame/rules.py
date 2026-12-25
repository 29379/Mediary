"""Pure HALL OF FAME rules: caps, OVER CAP, full lists. No database access.

Each function gets the current items of one list: one MEDIUM's ALL-TIME LIST, or one
(PERIOD, MEDIUM) pair's PERIOD FAVOURITES.

A PERIOD's ❤️ cap grows with what was played in it (ADR-0020): `period_cap`.
"""

import math
from collections.abc import Sequence

from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.library.enums import Status
from mediary.library.models import Entry, EntrySession, Period


class ListFullError(Exception):
    """The list is at its cap: the user must pick one of `candidates_to_remove` first."""

    def __init__(self, candidates_to_remove: Sequence[AllTimeItem | PeriodFavourite]) -> None:
        super().__init__(f"the list is full ({len(candidates_to_remove)} items)")
        self.candidates_to_remove = tuple(candidates_to_remove)


class OverCapError(Exception):
    """The list is over its cap (after an import): nothing can be added until it is trimmed."""


class NotPlayedError(ValueError):
    """Only a played SESSION (not Backlog) can be a PERIOD FAVOURITE."""


def ensure_played(session: EntrySession) -> None:
    if session.status is Status.BACKLOG:
        raise NotPlayedError(
            "only an in progress, paused, finished or dropped session can be a period favourite"
        )


def period_cap(played: int, step: int, minimum: int, maximum: int) -> int:
    """A PERIOD's ❤️ cap: ceil(played / step), kept within [minimum, maximum]. `played` is the
    number of distinct ENTRIES of the MEDIUM with a played SESSION in the PERIOD."""
    return max(minimum, min(maximum, math.ceil(played / step)))


def is_over_cap(count: int, cap: int) -> bool:
    return count > cap


def ensure_can_add(items: Sequence[AllTimeItem | PeriodFavourite], cap: int) -> None:
    if is_over_cap(len(items), cap):
        raise OverCapError(f"the list has {len(items)} items, over its cap of {cap}")
    if len(items) >= cap:
        raise ListFullError(items)


def add_to_all_time(
    items: Sequence[AllTimeItem], entry: Entry, cap: int, *, allow_over_cap: bool = False
) -> AllTimeItem:
    """Add `entry` at the end of its ALL-TIME LIST. Imports pass `allow_over_cap`."""
    existing = next((item for item in items if item.entry is entry), None)
    if existing is not None:
        return existing
    if not allow_over_cap:
        ensure_can_add(items, cap)
    return AllTimeItem(medium=entry.work.medium, entry=entry, position=len(items))


def add_period_favourite(
    items: Sequence[PeriodFavourite],
    period: Period,
    session: EntrySession,
    cap: int,
    *,
    allow_over_cap: bool = False,
) -> PeriodFavourite:
    """Add `session` at the end of the PERIOD's favourites. Imports pass `allow_over_cap`.

    One ❤️ per ENTRY per PERIOD: when another SESSION of the same ENTRY is already on the list,
    its row moves to `session` (same position, no new slot) and is returned."""
    existing = next((item for item in items if item.session is session), None)
    if existing is not None:
        return existing
    sibling = next((item for item in items if item.session.entry is session.entry), None)
    if sibling is not None:
        sibling.session = session
        return sibling
    if not allow_over_cap:
        ensure_can_add(items, cap)
    return PeriodFavourite(
        period=period,
        medium=session.entry.work.medium,
        session=session,
        position=len(items),
    )


def remove_and_renumber[T: (AllTimeItem, PeriodFavourite)](
    items: Sequence[T], removed: T
) -> list[T]:
    """The list without `removed`, positions renumbered from 0."""
    remaining = [item for item in items if item is not removed]
    for position, item in enumerate(sorted(remaining, key=lambda item: item.position)):
        item.position = position
    return sorted(remaining, key=lambda item: item.position)
