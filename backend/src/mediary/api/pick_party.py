"""PICK PARTY owner routes (README §11, ADR-0013) on the main app, behind the request guard.

The guest's routes live on the separate guest listener (`mediary.pick_party.guest`).
"""

import uuid
from collections.abc import Callable
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session, sessionmaker

from mediary.api.deps import Db, Jobs
from mediary.api.entries import Priority
from mediary.config import Settings
from mediary.covers.storage import CoverStore
from mediary.jobs import JobContext
from mediary.library.enums import DatePrecision, Medium, Status
from mediary.library.quick_add import run_complete_entry
from mediary.pick_party import service, setup
from mediary.pick_party.cards import Card, Choice, NewWork
from mediary.pick_party.invite import invite_svg
from mediary.pick_party.listener import ListenerError
from mediary.pick_party.rules import Tier, Vote
from mediary.pick_party.runtime import PickPartyRuntime
from mediary.pick_party.service import PartyStateOut
from mediary.pick_party.store import Party, PartyLimitError, Phase, Side
from mediary.security.ids import valid_ids

router = APIRouter(prefix="/api/pick-party", tags=["pick-party"])

ItemId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{12}$")]
NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"description": "no such party (ended, finished or expired)"}
}
CONFLICT: dict[int | str, dict[str, Any]] = {409: {"description": "not in this phase"}}


class PartyCandidateOut(BaseModel):
    entry_id: uuid.UUID
    title: str
    original_title: str
    polish_title: str | None
    year: int | None
    status: Status
    priority: int | None
    pinned: bool
    score: float
    thumb_url: str


class PartyNewWorkIn(BaseModel):
    """A work found by search (a search hit's fields) and what happens to it at the end."""

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    polish_title: str | None = Field(default=None, max_length=300)
    release_date: date | None = None
    release_precision: DatePrecision | None = None
    external_ids: dict[str, str] = Field(default={}, max_length=20)
    choice: Choice
    priority: Priority | None = None  # required for add_to_backlog


class PartySetupIn(BaseModel):
    entry_ids: list[uuid.UUID] = Field(default=[], max_length=200)
    new_works: list[PartyNewWorkIn] = Field(default=[], max_length=50)


class PartyCreateIn(PartySetupIn):
    medium: Medium


class PartySetupNewWorkOut(BaseModel):
    item_id: str
    title: str
    polish_title: str | None
    release_date: date | None
    release_precision: DatePrecision
    external_ids: dict[str, str]
    choice: Choice
    priority: int | None


class OwnerPartyStateOut(PartyStateOut):
    """The owner's view: the shared state plus the setup (for "New set" with the ticks kept)
    and the guest invite."""

    party_id: uuid.UUID
    guest_url: str
    entry_ids: list[uuid.UUID]  # ticked ENTRIES, in card order
    new_works: list[PartySetupNewWorkOut]
    seconds_left: int  # until the party is forgotten (`lifetime_minutes` after its start)


class LivePartyOut(BaseModel):
    """A party still in memory, for resuming it after a reload of the owner page (K.37)."""

    party_id: uuid.UUID
    medium: Medium
    phase: str
    round: int
    seconds_left: int


class PartyVoteIn(BaseModel):
    item_id: ItemId
    vote: Vote | None  # None takes the vote back (undo)


class PartyTiersIn(BaseModel):
    tiers: dict[ItemId, Tier] = Field(max_length=200)
    done: bool = False


class PartyAddedOut(BaseModel):
    item_id: str
    title: str
    entry_id: uuid.UUID
    job_id: uuid.UUID  # enrichment + cover, as QUICK-ADD


class PartySkippedOut(BaseModel):
    item_id: str
    title: str
    reason: str
    entry_id: uuid.UUID | None


class PartyFinishOut(BaseModel):
    added: list[PartyAddedOut]
    skipped: list[PartySkippedOut]


def _runtime(request: Request) -> PickPartyRuntime:
    runtime: PickPartyRuntime = request.app.state.pick_party
    return runtime


def _party(runtime: PickPartyRuntime, party_id: uuid.UUID) -> Party:
    party = runtime.store.get(party_id)
    if party is None:
        raise HTTPException(404, "this party has ended")
    return party


def _owner_state(runtime: PickPartyRuntime, party: Party) -> OwnerPartyStateOut:
    base = service.state(party, Side.OWNER, lambda i: f"/api/pick-party/{party.id}/cards/{i}")
    return OwnerPartyStateOut(
        **base.model_dump(),
        party_id=party.id,
        guest_url=runtime.guest_url(party.token),
        entry_ids=[c.entry_id for c in party.cards if c.entry_id is not None],
        new_works=[_new_work_out(c) for c in party.cards if c.new_work is not None],
        seconds_left=runtime.store.seconds_left(party),
    )


