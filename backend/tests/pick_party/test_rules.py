"""The PICK PARTY rules: the survivor rule and the joint tiers (owner's examples, ADR-0013)."""

import pytest

from mediary.pick_party.rules import (
    Agreement,
    Placed,
    Tier,
    Vote,
    joint_list,
    joint_tier,
    single_result,
    survivors,
)

Y, N = Vote.YES, Vote.NO


def votes(*pairs: tuple[Vote, Vote]) -> list[tuple[str, Vote, Vote]]:
    return [(f"i{n}", a, b) for n, (a, b) in enumerate(pairs)]


def test_two_no_are_dropped_and_splits_stay_when_few_agree() -> None:
    # 1 of 4 is 2xYES: not more than a third, so the splits stay too.
    outcome = survivors(votes((Y, Y), (Y, N), (N, Y), (N, N)))
    assert outcome.survivors == ("i0", "i1", "i2")
    assert not outcome.only_both_yes
    assert outcome.agreements["i3"] is Agreement.BOTH_NO
    assert outcome.agreements["i1"] is Agreement.SPLIT


def test_more_than_a_third_two_yes_keeps_only_those() -> None:
    # 2 of 5 is 2xYES: 3 * 2 = 6 > 5.
    outcome = survivors(votes((Y, Y), (Y, Y), (Y, N), (N, Y), (N, N)))
    assert outcome.survivors == ("i0", "i1")
    assert outcome.only_both_yes


def test_exactly_a_third_is_not_more_than_a_third() -> None:
    # 2 of 6: 3 * 2 = 6, not > 6, so the splits stay.
    outcome = survivors(votes((Y, Y), (Y, Y), (Y, N), (N, Y), (N, N), (N, N)))
    assert outcome.survivors == ("i0", "i1", "i2", "i3")
    assert not outcome.only_both_yes


def test_zero_and_one_survivors() -> None:
    assert survivors(votes((N, N), (N, N))).survivors == ()
    assert survivors(votes((N, N), (Y, N), (N, N))).survivors == ("i1",)


@pytest.mark.parametrize(
    ("first", "second", "both_yes", "expected"),
    [
        (Tier.S, Tier.B, False, Tier.A),  # owner's example: 1xS + 1xB -> A
        (Tier.S, Tier.B, True, Tier.A),
        (Tier.S, Tier.A, True, Tier.S),  # half-way, 2xYES: up
        (Tier.S, Tier.A, False, Tier.A),  # half-way, split: down
        (Tier.C, Tier.D, True, Tier.C),
        (Tier.C, Tier.D, False, Tier.D),
        (Tier.D, Tier.D, False, Tier.D),
        (Tier.S, Tier.D, True, Tier.B),
        (Tier.A, Tier.D, True, Tier.B),  # 4 + 1 = 5 -> 2.5 -> up to B (3)
        (Tier.A, Tier.D, False, Tier.C),
    ],
)
def test_joint_tier(first: Tier, second: Tier, both_yes: bool, expected: Tier) -> None:
    assert joint_tier(first, second, both_yes) is expected
    assert joint_tier(second, first, both_yes) is expected


def test_joint_list_orders_two_yes_first_then_mean_then_title() -> None:
    rows = joint_list(
        [
            Placed("split", "Alpha", False, Tier.S, Tier.B),  # A (4), split
            Placed("low", "Zeta", True, Tier.A, Tier.B),  # 3.5 -> A, mean 3.5
            Placed("high", "Omega", True, Tier.A, Tier.A),  # A, mean 4
            Placed("tie", "Beta", True, Tier.A, Tier.A),  # A, mean 4, title first
            Placed("d", "Delta", False, Tier.D, Tier.C),  # 1.5 split -> D
        ]
    )
    as_dict = {row.tier: row.items for row in rows}
    assert [row.tier for row in rows] == [Tier.S, Tier.A, Tier.B, Tier.C, Tier.D]
    assert as_dict[Tier.A] == ("tie", "high", "low", "split")
    assert as_dict[Tier.D] == ("d",)
    assert as_dict[Tier.S] == ()


def test_single_result_is_a_one_tile_s_list() -> None:
    rows = single_result("x")
    assert rows[0].tier is Tier.S and rows[0].items == ("x",)
    assert all(row.items == () for row in rows[1:])
