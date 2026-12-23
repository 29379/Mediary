"""One friend vs me (stage 42, README §9 FRIENDS): disagreements, overlap and shared
favourites, their picks I don't have, and a taste similarity per MEDIUM.

`load_sides` reads both libraries of one MEDIUM into plain `Side` rows (a fixed number of
queries); everything after it is pure. A friend's WORK is "the same" as mine when it matched it
on import (`FriendWorkRow.local_work_id`: shared external ID, else fingerprint); the link is
refreshed before comparing, so works I added since the import count.
"""

import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from mediary.covers.models import Cover
from mediary.covers.service import derivative_url
from mediary.friends.facts import friend_cover, release_year
from mediary.friends.importer import link_local_works
from mediary.friends.models import FriendEntryRow, FriendHofRow, FriendSessionRow, FriendWorkRow
from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.library.enums import Medium, Status
from mediary.library.models import Entry, Work
from mediary.preferences.service import display_title, load_preferences


@dataclass(frozen=True)
class Ratings:
    quality: int | None  # half stars 1-10
    enjoyment: int | None

    def get(self, rating: str) -> int | None:
        return self.quality if rating == "quality" else self.enjoyment


@dataclass(frozen=True)
class Side:
    """One ENTRY of one person: the representative (latest rated) SESSION's ratings."""

    entry_id: uuid.UUID
    ratings: Ratings
    played: bool  # any SESSION that isn't Backlog
    favourite: bool  # 🏆 or ❤️


@dataclass(frozen=True)
class FriendWorkView:
    friend_work_id: uuid.UUID
    title: str
    release_year: int | None
    thumb: str
    generated: bool
    my_entry_id: uuid.UUID | None  # set when the WORK is in my library
    theirs: Side
    mine: Side | None


@dataclass(frozen=True)
class Disagreement:
    view: FriendWorkView
    difference: int  # theirs - mine, half stars


@dataclass(frozen=True)
class Comparison:
    medium: Medium
    shared: int  # WORKS in both libraries
    shared_rated: dict[str, int]  # per rating: rated by both
    min_shared: int
    similarity: dict[str, float | None]  # Pearson per rating; None = not enough overlap
    disagreements: dict[str, list[Disagreement]]
    shared_favourites: list[FriendWorkView]
    picks: list[FriendWorkView]


def representative(sessions: Sequence[tuple[int, int | None, int | None]]) -> Ratings:
    """(sequence, quality, enjoyment) rows → the latest rated one's ratings."""
    rated = [s for s in sorted(sessions) if s[1] is not None or s[2] is not None]
    return Ratings(rated[-1][1], rated[-1][2]) if rated else Ratings(None, None)


def pearson(pairs: Sequence[tuple[float, float]]) -> float | None:
    """Pearson's r; None for fewer than 2 pairs or no variation on a side."""
    n = len(pairs)
    if n < 2:
        return None
    mx = sum(x for x, _ in pairs) / n
    my = sum(y for _, y in pairs) / n
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    sxx = sum((x - mx) ** 2 for x, _ in pairs)
    syy = sum((y - my) ** 2 for _, y in pairs)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def compare(
    views: Sequence[FriendWorkView], medium: Medium, min_shared: int, top: int, max_picks: int
) -> Comparison:
    shared = [v for v in views if v.mine is not None]
    similarity: dict[str, float | None] = {}
    shared_rated: dict[str, int] = {}
    disagreements: dict[str, list[Disagreement]] = {}
    for rating in ("quality", "enjoyment"):
        both = [
            (v, t, m)
            for v in shared
            if v.mine is not None
            and (t := v.theirs.ratings.get(rating)) is not None
            and (m := v.mine.ratings.get(rating)) is not None
        ]
        shared_rated[rating] = len(both)
        r = pearson([(float(t), float(m)) for _, t, m in both])
        similarity[rating] = round(r, 3) if r is not None and len(both) >= min_shared else None
        ranked = sorted(both, key=lambda x: (-abs(x[1] - x[2]), x[0].title))
        disagreements[rating] = [Disagreement(v, t - m) for v, t, m in ranked if t != m][:top]
    favourites = sorted(
        (v for v in shared if v.mine is not None and v.theirs.favourite and v.mine.favourite),
        key=lambda v: v.title,
    )

    def pick_key(v: FriendWorkView) -> tuple[bool, int, int, str]:
        r = v.theirs.ratings
        return (not v.theirs.favourite, -(r.enjoyment or 0), -(r.quality or 0), v.title)

    picks = sorted(
        (v for v in views if v.mine is None and v.theirs.played and v.my_entry_id is None),
        key=pick_key,
    )[:max_picks]
    return Comparison(
        medium=medium,
        shared=len(shared),
        shared_rated=shared_rated,
        min_shared=min_shared,
        similarity=similarity,
        disagreements=disagreements,
        shared_favourites=favourites,
        picks=picks,
    )


