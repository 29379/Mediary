"""The spreadsheet IMPORTER: period sheets → WORKS, ENTRIES, SESSIONS, PERIODS and HALL OF FAME.

Re-runnable: every row is linked to its SESSION through (sheet, normalised title), so a
second run updates in place and a run on an unchanged file changes nothing. Ratings the
user has already split in the app are never overwritten.
"""

from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.covers.storage import CoverStore
from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.hall_of_fame.rules import add_period_favourite, add_to_all_time, is_over_cap
from mediary.hall_of_fame.service import period_items, played_counts
from mediary.imports.links import ImportLink, load_links
from mediary.imports.report import ImportReport, reconcile_favourites
from mediary.imports.spreadsheet.covers import import_covers
from mediary.imports.spreadsheet.mapper import (
    Favourite,
    GameGroup,
    GameRow,
    SheetSpec,
    SpreadsheetSpec,
    group_rows,
    header_columns,
    load_spec,
    map_row,
    release,
    spread_years,
)
from mediary.imports.spreadsheet.reader import open_workbook
from mediary.library import locks, protection
from mediary.library.deletions import BLOCKED, Deletions
from mediary.library.enums import DatePrecision, Medium, PeriodKind, Status
from mediary.library.models import Entry, EntrySession, ImportedScore, Period, Platform, Work
from mediary.library.period_settings import load_period_settings
from mediary.library.rules import (
    assign_period,
    ensure_yearly_period,
    is_dated,
    new_entry,
    queue_replay,
    stars_to_rating,
)
from mediary.library.service import period_order
from mediary.preferences.service import hof_caps, load_preferences, period_cap_for

IMPORTER = "spreadsheet"
MEDIUM = Medium.GAME


def read_rows(path: Path, spec: SpreadsheetSpec, report: ImportReport) -> Iterator[GameRow]:
    """Stream the mapped rows of every period sheet. Missing sheets are reported, not fatal."""
    with open_workbook(path) as workbook:
        for sheet in spec.sheets:
            if sheet.name not in workbook.sheet_names:
                report.warn(f"sheet {sheet.name!r} not found; skipped")
                continue
            rows = workbook.rows(sheet.name)
            header = next(rows, None)
            if header is None:
                report.warn(f"sheet {sheet.name!r} is empty; skipped")
                continue
            try:
                columns = header_columns(header.cells, spec.headers)
            except ValueError as error:
                report.warn(f"sheet {sheet.name!r}: {error}; skipped")
                continue
            count = 0
            for row in rows:
                mapped = map_row(sheet.name, row.number, row.cells, columns, spec)
                report.warnings.extend(mapped.warnings)
                if mapped.row is not None:
                    count += 1
                    yield mapped.row
            report.counts[f"rows {sheet.name}"] = count


def _set(target: Any, field: str, value: object) -> bool:
    """Set `target.field` when it differs. Returns whether anything changed."""
    if getattr(target, field) == value:
        return False
    setattr(target, field, value)
    return True


def _refines_year(work: Work, year: int | None) -> bool:
    """The WORK already has a month or day date (from enrichment) in the sheet's year."""
    return (
        year is not None
        and work.release_date is not None
        and work.release_date.year == year
        and work.release_precision in (DatePrecision.DAY, DatePrecision.MONTH)
    )