def _new_work_out(card: Card) -> PartySetupNewWorkOut:
    work = card.new_work
    assert work is not None
    return PartySetupNewWorkOut(
        item_id=card.item_id,
        title=work.title,
        polish_title=work.polish_title,
        release_date=work.release_date,
        release_precision=work.release_precision,
        external_ids=dict(work.external_ids),
        choice=work.choice,
        priority=work.priority,
    )


def _new_work(body: PartyNewWorkIn) -> NewWork:
    precision = body.release_precision or (
        DatePrecision.DAY if body.release_date else DatePrecision.UNKNOWN
    )
    return NewWork(
        title=body.title,
        polish_title=body.polish_title or None,
        release_date=body.release_date,
        release_precision=precision if body.release_date else DatePrecision.UNKNOWN,
        external_ids=valid_ids(body.external_ids),  # hostile-ish: only well-formed IDs
        choice=body.choice,
        priority=body.priority,
    )


def _cards(
    request: Request, db: Db, medium: Medium, body: PartySetupIn, reuse: tuple[Card, ...] = ()
) -> tuple[Card, ...]:
    settings: Settings = request.app.state.settings
    runtime = _runtime(request)
    try:
        with runtime.fetcher(request.app.state.sessions, settings) as fetcher:
            return setup.build_cards(
                db,
                CoverStore.for_data_dir(settings.data_dir),
                medium,
                body.entry_ids,
                [_new_work(w) for w in body.new_works],
                fetcher,
                reuse,
            )
    except LookupError as error:
        raise HTTPException(422, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.get("/candidates")
def get_candidates(medium: Medium, db: Db) -> list[PartyCandidateOut]:
    """The setup list: Backlog + Paused ENTRIES of the MEDIUM, released, pinned first, then
    by PRIORITY SCORE."""
    return [
        PartyCandidateOut(
            entry_id=c.entry_id,
            title=c.title,
            original_title=c.original_title,
            polish_title=c.polish_title,
            year=c.year,
            status=c.status,
            priority=c.priority,
            pinned=c.pin_position is not None,
            score=c.score,
            thumb_url=c.thumb_url,
        )
        for c in setup.candidates(db, medium)
    ]


@router.post(
    "",
    status_code=201,
    responses={
        409: {"description": "too many parties"},
        422: {"description": "bad setup"},
        503: {"description": "the guest listener could not start"},
    },
)
def create_party(body: PartyCreateIn, request: Request, db: Db) -> OwnerPartyStateOut:
    """Start a party: the cards are built (new works fetched through the HTTP cache), the
    party is held in memory, and the guest listener starts."""
    runtime = _runtime(request)
    cards = _cards(request, db, body.medium, body)
    try:
        party = runtime.store.create(body.medium, cards)
    except PartyLimitError as error:
        raise HTTPException(409, str(error)) from error
    try:
        runtime.listener.ensure_started()
    except ListenerError as error:
        runtime.store.remove(party.id)
        runtime.listener.stop_if_idle()
        raise HTTPException(503, str(error)) from error
    with runtime.store.lock:
        return _owner_state(runtime, party)


@router.get("")
def list_parties(request: Request) -> list[LivePartyOut]:
    """The parties still in memory, oldest first: the owner page lists them after a reload."""
    runtime = _runtime(request)
    with runtime.store.lock:
        return [
            LivePartyOut(
                party_id=party.id,
                medium=party.medium,
                phase=party.phase.value,
                round=party.round,
                seconds_left=runtime.store.seconds_left(party),
            )
            for party in runtime.store.live()
        ]


@router.get("/{party_id}", responses=NOT_FOUND)
def get_party(party_id: uuid.UUID, request: Request) -> OwnerPartyStateOut:
    runtime = _runtime(request)
    with runtime.store.lock:
        return _owner_state(runtime, _party(runtime, party_id))


@router.get("/{party_id}/qr.svg", responses=NOT_FOUND)
def get_invite_qr(party_id: uuid.UUID, request: Request) -> Response:
    """The guest invite (`guest_url`) as a QR code (SVG, drawn by `segno`)."""
    runtime = _runtime(request)
    with runtime.store.lock:
        url = runtime.guest_url(_party(runtime, party_id).token)
    return Response(invite_svg(url), media_type="image/svg+xml")


@router.get("/{party_id}/cards/{item_id}", responses=NOT_FOUND)
def get_card_image(party_id: uuid.UUID, item_id: ItemId, request: Request) -> Response:
    runtime = _runtime(request)
    with runtime.store.lock:
        card = _party(runtime, party_id).card(item_id)
        if card is None:
            raise HTTPException(404, "no such card")
        return Response(card.image, media_type="image/webp")


@router.post("/{party_id}/vote", responses={**NOT_FOUND, **CONFLICT})
def post_vote(party_id: uuid.UUID, body: PartyVoteIn, request: Request) -> OwnerPartyStateOut:
    runtime = _runtime(request)
    with runtime.store.lock:
        party = _party(runtime, party_id)
        _apply(lambda: service.vote(party, Side.OWNER, body.item_id, body.vote))
        return _owner_state(runtime, party)


@router.post("/{party_id}/tiers", responses={**NOT_FOUND, **CONFLICT})
def post_tiers(party_id: uuid.UUID, body: PartyTiersIn, request: Request) -> OwnerPartyStateOut:
    runtime = _runtime(request)
    with runtime.store.lock:
        party = _party(runtime, party_id)
        _apply(lambda: service.place_tiers(party, Side.OWNER, body.tiers, body.done))
        return _owner_state(runtime, party)


@router.get("/{party_id}/result.png", responses={**NOT_FOUND, **CONFLICT})
def get_result_png(party_id: uuid.UUID, request: Request) -> Response:
    runtime = _runtime(request)
    with runtime.store.lock:
        party = _party(runtime, party_id)
        data = _apply(lambda: service.result_png(party))
    return Response(
        data,
        media_type="image/png",
        headers={"Content-Disposition": 'attachment; filename="pick-party.png"'},
    )


@router.post("/{party_id}/release-seat", responses=NOT_FOUND)
def release_seat(party_id: uuid.UUID, request: Request) -> OwnerPartyStateOut:
    """Free the guest seat: the next device to open the invite takes it."""
    runtime = _runtime(request)
    with runtime.store.lock:
        party = _party(runtime, party_id)
        party.seat = None
        return _owner_state(runtime, party)


@router.post("/{party_id}/restart", responses={**NOT_FOUND, **CONFLICT})
def restart(
    party_id: uuid.UUID,
    request: Request,
    db: Db,
    body: Annotated[PartySetupIn | None, Body()] = None,
) -> OwnerPartyStateOut:
    """A new SWIPE after "no match": same guest and invite; `body` replaces the setup (the
    owner changed the ticks), else the same set goes round again."""
    runtime = _runtime(request)
    with runtime.store.lock:
        party = _party(runtime, party_id)
        medium, old_cards = party.medium, party.cards
    cards = _cards(request, db, medium, body, old_cards) if body is not None else None
    with runtime.store.lock:
        party = _party(runtime, party_id)
        _apply(lambda: service.restart(party, cards))
        return _owner_state(runtime, party)


@router.post("/{party_id}/finish", responses={**NOT_FOUND, **CONFLICT})
def finish(party_id: uuid.UUID, request: Request, jobs: Jobs) -> PartyFinishOut:
    """Close a party that has a result (a JOINT TIER LIST, or no match): every
    `add_to_backlog` work becomes a Backlog ENTRY with its PRIORITY (QUICK-ADD path: enrichment
    and cover in a job), `one_time` works leave nothing. The party and its invite end."""
    runtime = _runtime(request)
    with runtime.store.lock:
        party = _party(runtime, party_id)
        if party.result is None and party.phase is not Phase.NO_MATCH:
            raise HTTPException(409, "the party has no result yet")
        runtime.store.remove(party_id)
        medium, cards = party.medium, party.cards
    runtime.listener.stop_if_idle()
    sessions = request.app.state.sessions
    settings: Settings = request.app.state.settings
    added, skipped = setup.add_to_backlog(sessions, medium, cards, date.today())
    out: list[PartyAddedOut] = []
    for item in added:
        job_id = jobs.submit("quick-add", _complete(sessions, settings, item))
        out.append(
            PartyAddedOut(
                item_id=item.item_id, title=item.title, entry_id=item.entry_id, job_id=job_id
            )
        )
    return PartyFinishOut(
        added=out,
        skipped=[
            PartySkippedOut(item_id=s.item_id, title=s.title, reason=s.reason, entry_id=s.entry_id)
            for s in skipped
        ],
    )


@router.delete("/{party_id}", status_code=204, responses=NOT_FOUND)
def end_party(party_id: uuid.UUID, request: Request) -> None:
    """End the party early: nothing is added, the invite dies."""
    runtime = _runtime(request)
    if not runtime.store.remove(party_id):
        raise HTTPException(404, "this party has ended")
    runtime.listener.stop_if_idle()


def _complete(
    sessions: sessionmaker[Session], settings: Settings, item: setup.Added
) -> Callable[[JobContext], dict[str, Any]]:
    def run(context: JobContext) -> dict[str, Any]:
        return run_complete_entry(
            sessions, settings, item.work_id, item.entry_id, context.report, new=True
        )

    return run


def _apply[T](action: Callable[[], T]) -> T:
    try:
        return action()
    except service.PartyConflictError as error:
        raise HTTPException(409, str(error)) from error
    except service.PartyInputError as error:
        raise HTTPException(422, str(error)) from error
