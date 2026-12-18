"""The scope filter that suggests candidates for a TIER LIST (pure).

The MEDIUM is the list's own; the scope narrows it by STATUS, PERIOD and release year.
It only suggests: any ENTRY of the MEDIUM may still be placed.
"""

import uuid
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, model_validator

from mediary.library.enums import Status


class TierScope(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    statuses: tuple[Status, ...] = ()  # the ENTRY's STATUS (latest SESSION); empty = any
    period_id: uuid.UUID | None = None  # any SESSION in this PERIOD
    release_year_from: int | None = None  # inclusive; an unknown year never matches a bound
    release_year_to: int | None = None

    @model_validator(mode="after")
    def _years_in_order(self) -> "TierScope":
        low, high = self.release_year_from, self.release_year_to
        if low is not None and high is not None and low > high:
            raise ValueError("release_year_from is after release_year_to")
        return self


@dataclass(frozen=True)
class CandidateFacts:
    status: Status
    period_ids: frozenset[uuid.UUID]
    release_year: int | None


def in_scope(facts: CandidateFacts, scope: TierScope) -> bool:
    if scope.statuses and facts.status not in scope.statuses:
        return False
    if scope.period_id is not None and scope.period_id not in facts.period_ids:
        return False
    year = facts.release_year
    if scope.release_year_from is not None and (year is None or year < scope.release_year_from):
        return False
    return not (
        scope.release_year_to is not None and (year is None or year > scope.release_year_to)
    )
