"""Filmweb import (README §7 backfill): the CSV the user made with `filmweb-export` into the
film library. Mediary never contacts Filmweb (Q10).

Each row is keyed on its Filmweb id (IMPORT LINK) and found or created by
`rated_rows.LibraryRows` (original or Polish title + year; a new film is completed through
TMDB afterwards). Its rating lands on the film's latest rated SESSION (else its latest played
one, else a new watch finished on the rating date): an IMPORTED SCORE on the 1-10 scale and
both ratings (÷ 2, UNSPLIT) by the rules of `imports.ratings`, so a different UNSPLIT rating
from Letterboxd or the spreadsheet becomes a CONFLICT in IMPORT REVIEW. A Filmweb favourite
is only reported (it never touches the HALL OF FAME). Re-runs add nothing twice.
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
from mediary.imports.report import ImportReport
from mediary.imports.review import ReviewKind
from mediary.library.enums import Medium

IMPORTER = "filmweb"
MEDIUM = Medium.FILM


def score_source() -> ScoreSource:
    settings = load_filmweb_settings()
    return ScoreSource(
        IMPORTER, settings.label, settings.scale_min, settings.scale_max, settings.zero_unrated
    )


def row_work(row: FilmwebRow) -> RowWork:
    return RowWork(key=row.key, title=row.title, year=row.year, polish_title=row.polish_title)


class _Run:
    def __init__(self, rows: LibraryRows) -> None:
        self.rows = rows
        self.report = rows.report
        self.source = score_source()
        self.favourites: list[str] = []

    def row(self, row: FilmwebRow) -> None:
        rows, report = self.rows, self.report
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
            payload={"site": self.source.label, "site_id": row.key, "title": row.title},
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
    films: Sequence[FilmwebRow],
    *,
    dry_run: bool = False,
    match_settings: MatchSettings | None = None,
    found: Mapping[str, Mapping[str, str]] | None = None,
) -> tuple[ImportReport, list[NewEntry]]:
    """Apply the rows in one transaction (rolled back on a dry run). Returns the report and
    the entries created (none on a dry run), to complete with metadata and a COVER."""
    report = ImportReport(importer=IMPORTER, dry_run=dry_run)
    with sessions() as db:
        rows = LibraryRows(
            db, IMPORTER, MEDIUM, report, match_settings or load_match_settings(), found
        )
        run = _Run(rows)
        for film in films:
            report.read += 1
            run.row(film)
        run.finish()
        if dry_run:
            db.rollback()
            return report, []
        db.commit()
    return report, rows.new_entries


def run_filmweb_import(
    sessions: sessionmaker[Session],
    settings: Settings,
    path: Path,
    *,
    dry_run: bool = False,
    progress: Progress | None = None,
) -> ImportReport:
    """Read the CSV at `path`, import it, then complete the new films (TMDB / Wikidata
    metadata and a poster). Raises `FilmwebError` when it can't be read."""
    films = read_csv(path)
    if progress is not None:
        progress(0.0, f"{len(films)} films")
    keyed = [(row_work(f), [f.key]) for f in films]
    # A dry run stays offline: films not in the library are not searched.
    found = (
        {} if dry_run else search_new_works(sessions, settings, IMPORTER, MEDIUM, keyed, progress)
    )
    report, new_entries = run_import(sessions, films, dry_run=dry_run, found=found)
    complete_with_sources(sessions, settings, MEDIUM, report, new_entries, progress)
    if progress is not None:
        progress(1.0, "done")
    return report
