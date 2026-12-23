"""Budget arithmetic (stage 32, AC1)."""

from mediary.shopping.budget import OfferAmount, budget_state


def test_cex_800_with_300_bought_and_200_not_leaves_500() -> None:
    state = budget_state(80000, [OfferAmount(30000, True), OfferAmount(20000, False)])
    assert (state.budget, state.spent, state.remaining) == (80000, 30000, 50000)


def test_over_budget_is_negative_and_no_budget_has_no_remaining() -> None:
    assert (
        budget_state(40000, [OfferAmount(36000, True), OfferAmount(9000, True)]).remaining == -5000
    )
    state = budget_state(None, [OfferAmount(1250, True)])
    assert (state.spent, state.remaining) == (1250, None)
    assert budget_state(100, []).remaining == 100
