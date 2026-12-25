"""Preset DASHBOARD widgets (README §6), pure functions over `Facts`.

Every widget takes a `Scope`: the period mode and an optional period.
- `played`: the unit is a played SESSION (any STATUS but Backlog; a Backlog SESSION has no
  PERIOD), counted in its PERIOD; `period_id` keeps one PERIOD. The Backlog is counted apart.
- `release`: the unit is an ENTRY (its latest status, its representative ratings), counted in
  its release year; `year` keeps one release year.
"""

import uuid
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum

from mediary.dashboards.facts import EntryFact, Facts, SessionFact
from mediary.library.enums import Status
from mediary.library.listing import CoverUrls
from mediary.library.rules import MAX_RATING, MIN_RATING
from mediary.sorting.policy import HofTier, rating_value

NO_PERIOD_KEY = "none"
NO_PERIOD_LABEL = "No period"
UNKNOWN_YEAR_KEY = "unknown"
UNKNOWN_YEAR_LABEL = "Unknown release"

# Top-N rank of a played status: as the spreadsheet's StatusRank (finished, dropped, started).
STATUS_RANK: Mapping[Status, int] = {
    Status.FINISHED: 0,
    Status.DROPPED: 1,
    Status.IN_PROGRESS: 2,
    Status.PAUSED: 3,
}


class PeriodMode(StrEnum):
    PLAYED = "played"  # by the PERIOD a SESSION was played in
    RELEASE = "release"  # by the WORK's release year


class UnknownPeriodError(LookupError):
    pass


@dataclass(frozen=True)
class Scope:
    mode: PeriodMode = PeriodMode.PLAYED
    period_id: uuid.UUID | None = None  # played mode: only this PERIOD
    year: int | None = None  # release mode: only this release year
    label: str | None = None  # the period's name or the year, for display


@dataclass(frozen=True)
class Item:
    """One ENTRY (and, when it is about one, a SESSION) as a widget shows it."""

    entry_id: uuid.UUID
    session_id: uuid.UUID | None
    title: str
    release_year: int | None
    cover: CoverUrls
    status: Status
    quality: int | None  # 1-10
    enjoyment: int | None
    unsplit: bool
    tier: HofTier | None
    period_name: str | None = None  # the ❤️ list's PERIOD


@dataclass(frozen=True)
class CountRow:
    key: str  # a PERIOD id, a release year, or NO_PERIOD_KEY / UNKNOWN_YEAR_KEY
    label: str
    counts: Mapping[Status, int]  # every STATUS, zeros included

    @property
    def total(self) -> int:
        return sum(self.counts.values())


@dataclass(frozen=True)
class Bucket:
    rating: int  # 1-10 = 0.5-5 stars
    quality: int
    enjoyment: int


@dataclass(frozen=True)
class Distribution:
    buckets: tuple[Bucket, ...]
    rated: int
    unsplit: int  # of the rated, how many have UNSPLIT ratings (one score copied into both)


@dataclass(frozen=True)
class Scatter:
    points: tuple[Item, ...]
    excluded_unsplit: int


@dataclass(frozen=True)
class PeriodFavourites:
    """One PERIOD's favourites: its 🏆 entries played in it (🏆 order), then its ❤️ list."""

    period_id: uuid.UUID
    period_name: str
    items: tuple[Item, ...]


@dataclass(frozen=True)
class HofTables:
    all_time: tuple[Item, ...]  # the whole 🏆 list, in its order
    favourites: tuple[Item, ...]  # the scope's 🏆 entries, then its ❤️ ones
    by_period: tuple[PeriodFavourites, ...] = ()  # chronological; empty periods left out


@dataclass(frozen=True)
class YearTop:
    year: int
    items: tuple[Item, ...]


def resolve_scope(facts: Facts, mode: PeriodMode, period: str | None) -> Scope:
    """`period` is a PERIOD id or name (played) or a release year (release)."""
    if period is None:
        return Scope(mode)
    if mode is PeriodMode.RELEASE:
        try:
            year = int(period)
        except ValueError as error:
            raise ValueError(f"a release year is a number, got {period!r}") from error
        return Scope(mode, year=year, label=str(year))
    for fact in facts.periods:
        if str(fact.id) == period or fact.name == period:
            return Scope(mode, period_id=fact.id, label=fact.name)
    raise UnknownPeriodError(f"no period {period!r}")


