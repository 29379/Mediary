"""The library list: ENTRIES turned into `SortItem`s, sorted and grouped by a SORT POLICY.

A fixed number of queries whatever the library size (no N+1): entries with their work,
sessions, platforms, copies and tags; current covers; the HALL OF FAME memberships; the policy.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from mediary.covers.models import Cover
from mediary.covers.service import derivative_url
from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.library.enums import CopyFormat, Medium, Status
from mediary.library.media import load_media_settings
from mediary.library.models import Copy, Entry, EntrySession, Period, WantLine, Work
from mediary.library.rules import latest_session
from mediary.preferences.service import Preferences, display_title, load_preferences
from mediary.sorting.policy import (
    Group,
    SortItem,
    SortPolicyConfig,
    is_unreleased,
    release_year,
    sort_items,
)
from mediary.sorting.settings import load_sort_defaults
from mediary.views import service as views
from mediary.views.models import SortPolicy, View

NOTE_EXCERPT_CHARS = 140
TITLE_TILE_URL = "/api/covers/title-tile"


@dataclass(frozen=True)
class CoverUrls:
    thumb: str
    tile: str
    generated: bool  # True = a TITLE TILE (the entry has no cover)


@dataclass(frozen=True)
class WantBrief:
    """A want line as the table shows it."""

    platform: str
    format: CopyFormat | None  # None = "Either"


@dataclass(frozen=True)
class RowInfo:
    """What the table shows beyond the `SortItem`."""

    work_id: uuid.UUID
    original_title: str
    polish_title: str | None
    want_lines: tuple[WantBrief, ...]  # WANT (stage 31); empty = not wanted
    tags: tuple[str, ...]
    creators: tuple[str, ...]  # the MEDIUM's creator detail (README §6 columns)
    parts: int | None  # the MEDIUM's parts detail (album tracks, TV episodes)
    sections: int | None  # the MEDIUM's sections detail (TV seasons)
    session_id: uuid.UUID  # the SESSION whose STATUS the row shows (`shown_sessions`)
    rated_session_id: uuid.UUID  # the SESSION an inline rating edit writes to
    progress: float | None  # the latest SESSION's PROGRESS
    platform: str | None  # the latest SESSION's PLATFORM, else the COPIES' (`shown_platform`)
    unsplit: bool  # the rated SESSION shown is UNSPLIT
    unreleased: bool
    note_excerpt: str | None  # the newest THOUGHTS NOTE, shortened
    hidden_from_friends: bool  # VISIBILITY (stage 40)
    cover: CoverUrls


@dataclass(frozen=True)
class Library:
    policy_id: uuid.UUID | None  # None = the built-in default (nothing seeded yet)
    policy_name: str
    groups: list[Group]
    rows: Mapping[uuid.UUID, RowInfo]


class PolicyNotFoundError(LookupError):
    pass


def shown_in_period(entry: Entry, period_id: uuid.UUID) -> bool:
    """Whether the library's PERIOD filter shows an ENTRY (ADR-0022): the Backlog always (a
    Backlog SESSION has no PERIOD), an ENTRY none of whose SESSIONS has a PERIOD, and one with a
    SESSION in the chosen PERIOD."""
    if latest_session(entry.sessions).status is Status.BACKLOG:
        return True
    periods = {session.period_id for session in entry.sessions} - {None}
    return not periods or period_id in periods


@dataclass(frozen=True)
class ShownSessions:
    """The SESSIONS a library row stands for (ADR-0027, stage 51). In one PERIOD, an ENTRY with
    a SESSION there is shown by that PERIOD's SESSIONS (Lego Batman: Finished in Childhood,
    Dropped in 2026); otherwise, and in All periods, by all of them."""

    latest: EntrySession  # gives STATUS (and so the group); inline STATUS edits write here
    rated: EntrySession | None  # the latest rated one: ratings and UNSPLIT
    finish_date: date | None  # the newest finish date among them

    @property
    def rating_target(self) -> EntrySession:
        """Where an inline rating edit goes: the rated SESSION, else the shown one."""
        return self.rated or self.latest


def shown_sessions(entry: Entry, period_id: uuid.UUID | None) -> ShownSessions:
    in_period = [s for s in entry.sessions if period_id is not None and s.period_id == period_id]
    pool = in_period or list(entry.sessions)
    rated = [s for s in pool if s.quality is not None or s.enjoyment is not None]
    finished = [s.finish_date for s in pool if s.finish_date is not None]
    return ShownSessions(
        latest=latest_session(pool),
        rated=latest_session(rated) if rated else None,
        finish_date=max(finished) if finished else None,
    )


def is_period_favourite(
    entry: Entry,
    favourites: Mapping[uuid.UUID, frozenset[uuid.UUID]],
    period_id: uuid.UUID | None,
) -> bool:
    """Whether the library shows an ENTRY as ❤️ (ADR-0026). `favourites` maps a SESSION to the
    PERIODS it is ❤️ in. All periods (`period_id` None): a ❤️ in any PERIOD; one PERIOD: only a
    ❤️ in that PERIOD, so another PERIOD's ❤️ neither shows nor sorts there."""
    periods = (favourites.get(session.id, frozenset()) for session in entry.sessions)
    if period_id is None:
        return any(periods)
    return any(period_id in found for found in periods)


