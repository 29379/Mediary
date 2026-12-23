"""PICK PARTY rounds on an in-memory `Party`: votes, tiers, the result, its PNG, and the state
each side may see.

Reveal rule (Q6k): during a round each side sees only the other's progress (how many swiped,
how many placed, done or not). Votes and tiers are never in the other side's state; the result
holds only the joint outcome. Callers hold the store's lock around every function here.
"""

from collections.abc import Callable, Mapping

from pydantic import BaseModel

from mediary.library.enums import Medium
from mediary.library.media import load_media_settings
from mediary.pick_party.cards import Card, card_png_tile
from mediary.pick_party.rules import (
    TIER_ORDER,
    Agreement,
    Placed,
    Tier,
    Vote,
    joint_list,
    single_result,
    survivors,
)
from mediary.pick_party.settings import load_pick_party_settings
from mediary.pick_party.store import Party, Phase, Side
from mediary.tierlists.render import ExportList, ExportRow, encode_png, render
from mediary.tierlists.settings import load_tierlist_settings


class PartyConflictError(RuntimeError):
    """The action doesn't fit the party's phase (409)."""


class PartyInputError(ValueError):
    """An unknown item, a tier for a non-survivor, an incomplete "done" (422)."""


class PartyCardOut(BaseModel):
    id: str
    title: str
    polish_title: str | None
    year: int | None
    length: float | None
    length_unit: str  # hours | pages | minutes (the MEDIUM's)
    genres: list[str]
    description: str | None
    image_url: str


class PartyProgressOut(BaseModel):
    swiped: int
    total: int
    tiers_placed: int
    tiers_total: int
    tiers_done: bool


class PartyResultRowOut(BaseModel):
    tier: Tier
    items: list[str]  # card ids


class PartyStateOut(BaseModel):
    """What one side sees. `my_votes` / `my_tiers` are that side's own only."""

    phase: Phase
    round: int
    medium: Medium
    cards: list[PartyCardOut]
    survivors: list[str]  # card ids going on to TIERS (after SWIPE)
    my_votes: dict[str, Vote]
    my_tiers: dict[str, Tier]
    me: PartyProgressOut
    other: PartyProgressOut
    guest_joined: bool
    result: list[PartyResultRowOut] | None


def _progress(party: Party, side: Side) -> PartyProgressOut:
    return PartyProgressOut(
        swiped=len(party.votes[side]),
        total=len(party.cards),
        tiers_placed=len(party.tiers[side]),
        tiers_total=len(party.survivors),
        tiers_done=side in party.tiers_done,
    )


def card_out(card: Card, image_url: str) -> PartyCardOut:
    return PartyCardOut(
        id=card.item_id,
        title=card.title,
        polish_title=card.polish_title,
        year=card.year,
        length=card.length,
        length_unit=card.length_unit,
        genres=list(card.genres),
        description=card.description,
        image_url=image_url,
    )


def state(party: Party, side: Side, image_url: Callable[[str], str]) -> PartyStateOut:
    return PartyStateOut(
        phase=party.phase,
        round=party.round,
        medium=party.medium,
        cards=[card_out(c, image_url(c.item_id)) for c in party.cards],
        survivors=list(party.survivors) if party.phase is not Phase.SWIPE else [],
        my_votes=dict(party.votes[side]),
        my_tiers=dict(party.tiers[side]),
        me=_progress(party, side),
        other=_progress(party, side.other),
        guest_joined=party.seat is not None,
        result=(
            [PartyResultRowOut(tier=row.tier, items=list(row.items)) for row in party.result]
            if party.result is not None
            else None
        ),
    )


def vote(party: Party, side: Side, item_id: str, choice: Vote | None) -> None:
    """Record (or with None, take back) one side's vote. When both sides have voted on every
    card, SWIPE closes: no match, one winner, or TIERS."""
    if party.phase is not Phase.SWIPE:
        raise PartyConflictError("voting is over for this round")
    if party.card(item_id) is None:
        raise PartyInputError("unknown card")
    if choice is None:
        party.votes[side].pop(item_id, None)
    else:
        party.votes[side][item_id] = choice
    total = len(party.cards)
    if len(party.votes[Side.OWNER]) == total and len(party.votes[Side.GUEST]) == total:
        _close_swipe(party)


def _close_swipe(party: Party) -> None:
    outcome = survivors(
        [
            (item, party.votes[Side.OWNER][item], party.votes[Side.GUEST][item])
            for item in party.item_ids()
        ]
    )
    party.agreements = dict(outcome.agreements)
    party.survivors = outcome.survivors
    if not outcome.survivors:
        party.phase = Phase.NO_MATCH
    elif len(outcome.survivors) == 1:
        party.result = single_result(outcome.survivors[0])
        party.phase = Phase.RESULT
    else:
        party.phase = Phase.TIERS


def place_tiers(party: Party, side: Side, placements: Mapping[str, Tier], done: bool) -> None:
    """Replace one side's tiers. `done` needs every survivor placed and is final; when both
    sides are done the JOINT TIER LIST is made."""
    if party.phase is not Phase.TIERS:
        raise PartyConflictError("tiers are not open")
    if side in party.tiers_done:
        raise PartyConflictError("your tiers are already done")
    unknown = set(placements) - set(party.survivors)
    if unknown:
        raise PartyInputError("a tier for a card that is not in this round")
    if done and len(placements) != len(party.survivors):
        raise PartyInputError("place every card before you are done")
    party.tiers[side] = dict(placements)
    if done:
        party.tiers_done.add(side)
    if party.tiers_done == {Side.OWNER, Side.GUEST}:
        party.result = joint_list(
            [
                Placed(
                    item_id=item,
                    title=card.title,
                    both_yes=party.agreements[item] is Agreement.BOTH_YES,
                    first=party.tiers[Side.OWNER][item],
                    second=party.tiers[Side.GUEST][item],
                )
                for item in party.survivors
                if (card := party.card(item)) is not None
            ]
        )
        party.phase = Phase.RESULT


def restart(party: Party, cards: tuple[Card, ...] | None = None) -> None:
    """A new SWIPE after "no match", with the same guest and token; `cards` replaces the set
    (the owner changed the ticks), else the set is kept."""
    if party.phase is not Phase.NO_MATCH:
        raise PartyConflictError("a new set can only follow a no-match")
    if cards is not None:
        party.cards = cards
    party.phase = Phase.SWIPE
    party.round += 1
    party.votes = {Side.OWNER: {}, Side.GUEST: {}}
    party.tiers = {Side.OWNER: {}, Side.GUEST: {}}
    party.tiers_done = set()
    party.survivors = ()
    party.agreements = {}
    party.result = None
    party.png = None


def result_png(party: Party) -> bytes:
    """The JOINT TIER LIST as a PNG (the stage 22 renderer, tiers S-D, the party's own card
    images only). Drawn once per result."""
    if party.result is None:
        raise PartyConflictError("there is no result yet")
    if party.png is None:
        settings = load_pick_party_settings().result
        colours = {tier: settings.tiers[i].colour for i, tier in enumerate(TIER_ORDER)}
        labels = {tier: settings.tiers[i].label for i, tier in enumerate(TIER_ORDER)}
        size = load_media_settings()[party.medium].cover_sizes.tile
        rows = tuple(
            ExportRow(
                labels[row.tier],
                colours[row.tier],
                tuple(card_png_tile(c) for i in row.items if (c := party.card(i)) is not None),
            )
            for row in party.result
        )
        image = render(
            ExportList(settings.png_title, False, size, rows), load_tierlist_settings().export
        )
        party.png = encode_png(image)
    return party.png
