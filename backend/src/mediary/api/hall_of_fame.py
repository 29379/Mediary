"""HALL OF FAME routes: the ALL-TIME LIST and PERIOD FAVOURITES (thin; logic in
mediary.hall_of_fame.service). Every change returns the MEDIUM's lists as they are now."""

import uuid
from collections.abc import Sequence
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from mediary.api.deps import Db
from mediary.hall_of_fame import service
from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.hall_of_fame.rules import ListFullError, NotPlayedError, OverCapError, is_over_cap
from mediary.library import service as library
from mediary.library.enums import Medium
from mediary.library.models import Period
from mediary.preferences.service import Preferences, display_title, hof_caps, load_preferences

router = APIRouter(prefix="/api/hall-of-fame", tags=["hall of fame"])


class HofItemOut(BaseModel):
    entry_id: uuid.UUID
    session_id: uuid.UUID | None  # set for PERIOD FAVOURITES
    title: str
    position: int


class HofListOut(BaseModel):
    cap: int
    over_cap: bool  # imported over the cap: trim before adding more
    items: list[HofItemOut]


class PeriodListOut(HofListOut):
    period_id: uuid.UUID
    period_name: str


class HofOut(BaseModel):
    medium: Medium
    all_time: HofListOut
    periods: list[PeriodListOut]  # only periods with favourites


class HofConflict(BaseModel):
    message: str
    reason: Literal["full", "over_cap"]
    # The list's items: choose one to replace (full) or several to trim (over cap).
    candidates: list[HofItemOut]


class HofConflictResponse(BaseModel):
    detail: HofConflict


class AllTimeIn(BaseModel):
    entry_id: uuid.UUID
    replace_entry_id: uuid.UUID | None = None  # remove this one first (the list is full)


class FavouriteIn(BaseModel):
    session_id: uuid.UUID
    period_id: uuid.UUID | None = None  # default: the session's PERIOD
    replace_session_id: uuid.UUID | None = None  # remove this one first (the list is full)


class TrimAllTimeIn(BaseModel):
    medium: Medium
    entry_ids: list[uuid.UUID] = Field(min_length=1)


class TrimPeriodIn(BaseModel):
    medium: Medium
    session_ids: list[uuid.UUID] = Field(min_length=1)


_CONFLICT: dict[int | str, dict[str, Any]] = {409: {"model": HofConflictResponse}}


def _item(item: AllTimeItem | PeriodFavourite, preferences: Preferences) -> HofItemOut:
    if isinstance(item, AllTimeItem):
        entry, session_id = item.entry, None
    else:
        entry, session_id = item.session.entry, item.session_id
    work = entry.work
    return HofItemOut(
        entry_id=entry.id,
        session_id=session_id,
        title=display_title(work.original_title, work.polish_title, preferences),
        position=item.position,
    )


def hof_out(db: Session, medium: Medium) -> HofOut:
    db.flush()
    db.expire_all()
    preferences = load_preferences(db)
    caps = hof_caps(preferences, medium)
    all_time = service.all_time_items(db, medium)
    by_period: dict[uuid.UUID, list[PeriodFavourite]] = {}
    for favourite in service.period_items(db, medium):
        by_period.setdefault(favourite.period_id, []).append(favourite)
    return HofOut(
        medium=medium,
        all_time=HofListOut(
            cap=caps.all_time,
            over_cap=is_over_cap(len(all_time), caps.all_time),
            items=[_item(item, preferences) for item in all_time],
        ),
        periods=[
            PeriodListOut(
                period_id=period_id,
                period_name=items[0].period.name,
                cap=caps.period,
                over_cap=is_over_cap(len(items), caps.period),
                items=[_item(item, preferences) for item in items],
            )
            for period_id, items in sorted(
                by_period.items(), key=lambda pair: library.period_order(pair[1][0].period)
            )
        ],
    )


def _conflict(
    db: Session, error: ListFullError | OverCapError, items: Sequence[AllTimeItem | PeriodFavourite]
) -> HTTPException:
    preferences = load_preferences(db)
    reason: Literal["full", "over_cap"] = "full" if isinstance(error, ListFullError) else "over_cap"
    detail = HofConflict(
        message=str(error), reason=reason, candidates=[_item(item, preferences) for item in items]
    )
    return HTTPException(409, detail.model_dump(mode="json"))


