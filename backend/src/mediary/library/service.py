"""Database operations on ENTRIES, SESSIONS, COPIES and PINS (README §5).

Functions change the session they are given and flush; the caller commits. Domain rules stay
in `mediary.library.rules`.
"""

import tomllib
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import cache
from importlib import resources
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from mediary.hall_of_fame.models import PeriodFavourite
from mediary.hall_of_fame.service import (
    reconcile_period_favourites,
    renumber_all_time,
    renumber_period,
)
from mediary.imports.matching import normalise_title
from mediary.library.enums import (
    CopyFormat,
    DatePrecision,
    Medium,
    PeriodKind,
    PlatformKind,
    Status,
)
from mediary.library.models import (
    Copy,
    Entry,
    EntrySession,
    Period,
    Platform,
    Tag,
    WantLine,
    Work,
    WorkExternalId,
)
from mediary.library.rules import (
    assign_period,
    dates_in_order,
    new_entry,
    queue_replay,
    stars_to_rating,
)
from mediary.security.ids import valid_ids

# --- Errors ----------------------------------------------------------------------------------


class NotFoundError(LookupError):
    """No such ENTRY, SESSION, COPY, PERIOD or PLATFORM."""


class DuplicateWorkError(ValueError):
    """An external ID of the new WORK already belongs to another one."""

    by_title = False  # True: only the title (+ year) matched, so the user may add it anyway

    def __init__(self, source: str, value: str, entry_id: uuid.UUID | None) -> None:
        super().__init__(f"{source}:{value} already belongs to another entry")
        self.entry_id = entry_id


class SameTitleError(DuplicateWorkError):
    """A WORK of the same MEDIUM with the same title (and year, when both are known) exists."""

    by_title = True

    def __init__(self, title: str, entry_id: uuid.UUID | None) -> None:
        ValueError.__init__(self, f"{title} is already in the library")
        self.entry_id = entry_id


class LastSessionError(ValueError):
    """An ENTRY always keeps at least one SESSION."""


class PlatformMediumError(ValueError):
    """A PLATFORM of another MEDIUM (a Blu-ray for a game; round 4, S26 note 4)."""


# --- Reference data --------------------------------------------------------------------------


@cache
def link_templates() -> Mapping[str, str]:
    text = (
        resources.files("mediary.library")
        .joinpath("defaults/external_links.toml")
        .read_text("utf-8")
    )
    return tomllib.loads(text)


def external_link(source: str, value: str) -> str | None:
    template = link_templates().get(source)
    return None if template is None else template.format(id=value)


def period_order(period: Period) -> tuple[bool, date, str]:
    """Undated periods first (e.g. Childhood), then by start date, then name."""
    return period.start_date is not None, period.start_date or date.min, period.name


def list_periods(db: Session) -> list[Period]:
    return sorted(db.scalars(select(Period)), key=period_order)


def prune_empty_yearly_periods(db: Session) -> int:
    """Delete automatic yearly PERIODS that no SESSION and no favourite uses any more (a date
    typed by mistake must not leave e.g. a "1900" period behind). Returns how many went."""
    used_by_session = select(EntrySession.period_id).where(EntrySession.period_id.is_not(None))
    used_by_favourite = select(PeriodFavourite.period_id)
    empty = db.scalars(
        select(Period).where(
            Period.kind == PeriodKind.YEARLY,
            Period.id.not_in(used_by_session),
            Period.id.not_in(used_by_favourite),
        )
    ).all()
    for period in empty:
        db.delete(period)
    db.flush()
    return len(empty)


def list_platforms(db: Session, medium: Medium | None = None) -> list[Platform]:
    """Every PLATFORM by name, or those for one MEDIUM."""
    rows = db.scalars(select(Platform).order_by(Platform.name))
    return [platform for platform in rows if medium is None or platform.fits(medium)]


def _get[T](db: Session, model: type[T], record_id: uuid.UUID, label: str) -> T:
    found = db.get(model, record_id)
    if found is None:
        raise NotFoundError(f"{label} not found")
    return found


# --- Entries ---------------------------------------------------------------------------------


def load_entry(db: Session, entry_id: uuid.UUID) -> Entry:
    """An ENTRY with everything the entry page shows loaded."""
    entry = db.scalars(
        select(Entry)
        .where(Entry.id == entry_id)
        .options(
            selectinload(Entry.work).selectinload(Work.external_ids),
            selectinload(Entry.sessions).options(
                selectinload(EntrySession.period),
                selectinload(EntrySession.platform),
                selectinload(EntrySession.imported_scores),
            ),
            selectinload(Entry.copies).selectinload(Copy.platform),
            selectinload(Entry.want_lines).selectinload(WantLine.platform),
            selectinload(Entry.tags),
        )
    ).one_or_none()
    if entry is None:
        raise NotFoundError("entry not found")
    return entry