def tier_of(facts: Facts, entry_id: uuid.UUID) -> HofTier | None:
    if entry_id in facts.all_time:
        return HofTier.ALL_TIME
    if entry_id in facts.favourite_entry_ids:
        return HofTier.PERIOD
    return None


def make_item(
    facts: Facts,
    entry: EntryFact,
    session: SessionFact | None = None,
    *,
    period_name: str | None = None,
) -> Item:
    """An entry-level item (latest status, representative ratings) unless a session is given."""
    rated = session if session is not None else entry.representative
    return Item(
        entry_id=entry.id,
        session_id=None if session is None else session.id,
        title=entry.title,
        release_year=entry.release_year,
        cover=entry.cover,
        status=(session or entry.latest).status,
        quality=None if rated is None else rated.quality,
        enjoyment=None if rated is None else rated.enjoyment,
        unsplit=False if rated is None else rated.unsplit,
        tier=tier_of(facts, entry.id),
        period_name=period_name,
    )


def played_sessions(
    facts: Facts, period_id: uuid.UUID | None
) -> list[tuple[EntryFact, SessionFact]]:
    """Every SESSION that isn't Backlog, in the PERIOD when one is given."""
    return [
        (entry, session)
        for entry in facts.entries
        for session in entry.sessions
        if session.status is not Status.BACKLOG
        and (period_id is None or session.period_id == period_id)
    ]


def backlog_count(facts: Facts, scope: Scope) -> int | None:
    """Backlog SESSIONS, shown next to the played counts. None where it doesn't apply: release
    mode (its rows already hold the Backlog) and a chosen PERIOD (Backlog has none)."""
    if scope.mode is not PeriodMode.PLAYED or scope.period_id is not None:
        return None
    return sum(1 for e in facts.entries for s in e.sessions if s.status is Status.BACKLOG)


def released_entries(facts: Facts, year: int | None) -> list[EntryFact]:
    return [e for e in facts.entries if year is None or e.release_year == year]


def rated_units(facts: Facts, scope: Scope) -> list[tuple[EntryFact, SessionFact]]:
    """Played: every rated SESSION in scope. Release: each ENTRY's representative SESSION."""
    if scope.mode is PeriodMode.PLAYED:
        return [(e, s) for e, s in played_sessions(facts, scope.period_id) if s.rated]
    return [
        (entry, rep)
        for entry in released_entries(facts, scope.year)
        if (rep := entry.representative) is not None
    ]


def _count_row(key: str, label: str, statuses: Iterable[Status]) -> CountRow:
    found = Counter(statuses)
    return CountRow(key, label, {status: found[status] for status in Status})


def counts(facts: Facts, scope: Scope) -> list[CountRow]:
    """Counts per period and STATUS. Played: played SESSIONS per PERIOD (then "No period").
    Release: ENTRIES by their status per release year (then "Unknown release"). Empty rows
    are left out."""
    rows: list[CountRow] = []
    if scope.mode is PeriodMode.PLAYED:
        by_period: dict[uuid.UUID | None, list[Status]] = {}
        for _, session in played_sessions(facts, scope.period_id):
            by_period.setdefault(session.period_id, []).append(session.status)
        rows = [
            _count_row(str(p.id), p.name, by_period[p.id])
            for p in facts.periods
            if p.id in by_period
        ]
        if None in by_period:
            rows.append(_count_row(NO_PERIOD_KEY, NO_PERIOD_LABEL, by_period[None]))
        return rows
    by_year: dict[int | None, list[Status]] = {}
    for entry in released_entries(facts, scope.year):
        by_year.setdefault(entry.release_year, []).append(entry.latest.status)
    years = sorted(year for year in by_year if year is not None)
    rows = [_count_row(str(year), str(year), by_year[year]) for year in years]
    if None in by_year:
        rows.append(_count_row(UNKNOWN_YEAR_KEY, UNKNOWN_YEAR_LABEL, by_year[None]))
    return rows


