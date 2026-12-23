"""The PICK PARTY rules (README §11, owner's design 23/12/2026, ADR-0013). Pure, no I/O.

- **SWIPE:** both people vote yes / no on every item. 2xNO are dropped. With `y2` = the items
  with 2xYES and `n` = the whole set: if `3 · y2 > n` (more than a third), only the 2xYES stay;
  otherwise the 2xYES and the 1xYES / 1xNO splits stay.
- **TIERS:** each person puts every survivor in S / A / B / C / D (5 … 1). The joint tier is the
  mean of the two; a half-way mean goes up for a 2xYES item and down for a split
  (1xS + 1xB → A; S + A → S if 2xYES, A if split). Within a tier: 2xYES first, then the higher
  mean, then the title.
"""

import enum
from collections.abc import Mapping, Sequence
from dataclasses import dataclass


class Vote(enum.StrEnum):
    YES = "yes"
    NO = "no"


class Tier(enum.StrEnum):
    S = "S"
    A = "A"
    B = "B"
    C = "C"
    D = "D"


TIER_ORDER: tuple[Tier, ...] = (Tier.S, Tier.A, Tier.B, Tier.C, Tier.D)
TIER_POINTS: Mapping[Tier, int] = {tier: 5 - index for index, tier in enumerate(TIER_ORDER)}
_BY_POINTS: Mapping[int, Tier] = {points: tier for tier, points in TIER_POINTS.items()}


class Agreement(enum.StrEnum):
    BOTH_YES = "both_yes"
    SPLIT = "split"
    BOTH_NO = "both_no"


def agreement(first: Vote, second: Vote) -> Agreement:
    yes = (first is Vote.YES) + (second is Vote.YES)
    return (Agreement.BOTH_NO, Agreement.SPLIT, Agreement.BOTH_YES)[yes]


@dataclass(frozen=True)
class SwipeOutcome:
    survivors: tuple[str, ...]  # item ids, in the order given
    agreements: Mapping[str, Agreement]
    only_both_yes: bool  # more than a third were 2xYES, so the splits were dropped


def survivors(votes: Sequence[tuple[str, Vote, Vote]]) -> SwipeOutcome:
    """The items that go on to TIERS. `votes` = (item id, one person's vote, the other's), in
    card order; every item of the set must be there."""
    agreements = {item: agreement(first, second) for item, first, second in votes}
    both_yes = sum(1 for a in agreements.values() if a is Agreement.BOTH_YES)
    only_both_yes = 3 * both_yes > len(votes)
    keep = {Agreement.BOTH_YES} if only_both_yes else {Agreement.BOTH_YES, Agreement.SPLIT}
    kept = tuple(item for item, _, _ in votes if agreements[item] in keep)
    return SwipeOutcome(kept, agreements, only_both_yes)


def joint_tier(first: Tier, second: Tier, both_yes: bool) -> Tier:
    """The mean of two tiers; a half rounds up (to the better tier) for a 2xYES item and down
    for a split."""
    total = TIER_POINTS[first] + TIER_POINTS[second]
    points = (total + 1) // 2 if both_yes else total // 2
    return _BY_POINTS[points]


@dataclass(frozen=True)
class Placed:
    """One survivor with both people's tiers."""

    item_id: str
    title: str
    both_yes: bool
    first: Tier
    second: Tier


@dataclass(frozen=True)
class JointRow:
    tier: Tier
    items: tuple[str, ...]


def joint_list(placed: Sequence[Placed]) -> tuple[JointRow, ...]:
    """The JOINT TIER LIST: every tier S-D (empty ones included), each sorted 2xYES first,
    then by the higher mean, then by title."""
    rows: dict[Tier, list[Placed]] = {tier: [] for tier in TIER_ORDER}
    for item in placed:
        rows[joint_tier(item.first, item.second, item.both_yes)].append(item)

    def key(item: Placed) -> tuple[bool, int, str]:
        total = TIER_POINTS[item.first] + TIER_POINTS[item.second]
        return (not item.both_yes, -total, item.title.casefold())

    return tuple(
        JointRow(tier, tuple(p.item_id for p in sorted(rows[tier], key=key))) for tier in TIER_ORDER
    )


def single_result(item_id: str) -> tuple[JointRow, ...]:
    """One survivor wins outright: a one-tile S list (TIERS is skipped)."""
    return tuple(JointRow(tier, (item_id,) if tier is Tier.S else ()) for tier in TIER_ORDER)