@dataclass(frozen=True)
class NewWork:
    """A WORK to create: typed by hand, or taken from a SOURCE candidate (with its IDs)."""

    medium: Medium
    title: str
    polish_title: str | None = None
    release_date: date | None = None
    release_precision: DatePrecision = DatePrecision.UNKNOWN
    length: float | None = None
    external_ids: Mapping[str, str] | None = None
    details: Mapping[str, Any] | None = None
    priority: int | None = None
    allow_same_title: bool = False  # the user confirmed it is not the same WORK


def normalise_date(
    day: date | None, precision: DatePrecision | None
) -> tuple[date | None, DatePrecision]:
    """A date at its precision: `year` → 1 Jan, `month` → day 1; no date → `unknown`."""
    if day is None or precision is DatePrecision.UNKNOWN:
        return None, DatePrecision.UNKNOWN
    match precision:
        case DatePrecision.YEAR:
            return day.replace(month=1, day=1), DatePrecision.YEAR
        case DatePrecision.MONTH:
            return day.replace(day=1), DatePrecision.MONTH
        case _:
            return day, DatePrecision.DAY


def create_entry(db: Session, new: NewWork) -> Entry:
    """A new WORK + ENTRY with one Backlog SESSION. Refuses an external ID already in use;
    a malformed one (not its SOURCE's pattern) is dropped with a logged warning."""
    ids = valid_ids(new.external_ids or {})
    for source, value in ids.items():
        taken = db.execute(
            select(WorkExternalId.id, Entry.id)
            .outerjoin(Entry, Entry.work_id == WorkExternalId.work_id)
            .where(WorkExternalId.source == source, WorkExternalId.value == value)
        ).first()
        if taken is not None:
            raise DuplicateWorkError(source, value, taken[1])
    release_date, precision = normalise_date(new.release_date, new.release_precision)
    if not new.allow_same_title:
        same = same_title_entry(db, new.medium, new.title, release_date)
        if same is not None:
            raise SameTitleError(new.title, same)
    work = Work(
        medium=new.medium,
        original_title=new.title,
        polish_title=new.polish_title,
        release_date=release_date,
        release_precision=precision,
        length=new.length,
        details=dict(new.details or {}),
        external_ids=[WorkExternalId(source=s, value=v) for s, v in ids.items()],
    )
    entry = new_entry(work, priority=new.priority)
    db.add(entry)
    db.flush()
    return entry


def same_title_entry(
    db: Session, medium: Medium, title: str, release: date | None
) -> uuid.UUID | None:
    """The ENTRY of a WORK with the README fingerprint of the new one: same MEDIUM and
    normalised title (original or Polish), and the same release year when both are known."""
    key = normalise_title(title)
    rows = db.execute(
        select(Work.original_title, Work.polish_title, Work.release_date, Entry.id)
        .join(Entry, Entry.work_id == Work.id)
        .where(Work.medium == medium)
    )
    for original, polish, released, entry_id in rows:
        if key not in {normalise_title(original), normalise_title(polish or "")}:
            continue
        if release is None or released is None or release.year == released.year:
            return entry_id
    return None


def entries_by_external_id(
    db: Session, ids: Iterable[tuple[str, str]]
) -> dict[tuple[str, str], uuid.UUID]:
    """The ENTRY owning each of the given (source, value) external IDs, where one does."""
    wanted = set(ids)
    if not wanted:
        return {}
    rows = db.execute(
        select(WorkExternalId.source, WorkExternalId.value, Entry.id)
        .join(Entry, Entry.work_id == WorkExternalId.work_id)
        .where(WorkExternalId.value.in_({value for _, value in wanted}))
    )
    return {
        (source, value): entry_id for source, value, entry_id in rows if (source, value) in wanted
    }


def _tags(db: Session, names: list[str]) -> list[Tag]:
    wanted = list(dict.fromkeys(name.strip() for name in names if name.strip()))
    existing = {tag.name: tag for tag in db.scalars(select(Tag).where(Tag.name.in_(wanted)))}
    for name in wanted:
        if name not in existing:
            existing[name] = Tag(name=name)
            db.add(existing[name])
    return [existing[name] for name in wanted]