def distributions(facts: Facts, scope: Scope) -> Distribution:
    """QUALITY and ENJOYMENT RATING counts per half-star bucket."""
    units = [session for _, session in rated_units(facts, scope)]
    quality = Counter(s.quality for s in units if s.quality is not None)
    enjoyment = Counter(s.enjoyment for s in units if s.enjoyment is not None)
    return Distribution(
        buckets=tuple(
            Bucket(rating, quality[rating], enjoyment[rating])
            for rating in range(MIN_RATING, MAX_RATING + 1)
        ),
        rated=len(units),
        unsplit=sum(1 for s in units if s.unsplit),
    )


def scatter(facts: Facts, scope: Scope) -> Scatter:
    """Quality vs enjoyment: units with both ratings, UNSPLIT ones left out."""
    both = [
        (e, s)
        for e, s in rated_units(facts, scope)
        if s.quality is not None and s.enjoyment is not None
    ]
    return Scatter(
        points=tuple(make_item(facts, e, s) for e, s in both if not s.unsplit),
        excluded_unsplit=sum(1 for _, s in both if s.unsplit),
    )


def _in_scope(entry: EntryFact, scope: Scope) -> bool:
    if scope.mode is PeriodMode.RELEASE:
        return scope.year is None or entry.release_year == scope.year
    return scope.period_id is None or any(s.period_id == scope.period_id for s in entry.sessions)


def _session_in(entry: EntryFact, period_id: uuid.UUID | None) -> SessionFact | None:
    """The latest SESSION of the entry in the PERIOD (None without a period)."""
    if period_id is None:
        return None
    found = [s for s in entry.sessions if s.period_id == period_id]
    return found[-1] if found else None


def hof_tables(facts: Facts, scope: Scope) -> HofTables:
    """🏆 / ❤️ header tables: the whole ALL-TIME LIST, and the scope's favourites: its 🏆
    entries (by list position), then its ❤️ ones (by period, position), each entry once.
    Played + a PERIOD: that PERIOD's ❤️ list. Release + a year: ❤️ entries released that year."""
    entries = {entry.id: entry for entry in facts.entries}
    on_list = sorted(facts.all_time, key=lambda entry_id: facts.all_time[entry_id])
    all_time = tuple(make_item(facts, entries[i]) for i in on_list if i in entries)

    period_id = scope.period_id if scope.mode is PeriodMode.PLAYED else None
    favourites: list[Item] = [
        make_item(facts, entries[i], _session_in(entries[i], period_id))
        for i in on_list
        if i in entries and _in_scope(entries[i], scope)
    ]
    seen = {item.entry_id for item in favourites}
    sessions = {s.id: s for entry in facts.entries for s in entry.sessions}
    for favourite in facts.favourites:
        entry = entries.get(favourite.entry_id)
        if entry is None or favourite.entry_id in seen:
            continue
        if scope.mode is PeriodMode.PLAYED and period_id not in (None, favourite.period_id):
            continue
        if scope.mode is PeriodMode.RELEASE and not _in_scope(entry, scope):
            continue
        period = facts.period(favourite.period_id)
        favourites.append(
            make_item(
                facts,
                entry,
                sessions[favourite.session_id],
                period_name=None if period is None else period.name,
            )
        )
        seen.add(favourite.entry_id)
    return HofTables(all_time, tuple(favourites), favourites_by_period(facts, scope))


def favourites_by_period(facts: Facts, scope: Scope) -> tuple[PeriodFavourites, ...]:
    """The favourites grouped by the PERIOD they were favourites in, oldest first (S9.1, as the
    spreadsheet's yearly sheets): a 🏆 entry counts in every PERIOD it has a played (not Backlog)
    SESSION in, before that PERIOD's ❤️ list. Played + a PERIOD: only that one. Release + a year:
    only entries released that year."""
    entries = {entry.id: entry for entry in facts.entries}
    sessions = {s.id: s for entry in facts.entries for s in entry.sessions}
    on_list = sorted(facts.all_time, key=lambda entry_id: facts.all_time[entry_id])
    only = scope.period_id if scope.mode is PeriodMode.PLAYED else None
    groups: list[PeriodFavourites] = []
    for period in facts.periods:
        if only is not None and period.id != only:
            continue
        items: list[Item] = []
        seen: set[uuid.UUID] = set()
        for entry_id in on_list:
            entry = entries.get(entry_id)
            if entry is None or not _in_scope(entry, Scope(scope.mode, year=scope.year)):
                continue
            played = [
                s
                for s in entry.sessions
                if s.period_id == period.id and s.status is not Status.BACKLOG
            ]
            if played:
                items.append(make_item(facts, entry, played[-1], period_name=period.name))
                seen.add(entry_id)
        for favourite in facts.favourites:
            entry = entries.get(favourite.entry_id)
            if favourite.period_id != period.id or entry is None or entry.id in seen:
                continue
            if scope.mode is PeriodMode.RELEASE and not _in_scope(entry, scope):
                continue
            session = sessions[favourite.session_id]
            items.append(make_item(facts, entry, session, period_name=period.name))
            seen.add(entry.id)
        if items:
            groups.append(PeriodFavourites(period.id, period.name, tuple(items)))
    return tuple(groups)