def favourite_periods(db: Session) -> dict[uuid.UUID, frozenset[uuid.UUID]]:
    """Every ❤️ row as SESSION → the PERIODS it is ❤️ in."""
    found: dict[uuid.UUID, set[uuid.UUID]] = {}
    for session_id, period_id in db.execute(
        select(PeriodFavourite.session_id, PeriodFavourite.period_id)
    ):
        found.setdefault(session_id, set()).add(period_id)
    return {session_id: frozenset(periods) for session_id, periods in found.items()}


def shown_platform(entry: Entry) -> str | None:
    """The Platform column (stage 48, ADR-0023): the latest SESSION's PLATFORM, else the
    PLATFORMS of the ENTRY's COPIES (a Steam COPY shows "Steam"). Fetched `details.platforms`
    is metadata only and never shown here."""
    latest = latest_session(entry.sessions)
    if latest.platform is not None:
        return latest.platform.name
    names = sorted({copy.platform.name for copy in entry.copies}, key=str.casefold)
    return ", ".join(names) or None


def keep_groups(groups: list[Group], kept: set[uuid.UUID]) -> list[Group]:
    """The groups with only the kept ENTRIES, in the same order; emptied groups are dropped."""
    filtered = (
        Group(group.key, group.label, tuple(i for i in group.items if i.item.entry_id in kept))
        for group in groups
    )
    return [group for group in filtered if group.items]


def title_tile_url(title: str, year: int | None, medium: Medium, kind: str) -> str:
    params: dict[str, str | int] = {"title": title, "medium": medium.value, "kind": kind}
    if year is not None:
        params["year"] = year
    return f"{TITLE_TILE_URL}?{urlencode(params)}"


def excerpt(text: str, limit: int = NOTE_EXCERPT_CHARS) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def _newest_note(sessions: list[EntrySession]) -> str | None:
    for session in sorted(sessions, key=lambda s: s.sequence, reverse=True):
        if session.note and session.note.strip():
            return excerpt(session.note)
    return None


def build_item(
    entry: Entry,
    preferences: Preferences,
    *,
    all_time: bool,
    period_favourite: bool,
    shown: ShownSessions | None = None,
) -> SortItem:
    """`shown` defaults to all SESSIONS (the All periods row)."""
    work = entry.work
    shown = shown or shown_sessions(entry, None)
    rated = shown.rated
    return SortItem(
        entry_id=entry.id,
        medium=work.medium,
        title=display_title(work.original_title, work.polish_title, preferences),
        release_date=work.release_date,
        release_precision=work.release_precision,
        length=work.length,
        priority=entry.priority,
        owned=bool(entry.copies),
        status=shown.latest.status,
        quality=rated.quality if rated else None,
        enjoyment=rated.enjoyment if rated else None,
        finish_date=shown.finish_date,
        added=entry.created_at,
        all_time=all_time,
        period_favourite=period_favourite,
        pin_position=entry.pin_position,
    )


def creators(work: Work) -> tuple[str, ...]:
    """The names in the WORK's creator detail (`creator_detail` in media.toml)."""
    key = load_media_settings()[work.medium].creator_detail
    value = work.details.get(key) if key else None
    if isinstance(value, list):
        return tuple(str(name) for name in value)
    return (str(value),) if value else ()


def parts(work: Work) -> int | None:
    """The WORK's number of parts (`parts_detail` in media.toml: album tracks, TV episodes)."""
    return _count(work, load_media_settings()[work.medium].parts_detail)


def sections(work: Work) -> int | None:
    """The WORK's number of sections (`sections_detail` in media.toml: TV seasons)."""
    return _count(work, load_media_settings()[work.medium].sections_detail)


def _count(work: Work, key: str | None) -> int | None:
    value = work.details.get(key) if key else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def cover_urls(item: SortItem, key: str | None) -> CoverUrls:
    """The current cover's thumb / tile, else TITLE TILE URLs."""
    if key is not None:
        return CoverUrls(derivative_url("thumb", key), derivative_url("tile", key), False)
    year = release_year(item)
    return CoverUrls(
        title_tile_url(item.title, year, item.medium, "thumb"),
        title_tile_url(item.title, year, item.medium, "tile"),
        True,
    )