def update_entry(db: Session, entry: Entry, changes: Mapping[str, Any]) -> Entry:
    """Apply the given fields among priority (None clears it), tags (names) and the
    "Hide from friends" flag (stage 40). WANT is its
    own lines (`mediary.library.wanted`, stage 31)."""
    if "priority" in changes:
        entry.priority = changes["priority"]
    if "tags" in changes:
        entry.tags = _tags(db, list(changes["tags"]))
    if "hidden_from_friends" in changes:
        entry.hidden_from_friends = bool(changes["hidden_from_friends"])
    if "protected" in changes:  # PROTECTED (stage 48): None = the MEDIUM's default
        value = changes["protected"]
        entry.protected = None if value is None else bool(value)
    db.flush()
    return entry


def delete_entry(db: Session, entry: Entry) -> None:
    """Delete the ENTRY and its WORK (sessions, copies, covers and HoF items go with them)."""
    medium = entry.work.medium
    session_ids = [session.id for session in entry.sessions]
    periods = set(
        db.scalars(
            select(PeriodFavourite.period_id).where(PeriodFavourite.session_id.in_(session_ids))
        )
    )
    db.delete(entry)
    db.delete(entry.work)
    db.flush()
    db.expire_all()
    renumber_all_time(db, medium)
    for period_id in periods:
        renumber_period(db, period_id, medium)
    prune_empty_yearly_periods(db)


# --- Sessions --------------------------------------------------------------------------------

SESSION_FIELDS = frozenset(
    {
        "status",
        "start_date",
        "start_precision",
        "finish_date",
        "finish_precision",
        "period_id",
        "quality",
        "enjoyment",
        "progress",
        "note",
        "platform_id",
        "confirm_split",
    }
)


def get_session(db: Session, session_id: uuid.UUID) -> EntrySession:
    return _get(db, EntrySession, session_id, "session")


def _rating(stars: float | None) -> int | None:
    return None if stars is None else stars_to_rating(stars)


def update_session(db: Session, session: EntrySession, changes: Mapping[str, Any]) -> EntrySession:
    """Apply the given fields. Ratings are in stars (0.5-5).

    Editing either rating, or `confirm_split`, clears UNSPLIT. A dated session's PERIOD follows
    its dates (placed again when the dates or the status change); `period_id` sets the PERIOD
    by hand only while the session has no date. A Backlog SESSION has no PERIOD (README §5):
    going back to Backlog clears it, and one can't be set on it.
    """
    unknown = set(changes) - SESSION_FIELDS
    if unknown:
        raise ValueError(f"unknown session fields: {sorted(unknown)}")
    new_dates: dict[str, tuple[date | None, DatePrecision]] = {}
    for which in ("start", "finish"):
        if f"{which}_date" in changes or f"{which}_precision" in changes:
            day = changes.get(f"{which}_date", getattr(session, f"{which}_date"))
            precision = changes.get(f"{which}_precision") or (
                DatePrecision.DAY
                if f"{which}_date" in changes
                else getattr(session, f"{which}_precision")
            )
            new_dates[which] = normalise_date(day, DatePrecision(precision))
    start = new_dates.get("start", (session.start_date, session.start_precision))
    finish = new_dates.get("finish", (session.finish_date, session.finish_precision))
    if new_dates and not dates_in_order(*start, *finish):
        raise ValueError("the finish date is before the start date")
    dated = start[0] is not None or finish[0] is not None
    if "period_id" in changes and dated:
        raise ValueError("a dated session's period follows its dates; clear them to pick one")
    backlog = Status(changes.get("status", session.status)) is Status.BACKLOG
    if backlog and changes.get("period_id") is not None:
        raise ValueError("a Backlog session has no period")
    old_period_id = session.period_id
    if "status" in changes:
        session.status = Status(changes["status"])
    for which, (value, precision) in new_dates.items():
        setattr(session, f"{which}_date", value)
        setattr(session, f"{which}_precision", precision)
    dates_changed = bool(new_dates)
    for rating in ("quality", "enjoyment"):
        if rating in changes:
            setattr(session, rating, _rating(changes[rating]))
            session.unsplit = False
    if changes.get("confirm_split"):
        session.unsplit = False
    if "progress" in changes:
        session.progress = changes["progress"]
    if "note" in changes:
        session.note = changes["note"] or None
    if "platform_id" in changes:
        platform_id = changes["platform_id"]
        session.platform = (
            None
            if platform_id is None
            else platform_for(db, platform_id, session.entry.work.medium)
        )
    if "period_id" in changes:
        period_id = changes["period_id"]
        session.period = None if period_id is None else _get(db, Period, period_id, "period")
    elif dates_changed or "status" in changes:
        assign_period(session, list(db.scalars(select(Period))))
    cleared = backlog and session.period is not None
    if cleared:
        session.period = None
    db.flush()
    if session.period_id != old_period_id:
        # The session's ❤️ leaves the old PERIOD: removed, or moved along for a 🏆 ENTRY.
        reconcile_period_favourites(db, [session.id])
    if dates_changed or cleared or "status" in changes or "period_id" in changes:
        prune_empty_yearly_periods(db)
    return session