def _played_session(entry: EntryFact, period_id: uuid.UUID | None) -> SessionFact | None:
    """The latest SESSION that was played (not Backlog), in the PERIOD when one is given."""
    played = [
        s
        for s in entry.sessions
        if s.status is not Status.BACKLOG and (period_id is None or s.period_id == period_id)
    ]
    return played[-1] if played else None


type TopRank = tuple[int, int, float, int, int, int, int, str]

_UNRATED = -1  # below every rating (1-10)


def _less_weighted(rep: SessionFact, quality_share: float) -> tuple[int, int]:
    """The tie-breaker after the blend: the rating the share weighs less (quality when
    s < 0.5, enjoyment when s > 0.5; at 0.5 enjoyment, then quality). Unset = lowest."""
    quality = _UNRATED if rep.quality is None else rep.quality
    enjoyment = _UNRATED if rep.enjoyment is None else rep.enjoyment
    if quality_share < 0.5:
        return quality, 0
    if quality_share > 0.5:
        return enjoyment, 0
    return enjoyment, quality


def top_rank(
    facts: Facts, entry: EntryFact, played: SessionFact, quality_share: float = 0.5
) -> TopRank:
    """Sort key, lower first (ADR-0020): HALL OF FAME tier (🏆, ❤️, rest) → rated before
    unrated → the blend quality * s + enjoyment * (1 - s) (`rating_value`; one set rating is
    used alone) → the less-weighted rating → replay count (played SESSIONS) → STATUS → title.
    Higher wins at every rating / count step. Ratings are the ENTRY's representative ones (K.1)."""
    tier = tier_of(facts, entry.id)
    tier_rank = {HofTier.ALL_TIME: 0, HofTier.PERIOD: 1, None: 2}[tier]
    rep = entry.representative
    blend = None if rep is None else rating_value(rep, quality_share)
    first, second = (_UNRATED, _UNRATED) if rep is None else _less_weighted(rep, quality_share)
    replays = sum(1 for s in entry.sessions if s.status is not Status.BACKLOG)
    return (
        tier_rank,
        1 if blend is None else 0,
        -round(blend or 0.0, 9),
        -first,
        -second,
        -replays,
        STATUS_RANK[played.status],
        entry.title.casefold(),
    )


def top_by_year(facts: Facts, scope: Scope, n: int, quality_share: float = 0.5) -> list[YearTop]:
    """The top N played ENTRIES per release year (unknown years left out), ranked by
    `top_rank` with the given quality share. Played + a PERIOD: entries played in it.
    Release + a year: that year only."""
    by_year: dict[int, list[tuple[TopRank, Item]]] = {}
    period_id = scope.period_id if scope.mode is PeriodMode.PLAYED else None
    for entry in facts.entries:
        year = entry.release_year
        if year is None or (scope.mode is PeriodMode.RELEASE and scope.year not in (None, year)):
            continue
        played = _played_session(entry, period_id)
        if played is None:
            continue
        item = replace(make_item(facts, entry), session_id=played.id, status=played.status)
        by_year.setdefault(year, []).append((top_rank(facts, entry, played, quality_share), item))
    return [
        YearTop(year, tuple(item for _, item in sorted(ranked, key=lambda pair: pair[0])[:n]))
        for year, ranked in sorted(by_year.items())
    ]