@router.get("")
def get_hall_of_fame(db: Db, medium: Medium = Medium.GAME) -> HofOut:
    """The MEDIUM's ALL-TIME LIST and its PERIOD FAVOURITES, with caps and OVER CAP flags."""
    return hof_out(db, medium)


@router.post("/all-time", responses=_CONFLICT)
def add_all_time(body: AllTimeIn, db: Db) -> HofOut:
    """Add an entry to its medium's 🏆 list. A full list → 409 with the items to choose a
    removal from (send it again with `replace_entry_id`); an OVER CAP list → 409 (trim first)."""
    try:
        entry = library.load_entry(db, body.entry_id)
    except library.NotFoundError as error:
        raise HTTPException(404, str(error)) from error
    medium = entry.work.medium
    try:
        service.add_all_time(
            db,
            entry,
            hof_caps(load_preferences(db), medium).all_time,
            replace=body.replace_entry_id,
        )
    except (ListFullError, OverCapError) as error:
        raise _conflict(db, error, service.all_time_items(db, medium)) from error
    except service.NotInListError as error:
        raise HTTPException(422, str(error)) from error
    return hof_out(db, medium)


@router.delete("/all-time/{entry_id}")
def remove_all_time(entry_id: uuid.UUID, db: Db) -> HofOut:
    try:
        entry = library.load_entry(db, entry_id)
        service.remove_all_time(db, entry)
    except (library.NotFoundError, service.NotInListError) as error:
        raise HTTPException(404, str(error)) from error
    return hof_out(db, entry.work.medium)


@router.post("/all-time/trim")
def trim_all_time(body: TrimAllTimeIn, db: Db) -> HofOut:
    """Remove several entries at once so an OVER CAP list is back within its cap."""
    cap = hof_caps(load_preferences(db), body.medium).all_time
    try:
        service.trim_all_time(db, body.medium, body.entry_ids, cap)
    except (service.NotInListError, service.TrimError) as error:
        raise HTTPException(422, str(error)) from error
    return hof_out(db, body.medium)


@router.post("/period-favourites", responses=_CONFLICT)
def add_favourite(body: FavouriteIn, db: Db) -> HofOut:
    """Add a session to a PERIOD's ❤️ list (its own period by default). Full / OVER CAP lists
    answer 409 like the all-time list (`replace_session_id` to swap one out)."""
    try:
        session = library.get_session(db, body.session_id)
    except library.NotFoundError as error:
        raise HTTPException(404, str(error)) from error
    period_id = body.period_id or session.period_id
    period = None if period_id is None else db.get(Period, period_id)
    if period is None:
        raise HTTPException(422, "the session has no period: set one or pass period_id")
    medium = session.entry.work.medium
    cap = hof_caps(load_preferences(db), medium).period
    try:
        service.add_favourite(db, session, period, cap, replace=body.replace_session_id)
    except (ListFullError, OverCapError) as error:
        raise _conflict(db, error, service.period_items(db, medium, period.id)) from error
    except (service.NotInListError, NotPlayedError) as error:
        raise HTTPException(422, str(error)) from error
    return hof_out(db, medium)


@router.delete("/period-favourites/{period_id}/{session_id}")
def remove_favourite(period_id: uuid.UUID, session_id: uuid.UUID, db: Db) -> HofOut:
    try:
        session = library.get_session(db, session_id)
        medium = session.entry.work.medium
        service.remove_favourite(db, medium, period_id, session_id)
    except (library.NotFoundError, service.NotInListError) as error:
        raise HTTPException(404, str(error)) from error
    return hof_out(db, medium)


@router.post("/period-favourites/{period_id}/trim")
def trim_period(period_id: uuid.UUID, body: TrimPeriodIn, db: Db) -> HofOut:
    """Remove several sessions at once so an OVER CAP period list is back within its cap."""
    cap = hof_caps(load_preferences(db), body.medium).period
    try:
        service.trim_period(db, body.medium, period_id, body.session_ids, cap)
    except (service.NotInListError, service.TrimError) as error:
        raise HTTPException(422, str(error)) from error
    return hof_out(db, body.medium)