class _Import:
    """One run over one database session. Reference data is loaded once, up front."""

    def __init__(self, db: Session, spec: SpreadsheetSpec, report: ImportReport) -> None:
        self.db = db
        self.spec = spec
        self.report = report
        self.links = load_links(db, IMPORTER)
        self.periods = list(db.scalars(select(Period)))
        self.platforms = {platform.name: platform for platform in db.scalars(select(Platform))}
        # PROTECTED entries and DELETED ENTRIES (stage 48, ADR-0023).
        self.defaults = protection.load_defaults(db)
        self.deleted = Deletions.load(db)
        # ENTRIES this run created: their pictures are imported even under the MEDIUM's
        # protected default (ADR-0027).
        self.created: set[Entry] = set()
        self.sheet_periods: dict[str, Period] = {}
        self.spread: dict[str, int] = {}  # source_key → year, for `years` sheets
        self.caps = hof_caps(load_preferences(db), MEDIUM)
        self.all_time_cap = self.caps.all_time
        self.all_time = list(
            db.scalars(
                select(AllTimeItem)
                .where(AllTimeItem.medium == MEDIUM)
                .options(selectinload(AllTimeItem.entry))
                .order_by(AllTimeItem.position)
            )
        )
        self.favourites: dict[Period, list[PeriodFavourite]] = defaultdict(list)
        for favourite in db.scalars(
            select(PeriodFavourite)
            .where(PeriodFavourite.medium == MEDIUM)
            .options(selectinload(PeriodFavourite.period), selectinload(PeriodFavourite.session))
            .order_by(PeriodFavourite.position)
        ):
            self.favourites[favourite.period].append(favourite)

    def yearly(self, year: int) -> Period:
        period = ensure_yearly_period(year, self.periods)
        if period not in self.periods:
            self.db.add(period)
            self.periods.append(period)
            self.report.count("periods created")
        return period

    def row_period(self, session: EntrySession, row: GameRow, sheet: SheetSpec) -> Period:
        """A dated session's PERIOD follows its dates. On a `years` sheet a session already in
        one of the sheet's years stays there; a new one gets its spread year."""
        if is_dated(session):
            placed = assign_period(session, self.periods)
            if placed is not None:
                if placed not in self.periods:
                    self.periods.append(placed)
                return placed
        if sheet.years is not None:
            if session.period is not None and session.period.name in map(str, sheet.years):
                return session.period
            return self.yearly(self.spread[row.source_key])
        return self.period(sheet)

    def period(self, sheet: SheetSpec) -> Period:
        cached = self.sheet_periods.get(sheet.name)
        if cached is not None:
            return cached
        if sheet.year is not None:
            period = ensure_yearly_period(sheet.year, self.periods)
        else:
            name = sheet.period or sheet.name
            bucket = next((b for b in load_period_settings().buckets if b.name == name), None)
            start, end = (bucket.start, bucket.end) if bucket else (sheet.start, sheet.end)
            period = next((p for p in self.periods if p.name == name), None) or Period(
                name=name, kind=PeriodKind.CUSTOM, start_date=start, end_date=end
            )
        if period not in self.periods:
            self.db.add(period)
            self.periods.append(period)
            self.report.count("periods created")
        self.sheet_periods[sheet.name] = period
        return period

    def platform(self, name: str | None) -> Platform | None:
        if name is None:
            return None
        platform = self.platforms.get(name)
        if platform is None:
            platform = Platform(name=name, media=[Medium.GAME.value])
            self.db.add(platform)
            self.platforms[name] = platform
            self.report.warn(f"platform {name!r} was not in the list; added")
        return platform

    def group(self, group: GameGroup, sheets: dict[str, SheetSpec]) -> None:
        linked = [self.links.get(row.source_key) for row in group.rows]
        existing = next((session for session in linked if session is not None), None)
        if existing is not None and protection.is_protected(existing.entry, self.defaults):
            # PROTECTED (stage 48): nothing of the group is written, nor any of its rows linked.
            self.report.count(protection.SKIPPED)
            self.report.skipped += len(group.rows)
            return
        keys = [row.source_key for row in group.rows]
        if existing is None and self.deleted.blocked(IMPORTER, keys):
            self.report.count(BLOCKED)
            self.report.skipped += len(group.rows)
            return
        if existing is None:
            work = Work(medium=MEDIUM, original_title=group.latest.title)
            entry = new_entry(work)
            self.db.add(entry)
            self.created.add(entry)
            unused: EntrySession | None = entry.sessions[0]
            self.report.count("works created")
        else:
            entry, work, unused = existing.entry, existing.entry.work, None
        if len(group.rows) > 1:
            self.report.count("merged works")

        release_date, precision = release(group.year)
        if _refines_year(work, group.year):
            release_date, precision = work.release_date, work.release_precision
        # Fields the user edited in the app keep their value (`mediary.library.locks`).
        kept = self.report.count
        entry_changed = any(
            [
                locks.write(work, "original_title", group.latest.title, kept),
                locks.write(work, "release_date", (release_date, precision), kept),
                # No hours in the sheet keeps a LENGTH found by enrichment.
                group.hours is not None and locks.write(work, "length", group.hours, kept),
                _set(entry, "priority", group.priority),
            ]
        )
        if any(row.favourite is Favourite.ALL_TIME for row in group.rows):
            entry_changed |= self.add_all_time(entry)

        for row, session in zip(group.rows, linked, strict=True):
            created = session is None
            if session is None:
                session = unused if unused is not None else queue_replay(entry)
                unused = None
                self.db.add(
                    ImportLink(importer=IMPORTER, source_key=row.source_key, session=session)
                )
                self.links[row.source_key] = session
            changed = self.session(session, row, sheets[row.sheet])
            if row is group.latest:
                changed |= entry_changed
            if created:
                self.report.created += 1
            elif changed:
                self.report.updated += 1
            else:
                self.report.skipped += 1

    def session(self, session: EntrySession, row: GameRow, sheet: SheetSpec) -> bool:
        status_changed = _set(session, "status", row.status)
        before = session.period
        backlog = row.status is Status.BACKLOG
        # A Backlog SESSION has no PERIOD (README §5); only its ❤️ (if any) names the sheet's.
        heart_period: Period | None = None
        if not backlog or row.favourite is Favourite.PERIOD:
            heart_period = self.row_period(session, row, sheet)  # may place a dated session
        period = None if backlog else heart_period
        changed = any(
            [
                status_changed,
                period is not before,
                _set(session, "period", period),
                # A blank cell keeps the SESSION's PLATFORM (stage 48: set by hand, maybe).
                row.platform is not None and _set(session, "platform", self.platform(row.platform)),
                _set(session, "note", row.note),
                self.ratings(session, row),
            ]
        )
        if row.favourite is Favourite.PERIOD and heart_period is not None:
            changed |= self.add_favourite(heart_period, session)
        return changed

    def ratings(self, session: EntrySession, row: GameRow) -> bool:
        """IMPORTED SCORE kept as is; both ratings copied (UNSPLIT) unless the user split them
        or they came from elsewhere (e.g. a saved-page conflict pick, K.9)."""
        low, high = self.spec.rating_scale
        score = next((s for s in session.imported_scores if s.source == IMPORTER), None)
        previous = None if score is None else stars_to_rating(score.value)
        changed = False
        if row.rating is None and score is not None:
            session.imported_scores.remove(score)
            changed = True
        elif row.rating is not None and score is None:
            session.imported_scores.append(
                ImportedScore(source=IMPORTER, value=row.rating, scale_min=low, scale_max=high)
            )
            changed = True
        elif row.rating is not None and score is not None:
            changed = _set(score, "value", float(row.rating))
        rated = session.quality is not None or session.enjoyment is not None
        from_the_sheet = session.unsplit and (session.quality, session.enjoyment) == (
            previous,
            previous,
        )
        if rated and not from_the_sheet:
            return changed
        rating = None if row.rating is None else stars_to_rating(row.rating)
        return any(
            [
                changed,
                _set(session, "quality", rating),
                _set(session, "enjoyment", rating),
                _set(session, "unsplit", rating is not None),
            ]
        )

    def add_all_time(self, entry: Entry) -> bool:
        item = add_to_all_time(self.all_time, entry, self.all_time_cap, allow_over_cap=True)
        if item in self.all_time:
            return False
        self.db.add(item)
        self.all_time.append(item)
        return True

    def add_favourite(self, period: Period, session: EntrySession) -> bool:
        """The cap isn't checked here (imports may go over it); `report_over_cap` names the
        PERIODS over their calculated cap once every session is placed. Another session of
        the same ENTRY already on the list hands its ❤️ over (one per ENTRY per PERIOD)."""
        items = self.favourites[period]
        if any(item.session is session for item in items):
            return False
        item = add_period_favourite(items, period, session, 1, allow_over_cap=True)
        if item not in items:
            self.db.add(item)
            items.append(item)
        return True

    def report_over_cap(self) -> None:
        if is_over_cap(len(self.all_time), self.all_time_cap):
            self.report.add_over_cap(f"🏆 {MEDIUM}", len(self.all_time), self.all_time_cap)
        self.db.flush()
        played = played_counts(self.db, MEDIUM)
        # Read again: `reconcile_favourites` may have moved or removed rows of the cache.
        lists: dict[Period, list[PeriodFavourite]] = defaultdict(list)
        for favourite in period_items(self.db, MEDIUM):
            lists[favourite.period].append(favourite)
        for period, items in sorted(lists.items(), key=lambda pair: period_order(pair[0])):
            cap = period_cap_for(self.caps, played.get(period.id, 0))
            if is_over_cap(len(items), cap):
                self.report.add_over_cap(f"❤️ {period.name} {MEDIUM}", len(items), cap)


