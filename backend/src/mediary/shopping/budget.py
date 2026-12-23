"""Budget arithmetic (pure): remaining = budget - the prices of the offers marked buy."""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class OfferAmount:
    price: int  # minor units
    buy: bool


@dataclass(frozen=True)
class BudgetState:
    budget: int | None
    spent: int  # the offers marked buy
    remaining: int | None  # None without a budget; negative = over budget


def budget_state(budget: int | None, offers: Iterable[OfferAmount]) -> BudgetState:
    """CEX with a budget of 800 and offers of 300 (buy) and 200 (not buy) has 500 left."""
    spent = sum(offer.price for offer in offers if offer.buy)
    return BudgetState(budget, spent, None if budget is None else budget - spent)
