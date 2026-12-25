"""Generic CSV import (README §7 "Books and anything else", stage 37): one documented template
(`docs/generic_csv.md`) for any MEDIUM from a site without an exporter of its own.

Each row is keyed on (file id, row key): the IMPORT LINK `<file id>:<row key>`, where the
file id is a stable name the user gives and the row key is the `key` column, else the medium
+ normalised title + year. A row is found or created by `rated_rows.LibraryRows` of its MEDIUM
(after a library WORK owning one of its own external IDs): a row without IDs is searched on
the MEDIUM's SOURCES like the film and RYM rows (exact title + year; unsure → IMPORT REVIEW),
a row with IDs is trusted, and new entries are completed like a QUICK-ADD. A MEDIUM with no
SOURCES yet (TV until stage 38) is imported **unmatched**: its WORK has only the CSV's IDs,
and the row is listed in the report, never sent to review.

What lands on the row's SESSION: the STATUS (a Backlog SESSION moves to it; a played one keeps
its own), the start / finish dates where empty (a dated SESSION is placed in its PERIOD; an
undated one gets the row's PERIOD), the ratings (one score → an IMPORTED SCORE + both ratings
UNSPLIT by `imports.ratings`, so a different UNSPLIT rating becomes a CONFLICT; two different
scores → the two ratings, split, where the SESSION has none), the note (an empty THOUGHTS NOTE
only). The ENTRY gets the PRIORITY and the WORK the LENGTH and IDs only where they are empty.
Re-runs add nothing twice.
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mediary.config import Settings
from mediary.imports.generic_csv.reader import (
    CsvFile,
    CsvRow,
    GenericCsvSettings,
    Scale,
    check_file_id,
    load_generic_csv_settings,
    parse_scale,
    read_csv,
)
from mediary.imports.matching import MatchSettings, load_match_settings
from mediary.imports.rated_rows import (
    LibraryRows,
    NewEntry,
    Progress,
    RowWork,
    claim_session,
    complete_with_sources,
    played_session,
    search_new_works,
)
from mediary.imports.ratings import (
    ScoredRow,
    ScoreSource,
    apply_rating,
    set_imported_score,
    to_rating,
)
from mediary.imports.report import ImportReport, reconcile_favourites
from mediary.imports.review import ReviewKind
from mediary.library import locks
from mediary.library.enums import DatePrecision, Medium, Status
from mediary.library.models import Entry, EntrySession, Period, WorkExternalId
from mediary.library.period_settings import load_period_settings
from mediary.library.rules import assign_period, ensure_yearly_period, is_dated
from mediary.metadata.registry import SOURCE_MEDIA

IMPORTER = "csv"
UNKEYED = "rows without a key (an edited title or year becomes a new row next run)"


def link_key(file_id: str, row: CsvRow) -> str:
    return f"{file_id}:{row.key}"


def row_work(file_id: str, row: CsvRow) -> RowWork:
    return RowWork(
        key=link_key(file_id, row),
        title=row.title,
        year=row.year,
        polish_title=row.polish_title,
        creator=row.creator,
        aka=row.aka,
    )


def where(row: CsvRow) -> str:
    return f"row {row.number}"


class _Run:
    def __init__(
        self,
        db: Session,
        file_id: str,
        scale: Scale,
        report: ImportReport,
        match_settings: MatchSettings,
        found: Mapping[str, Mapping[str, str]],
        settings: GenericCsvSettings,
    ) -> None:
        self.db = db
        self.file_id = file_id
        self.report = report
        self.match_settings = match_settings
        self.found = found
        self.source = ScoreSource(
            IMPORTER, f"{settings.label} {file_id}", scale.low, scale.high, zero_unrated=False
        )
        self.libraries: dict[Medium, LibraryRows] = {}
        self.periods = list(db.scalars(select(Period)))

    def library(self, medium: Medium) -> LibraryRows:
        if medium not in self.libraries:
            self.libraries[medium] = LibraryRows(
                self.db, IMPORTER, medium, self.report, self.match_settings, self.found
            )
        return self.libraries[medium]

    # --- one row ------------------------------------------------------------------------

    def row(self, row: CsvRow) -> None:
        rows, report = self.library(row.medium), self.report
        key = link_key(self.file_id, row)
        by_id = self._by_id(rows, row, key)
        if by_id is not None and rows.protected(by_id):  # PROTECTED (stage 48)
            report.skipped += 1
            return
        entry = by_id or rows.find_entry(row_work(self.file_id, row), [key])
        if entry is None:
            report.skipped += 1  # waits in IMPORT REVIEW (several library entries match)
            return
        session = rows.links.get(key)
        created = session is None
        if session is None:
            session = self._session(rows, entry, row)
            rows.link(key, session)
        changed = self._status_and_dates(session, row)
        changed |= self._ratings(rows, session, row, key)
        changed |= rows.set_note(session, row.note)
        changed |= self._entry_fields(rows, entry, row)
        if created:
            report.created += 1
        elif changed:
            report.updated += 1
        else:
            report.skipped += 1

    def _by_id(self, rows: LibraryRows, row: CsvRow, key: str) -> Entry | None:
        """A library WORK of the MEDIUM owning one of the row's own IDs (before any title
        match), unless the row is already linked."""
        if key in rows.links:
            return None
        for pair in row.ids.items():
            owner = rows.id_index.get(pair)
            if owner is not None and owner in rows.entries:
                self.report.count("matched in the library by a CSV id")
                return rows.entries[owner]
        return None

    def _session(self, rows: LibraryRows, entry: Entry, row: CsvRow) -> EntrySession:
        """The SESSION the row becomes: a Backlog row a blank Backlog SESSION, else the latest
        one when it is a free Backlog one, else a new Backlog SESSION (a queued replay of a
        played entry, K.29); a played row one finished that day, else a blank one, else
        (undated) the latest played one, else a new SESSION."""
        if row.status is Status.BACKLOG:
            blank = claim_session(entry, rows.claimed, None)
            if blank is not None:
                return blank
            latest = max(entry.sessions, key=lambda s: s.sequence)
            if latest.status is Status.BACKLOG and latest.id not in rows.claimed:
                return latest
            return rows.new_session(entry)
        day = row.finish.value if row.finish and row.finish.precision is DatePrecision.DAY else None
        claimed = claim_session(entry, rows.claimed, day)
        if claimed is not None:
            return claimed
        if row.start is None and row.finish is None:
            played = played_session(entry, rows.claimed)
            if played is not None:
                return played
        return rows.new_session(entry)

    def _status_and_dates(self, session: EntrySession, row: CsvRow) -> bool:
        changed = False
        if session.status is Status.BACKLOG and row.status is not Status.BACKLOG:
            session.status = row.status
            changed = True
        for which, day in (("start", row.start), ("finish", row.finish)):
            if day is not None and getattr(session, f"{which}_date") is None:
                setattr(session, f"{which}_date", day.value)
                setattr(session, f"{which}_precision", day.precision)
                changed = True
        if session.status is Status.BACKLOG:
            return changed
        if is_dated(session):
            if changed:
                placed = assign_period(session, self.periods)
                if placed is not None and placed not in self.periods:
                    self.periods.append(placed)
                    self.report.count("periods created")
        elif row.period and session.period is None:
            period = self._period(row)
            if period is not None:
                session.period = period
                changed = True
        return changed

    def _period(self, row: CsvRow) -> Period | None:
        """The PERIOD named in the row; a year from 2022 on is created when missing."""
        name = (row.period or "").strip()
        found = next((p for p in self.periods if p.name.casefold() == name.casefold()), None)
        if found is not None:
            return found
        if name.isdigit() and len(name) == 4:
            # Calendar years after the fixed buckets get their own PERIOD (README §5).
            buckets = [b.end.year for b in load_period_settings().buckets if b.end]
            if buckets and int(name) > max(buckets):
                period = ensure_yearly_period(int(name), self.periods)
                self.periods.append(period)
                self.report.count("periods created")
                return period
        self.report.warn(f"{where(row)}: no PERIOD named {name!r} (left without one)")
        return None

    def _ratings(self, rows: LibraryRows, session: EntrySession, row: CsvRow, key: str) -> bool:
        scores = [value for value in (row.quality, row.enjoyment) if value is not None]
        if not scores:
            return False
        if len(set(scores)) == 1:
            value = scores[0]
            rating = to_rating(value, self.source)
            assert rating is not None
            changed = set_imported_score(session, self.source, value, None)
            scored = ScoredRow(
                key=key,
                title=row.title,
                value=value,
                rating=rating,
                payload={
                    "medium": row.medium.value,
                    "site": self.source.label,
                    "site_id": row.key,
                    "title": row.title,
                },
            )
            decision = rows.decision(ReviewKind.CONFLICT, key)
            return (
                apply_rating(self.db, session, self.source, scored, decision, self.report) | changed
            )
        assert row.quality is not None and row.enjoyment is not None
        quality = to_rating(row.quality, self.source)
        enjoyment = to_rating(row.enjoyment, self.source)
        if (session.quality, session.enjoyment) == (quality, enjoyment):
            return False
        if session.quality is not None or session.enjoyment is not None:
            self.report.count("ratings already set, kept")
            return False
        session.quality, session.enjoyment, session.unsplit = quality, enjoyment, False
        self.report.count("split ratings set")
        return True

    def _entry_fields(self, rows: LibraryRows, entry: Entry, row: CsvRow) -> bool:
        changed = False
        if row.priority is not None and entry.priority is None:
            entry.priority = row.priority
            self.report.count("priorities set")
            changed = True
        work = entry.work
        if row.length is not None and work.length is None:
            changed |= locks.write(work, "length", row.length, kept=self.report.count)
        for source, value in row.ids.items():
            owner = rows.id_index.get((source, value))
            if owner == work.id or not locks.may_add_id(work, source):
                continue
            if owner is not None:
                self.report.warn(
                    f"{where(row)}: {source} ID {value} belongs to another entry (not added)"
                )
                continue
            work.external_ids.append(WorkExternalId(source=source, value=value))
            rows.id_index[(source, value)] = work.id
            self.report.count("external IDs added")
            changed = True
        return changed


def run_import(
    sessions: sessionmaker[Session],
    parsed: CsvFile,
    *,
    file_id: str,
    scale: Scale,
    dry_run: bool = False,
    match_settings: MatchSettings | None = None,
    found: Mapping[str, Mapping[str, str]] | None = None,
    settings: GenericCsvSettings | None = None,
) -> tuple[ImportReport, dict[Medium, list[NewEntry]]]:
    """Apply the rows in one transaction (rolled back on a dry run). Returns the report and
    the entries created per MEDIUM (none on a dry run), to complete afterwards."""
    settings = settings or load_generic_csv_settings()
    check_file_id(file_id)
    report = ImportReport(importer=IMPORTER, dry_run=dry_run)
    report.counts[f"rating scale {scale.label}"] = 1
    for warning in parsed.warnings:
        report.warn(warning)
    for invalid in parsed.invalid:
        report.read += 1
        report.skipped += 1
        report.warn(f"row {invalid.number} ({invalid.title or 'no title'}): {invalid.reason}")
    if parsed.invalid:
        report.count("invalid rows skipped", len(parsed.invalid))
    unkeyed = sum(not row.keyed for row in parsed.rows)
    if unkeyed:  # K.29: such a row is known by medium + title + year
        report.count(UNKEYED, unkeyed)
    with sessions() as db:
        run = _Run(
            db,
            file_id,
            scale,
            report,
            match_settings or load_match_settings(),
            {**(found or {}), **_csv_ids(file_id, parsed.rows)},
            settings,
        )
        for row in parsed.rows:
            report.read += 1
            run.row(row)
        new_entries = {medium: rows.new_entries for medium, rows in run.libraries.items()}
        _list_unsearchable(report, new_entries)
        reconcile_favourites(db, report)
        if dry_run:
            db.rollback()
            return report, {}
        db.commit()
    return report, new_entries


def _csv_ids(file_id: str, rows: Sequence[CsvRow]) -> dict[str, Mapping[str, str]]:
    """Each row's own IDs, as if a SOURCE search had accepted them (a new WORK gets them)."""
    return {link_key(file_id, row): row.ids for row in rows if row.ids}


