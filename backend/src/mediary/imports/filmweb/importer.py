"""Filmweb import (README §7 backfill): the CSV the user made with `filmweb-export` into the
film and TV libraries (a row whose `title_type` is a TV show is a TV show, every other row a
film; filmweb-export writes films and series to separate files, and either file, or both
joined, can be imported). Mediary never contacts Filmweb (Q10).

Each row is keyed on its Filmweb id (IMPORT LINK; films and series share Filmweb's id space)
and found or created by `rated_rows.LibraryRows` of its MEDIUM (original or Polish title +
year; a new work is completed through its MEDIUM's SOURCES afterwards: TMDB / TVmaze). Its
rating lands on the work's latest rated SESSION (else its latest played one, else a new
watch finished on the rating date): an IMPORTED SCORE on the 1-10 scale and both ratings
(÷ 2, UNSPLIT) by the rules of `imports.ratings`, so a different UNSPLIT rating from
Letterboxd, the spreadsheet or a generic CSV becomes a CONFLICT in IMPORT REVIEW. A Filmweb
favourite is only reported (it never touches the HALL OF FAME). Re-runs add nothing twice.
"""

from collections.abc import Mapping, Sequence
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from mediary.config import Settings
from mediary.imports.filmweb.reader import FilmwebRow, load_filmweb_settings, read_csv
from mediary.imports.matching import MatchSettings, load_match_settings
from mediary.imports.rated_rows import (
    LibraryRows,
    NewEntry,
    Progress,
    RowWork,
    claim_session,
    complete_with_sources,
    is_blank,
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
from mediary.library.enums import Medium

IMPORTER = "filmweb"
MEDIA = (Medium.FILM, Medium.TV)


def score_source() -> ScoreSource:
    settings = load_filmweb_settings()
    return ScoreSource(
        IMPORTER, settings.label, settings.scale_min, settings.scale_max, settings.zero_unrated
    )


def row_work(row: FilmwebRow) -> RowWork:
    return RowWork(key=row.key, title=row.title, year=row.year, polish_title=row.polish_title)


class _Run:
    def __init__(
        self,
        db: Session,
        report: ImportReport,
        match_settings: MatchSettings,
        found: Mapping[str, Mapping[str, str]] | None,
    ) -> None:
        self.db = db
        self.report = report
        self.match_settings = match_settings
        self.found = found
        self.source = score_source()
        self.favourites: list[str] = []
        self.libraries: dict[Medium, LibraryRows] = {}

    def library(self, medium: Medium) -> LibraryRows:
        if medium not in self.libraries:
            self.libraries[medium] = LibraryRows(
                self.db, IMPORTER, medium, self.report, self.match_settings, self.found
            )
        return self.libraries[medium]

    def row(self, row: FilmwebRow) -> None:
        rows, report = self.library(row.medium), self.report
        if row.favourite:
            self.favourites.append(row.title)
        rating = None if row.rating is None else to_rating(row.rating, self.source)
        if row.rating is None or rating is None:
            report.skipped += 1
            report.count("not rated")
            return
        entry = rows.find_entry(row_work(row), [row.key])
        if entry is None:
            report.skipped += 1
            return
        session = rows.links.get(row.key)
        created = session is None
        if session is None:
            session = (
                played_session(entry, rows.claimed)
                or claim_session(entry, rows.claimed, row.rated_on)
                or rows.new_session(entry)
            )
            rows.link(row.key, session)
        # The rating date stands for the watch only on a SESSION nothing was recorded on.
        changed = rows.mark_finished(session, row.rated_on if is_blank(session) else None)
        changed |= set_imported_score(session, self.source, row.rating, row.rated_on)
        scored = ScoredRow(
            key=row.key,
            title=row.title,
            value=row.rating,
            rating=rating,
            payload={
                "medium": row.medium.value,
                "site": self.source.label,
                "site_id": row.key,
                "title": row.title,
            },
        )
        decision = rows.decision(ReviewKind.CONFLICT, row.key)
        changed |= apply_rating(rows.db, session, self.source, scored, decision, report)
        if created:
            report.created += 1
        elif changed:
            report.updated += 1
        else:
            report.skipped += 1

    def finish(self) -> None:
        if self.favourites:
            self.report.count(
                "Filmweb favourites (not added to the hall of fame)", len(self.favourites)
            )
            self.report.warn(
                "Filmweb favourites, to add to the hall of fame by hand if wanted: "
                + ", ".join(self.favourites)
            )


def run_import(
    sessions: sessionmaker[Session],
    rows: Sequence[FilmwebRow],
    *,
    dry_run: bool = False,
    match_settings: MatchSettings | None = None,
    found: Mapping[str, Mapping[str, str]] | None = None,
) -> tuple[ImportReport, dict[Medium, list[NewEntry]]]:
    """Apply the rows in one transaction (rolled back on a dry run). Returns the report and,
    per MEDIUM, the entries created (none on a dry run), to complete with metadata and a
    COVER."""
    report = ImportReport(importer=IMPORTER, dry_run=dry_run)
    with sessions() as db:
        run = _Run(db, report, match_settings or load_match_settings(), found)
        for row in rows:
            report.read += 1
            run.row(row)
        run.finish()
        reconcile_favourites(db, report)
        if dry_run:
            db.rollback()
            return report, {}
        db.commit()
    return report, {medium: library.new_entries for medium, library in run.libraries.items()}


def run_filmweb_import(
    sessions: sessionmaker[Session],
    settings: Settings,
    path: Path,
    *,
    dry_run: bool = False,
    progress: Progress | None = None,
) -> ImportReport:
    """Read the CSV at `path`, import it, then complete the new films and TV shows (TMDB /
    TVmaze / Wikidata metadata and a poster). Raises `FilmwebError` when it can't be read."""
    rows = read_csv(path)
    if progress is not None:
        progress(0.0, f"{len(rows)} films and TV shows")
    found: dict[str, Mapping[str, str]] = {}
    # A dry run stays offline: works not in the library are not searched.
    if not dry_run:
        for medium in MEDIA:
            keyed = [(row_work(r), [r.key]) for r in rows if r.medium == medium]
            if keyed:
                found |= search_new_works(sessions, settings, IMPORTER, medium, keyed, progress)
    report, new_entries = run_import(sessions, rows, dry_run=dry_run, found=found)
    for medium, entries in new_entries.items():
        complete_with_sources(sessions, settings, medium, report, entries, progress)
    if progress is not None:
        progress(1.0, "done")
    return report