def resolve_config(
    db: Session, medium: Medium | None, view: View | None, policy: SortPolicy | None
) -> tuple[uuid.UUID | None, str, SortPolicyConfig]:
    """The explicit policy, else the VIEW's / MEDIUM's / global default, else the built-in one."""
    chosen = policy or views.resolve_policy(db, medium, view)
    if chosen is not None:
        return chosen.id, chosen.name, views.policy_config(chosen)
    builtin = load_sort_defaults().policy[0]
    return None, builtin.name, builtin.config()


def load_library(
    db: Session,
    *,
    medium: Medium | None = None,
    view_id: uuid.UUID | None = None,
    policy_id: uuid.UUID | None = None,
    period_id: uuid.UUID | None = None,
    today: date | None = None,
) -> Library:
    """The sorted library. With `period_id` only the ENTRIES `shown_in_period` are kept, after
    sorting, so scores are those of the whole MEDIUM (ADR-0022); only that PERIOD's ❤️ counts
    for the ❤️ flag (ADR-0026), and a row's STATUS, ratings and finish date are its SESSIONS'
    in that PERIOD (`shown_sessions`, ADR-0027)."""
    view = None if view_id is None else views.get_view(db, view_id)
    if view_id is not None and view is None:
        raise PolicyNotFoundError("view not found")
    policy = None if policy_id is None else views.get_policy(db, policy_id)
    if policy_id is not None and policy is None:
        raise PolicyNotFoundError("sort policy not found")
    if period_id is not None and db.get(Period, period_id) is None:
        raise PolicyNotFoundError("period not found")
    if medium is None and view is not None:
        medium = view.medium
    chosen_id, chosen_name, config = resolve_config(db, medium, view, policy)
    preferences = load_preferences(db)

    query = (
        select(Entry)
        .join(Work, Work.id == Entry.work_id)
        .options(
            joinedload(Entry.work),
            selectinload(Entry.sessions).selectinload(EntrySession.platform),
            selectinload(Entry.copies).selectinload(Copy.platform),
            selectinload(Entry.want_lines).selectinload(WantLine.platform),
            selectinload(Entry.tags),
        )
    )
    if medium is not None:
        query = query.where(Work.medium == medium)
    entries = list(db.scalars(query).unique())

    current_covers = (
        select(Cover.entry_id, Cover.derivative_key)
        .join(Entry, Entry.id == Cover.entry_id)
        .join(Work, Work.id == Entry.work_id)
        .where(Cover.current.is_(True), Cover.rejected.is_(False))
    )
    if medium is not None:  # only the listed MEDIUM's covers (stage 51)
        current_covers = current_covers.where(Work.medium == medium)
    covers: dict[uuid.UUID, str | None] = dict(db.execute(current_covers).all())
    all_time = set(db.scalars(select(AllTimeItem.entry_id)))
    favourites = favourite_periods(db)

    items: list[SortItem] = []
    rows: dict[uuid.UUID, RowInfo] = {}
    day = today or date.today()
    for entry in entries:
        # In one PERIOD a row follows that PERIOD's SESSIONS (ADR-0027), before sorting.
        shown = shown_sessions(entry, period_id)
        item = build_item(
            entry,
            preferences,
            all_time=entry.id in all_time,
            period_favourite=is_period_favourite(entry, favourites, period_id),
            shown=shown,
        )
        items.append(item)
        latest = latest_session(entry.sessions)
        rows[entry.id] = RowInfo(
            work_id=entry.work.id,
            original_title=entry.work.original_title,
            polish_title=entry.work.polish_title,
            want_lines=tuple(
                sorted(
                    (WantBrief(line.platform.name, line.format) for line in entry.want_lines),
                    key=lambda w: w.platform.casefold(),
                )
            ),
            tags=tuple(sorted(tag.name for tag in entry.tags)),
            creators=creators(entry.work),
            parts=parts(entry.work),
            sections=sections(entry.work),
            session_id=shown.latest.id,
            rated_session_id=shown.rating_target.id,
            progress=latest.progress,
            platform=shown_platform(entry),
            unsplit=shown.rated.unsplit if shown.rated else False,
            unreleased=is_unreleased(item, day),
            note_excerpt=_newest_note(entry.sessions),
            hidden_from_friends=entry.hidden_from_friends,
            cover=cover_urls(item, covers.get(entry.id)),
        )

    groups = sort_items(
        items,
        config,
        today=day,
        unknown_priority=load_sort_defaults().score.unknown_priority,
    )
    if period_id is not None:
        kept = {entry.id for entry in entries if shown_in_period(entry, period_id)}
        groups = keep_groups(groups, kept)
    return Library(chosen_id, chosen_name, groups, rows)