def _list_unsearchable(
    report: ImportReport, new_entries: Mapping[Medium, Sequence[NewEntry]]
) -> None:
    for medium, entries in new_entries.items():
        if medium in SOURCE_MEDIA:
            continue
        for new in entries:
            report.add_unmatched(
                f"{IMPORTER}:{medium.value}",
                new.title,
                f"no metadata sources for {medium.value} yet: kept with the CSV's IDs only",
            )


def run_csv_import(
    sessions: sessionmaker[Session],
    settings: Settings,
    path: Path,
    *,
    file_id: str,
    scale: str | None = None,
    dry_run: bool = False,
    progress: Progress | None = None,
) -> ImportReport:
    """Read the CSV at `path`, import it, then complete the new entries of each MEDIUM with
    SOURCES (metadata and a COVER). Raises `GenericCsvError` when it can't be read."""
    csv_settings = load_generic_csv_settings()
    check_file_id(file_id)
    declared = parse_scale(scale or csv_settings.default_scale, csv_settings)
    parsed = read_csv(path, declared, csv_settings)
    if progress is not None:
        progress(0.0, f"{len(parsed.rows)} rows")
    found: dict[str, Mapping[str, str]] = {}
    if not dry_run:  # a dry run stays offline: rows not in the library are not searched
        by_medium: dict[Medium, list[tuple[RowWork, Sequence[str]]]] = defaultdict(list)
        for row in parsed.rows:
            if row.medium in SOURCE_MEDIA and not row.ids:
                work = row_work(file_id, row)
                by_medium[row.medium].append((work, [work.key]))
        for medium, keyed in by_medium.items():
            found |= search_new_works(sessions, settings, IMPORTER, medium, keyed, progress)
    report, new_entries = run_import(
        sessions, parsed, file_id=file_id, scale=declared, dry_run=dry_run, found=found
    )
    for medium, entries in new_entries.items():
        if medium in SOURCE_MEDIA:
            complete_with_sources(sessions, settings, medium, report, entries, progress)
    if progress is not None:
        progress(1.0, "done")
    return report