def import_spreadsheet(
    db: Session,
    path: Path,
    *,
    dry_run: bool = False,
    spec: SpreadsheetSpec | None = None,
    covers: CoverStore | None = None,
) -> ImportReport:
    """Import the period sheets into `db` (flushed, not committed: the caller decides).
    With `covers`, each row's picture is imported too (only counted in a dry run)."""
    spec = spec or load_spec()
    report = ImportReport(importer=IMPORTER, dry_run=dry_run)
    rows = list(read_rows(path, spec, report))
    report.read = len(rows)
    groups, warnings = group_rows(rows, spec.sheets)
    report.warnings.extend(warnings)
    run = _Import(db, spec, report)
    sheets = {sheet.name: sheet for sheet in spec.sheets}
    run.spread = {
        key: year for sheet in spec.sheets for key, year in spread_years(groups, sheet).items()
    }
    for group in groups:
        run.group(group, sheets)
    db.flush()
    # A ❤️ left on a PERIOD its session moved out of; then the empty yearly PERIODS (e.g. a
    # year left with only Backlog rows) are pruned.
    reconcile_favourites(db, report)
    run.report_over_cap()
    if covers is not None:
        store = None if dry_run else covers
        import_covers(db, path, spec, rows, run.links, report, store, new_entries=run.created)
        db.flush()
    return report


def run_import(
    sessions: sessionmaker[Session],
    path: Path,
    *,
    dry_run: bool,
    covers: CoverStore | None = None,
) -> ImportReport:
    """Run the import in one transaction: committed, or rolled back for a dry run."""
    with sessions() as db:
        report = import_spreadsheet(db, path, dry_run=dry_run, covers=covers)
        if dry_run:
            db.rollback()
        else:
            db.commit()
    return report