def _my_sides(db: Session, medium: Medium) -> dict[uuid.UUID, Side]:
    """My ENTRIES of the MEDIUM keyed by WORK id."""
    entries = db.scalars(
        select(Entry)
        .join(Work, Work.id == Entry.work_id)
        .where(Work.medium == medium)
        .options(selectinload(Entry.sessions))
    ).all()
    all_time = set(db.scalars(select(AllTimeItem.entry_id)))
    fav_sessions = set(db.scalars(select(PeriodFavourite.session_id)))
    sides: dict[uuid.UUID, Side] = {}
    for entry in entries:
        rows = [(s.sequence, s.quality, s.enjoyment) for s in entry.sessions]
        sides[entry.work_id] = Side(
            entry_id=entry.id,
            ratings=representative(rows),
            played=any(s.status != Status.BACKLOG for s in entry.sessions),
            favourite=entry.id in all_time or any(s.id in fav_sessions for s in entry.sessions),
        )
    return sides


def friend_views(db: Session, friend_id: uuid.UUID, medium: Medium) -> list[FriendWorkView]:
    """The friend's ENTRIES of the MEDIUM, each with mine for the same WORK (if any)."""
    link_local_works(db, friend_id)
    preferences = load_preferences(db)
    mine = _my_sides(db, medium)
    pairs = db.execute(
        select(FriendEntryRow, FriendWorkRow)
        .join(FriendWorkRow, FriendWorkRow.id == FriendEntryRow.work_id)
        .where(FriendEntryRow.friend_id == friend_id, FriendWorkRow.medium == medium)
    ).all()
    sessions: dict[uuid.UUID, list[FriendSessionRow]] = {}
    for s in db.scalars(select(FriendSessionRow).where(FriendSessionRow.friend_id == friend_id)):
        sessions.setdefault(s.entry_id, []).append(s)
    hof = list(db.scalars(select(FriendHofRow).where(FriendHofRow.friend_id == friend_id)))
    fav_entries = {h.entry_id for h in hof if h.kind == "all_time"}
    fav_sessions = {h.session_id for h in hof if h.kind == "period_favourite"}
    my_covers: dict[uuid.UUID, str | None] = dict(
        db.execute(
            select(Cover.entry_id, Cover.derivative_key).where(
                Cover.current.is_(True), Cover.rejected.is_(False)
            )
        ).all()
    )
    views: list[FriendWorkView] = []
    for entry, work in pairs:
        rows = sessions.get(entry.id, [])
        theirs = Side(
            entry_id=entry.id,
            ratings=representative([(s.sequence, s.quality, s.enjoyment) for s in rows]),
            played=any(s.status != Status.BACKLOG for s in rows),
            favourite=entry.id in fav_entries or any(s.id in fav_sessions for s in rows),
        )
        my_side = mine.get(work.local_work_id) if work.local_work_id else None
        title = display_title(work.original_title, work.polish_title, preferences)
        year = release_year(work)
        cover = friend_cover(work, title, year)
        if my_side is not None:
            my_cover = my_covers.get(my_side.entry_id)
            if my_cover:
                cover = cover.__class__(
                    derivative_url("thumb", my_cover), derivative_url("tile", my_cover), False
                )
        views.append(
            FriendWorkView(
                friend_work_id=work.id,
                title=title,
                release_year=year,
                thumb=cover.thumb,
                generated=cover.generated,
                my_entry_id=my_side.entry_id if my_side else None,
                theirs=theirs,
                mine=my_side,
            )
        )
    return views