def add_session(db: Session, entry: Entry, changes: Mapping[str, Any]) -> EntrySession:
    """A new Backlog SESSION after the latest (queue a replay), then the given fields."""
    session = queue_replay(entry)
    db.flush()
    return update_session(db, session, changes) if changes else session


def delete_session(db: Session, session: EntrySession) -> None:
    entry = session.entry
    if len(entry.sessions) <= 1:
        raise LastSessionError("an entry keeps at least one session")
    periods = set(
        db.scalars(
            select(PeriodFavourite.period_id).where(PeriodFavourite.session_id == session.id)
        )
    )
    medium = entry.work.medium
    entry.sessions.remove(session)
    db.flush()
    db.expire_all()
    for period_id in periods:
        renumber_period(db, period_id, medium)
    prune_empty_yearly_periods(db)


# --- Copies ----------------------------------------------------------------------------------


def get_copy(db: Session, copy_id: uuid.UUID) -> Copy:
    return _get(db, Copy, copy_id, "copy")


def platform_for(
    db: Session, platform_id: uuid.UUID, medium: Medium, *, either_ok: bool = False
) -> Platform:
    """The PLATFORM a COPY, SESSION or want line of a `medium` ENTRY may point at: one of that
    MEDIUM, never hardware (stage 31). The "Either" PLATFORM (kind any) only when `either_ok`
    (want lines)."""
    platform = _get(db, Platform, platform_id, "platform")
    if platform.kind is PlatformKind.HARDWARE:
        raise PlatformMediumError(f"{platform.name} is hardware, not a platform for an entry")
    if platform.kind is PlatformKind.ANY and not either_ok:
        raise PlatformMediumError(f"{platform.name} is only for want lines")
    if not platform.fits(medium):
        raise PlatformMediumError(f"{platform.name} is not a platform for {medium.value}s")
    return platform


def _implied_format(platform: Platform) -> CopyFormat:
    if platform.format is None:
        raise PlatformMediumError(f"{platform.name} implies no format (physical or digital)")
    return platform.format


def add_copy(db: Session, entry: Entry, platform_id: uuid.UUID) -> Copy:
    """A new COPY. Its PLATFORM implies its format (a 3DS copy is physical, Steam digital)."""
    platform = platform_for(db, platform_id, entry.work.medium)
    copy = Copy(entry=entry, platform=platform, format=_implied_format(platform))
    db.add(copy)
    db.flush()
    return copy


def update_copy(db: Session, copy: Copy, platform_id: uuid.UUID | None) -> Copy:
    if platform_id is not None:
        platform = platform_for(db, platform_id, copy.entry.work.medium)
        copy.platform, copy.format = platform, _implied_format(platform)
    db.flush()
    return copy


def delete_copy(db: Session, copy: Copy) -> None:
    db.delete(copy)
    db.flush()


# --- Pins ------------------------------------------------------------------------------------


def pin(db: Session, entry: Entry) -> Entry:
    """PIN the entry after the MEDIUM's other pinned entries (no change if already pinned)."""
    if entry.pin_position is None:
        last = db.scalar(
            select(func.max(Entry.pin_position))
            .join(Work, Work.id == Entry.work_id)
            .where(Work.medium == entry.work.medium)
        )
        entry.pin_position = 0 if last is None else last + 1
        db.flush()
    return entry


def unpin(db: Session, entry: Entry) -> Entry:
    entry.pin_position = None
    db.flush()
    return entry


def reorder_pins(db: Session, entry_ids: list[uuid.UUID]) -> list[Entry]:
    """Pin the entries in the given order (a group's pinned rows after a drag)."""
    entries = {
        entry.id: entry for entry in db.scalars(select(Entry).where(Entry.id.in_(entry_ids)))
    }
    missing = [str(entry_id) for entry_id in entry_ids if entry_id not in entries]
    if missing:
        raise NotFoundError(f"entries not found: {', '.join(missing)}")
    for position, entry_id in enumerate(entry_ids):
        entries[entry_id].pin_position = position
    db.flush()
    return [entries[entry_id] for entry_id in entry_ids]
