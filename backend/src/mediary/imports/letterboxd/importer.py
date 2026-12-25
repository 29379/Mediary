"""Letterboxd import (README §7 backfill): the user's export ZIP into the film library.
Mediary never contacts Letterboxd.

Each film is found or created by `rated_rows.LibraryRows` (IMPORT LINK → review decision →
exact title + year → a new film, completed through TMDB afterwards). Then:

- each **diary** row is a SESSION (finished on its Watched Date, day precision; placed in its
  PERIOD), keyed `diary:<its URI>`; a `Rewatch` row is one more SESSION;
- a film watched or rated **without a diary row**, or whose first diary row is already a
  rewatch, gets one undated finished SESSION for that watch, keyed `film:<film URI>`;
- **ratings** (0.5-5, as is) become an IMPORTED SCORE + both ratings, UNSPLIT, by the rules of
  `imports.ratings` (a different UNSPLIT rating → a CONFLICT in IMPORT REVIEW). A diary row's
  rating goes on its SESSION; the film's current rating (ratings.csv) on its latest one;
- **reviews** become the SESSION's THOUGHTS NOTE (Private), never replacing a note;
- a **watchlist** film not watched is a Backlog ENTRY (keyed `watchlist:<film URI>`).

Re-runs update in place and add nothing twice.
"""

import uuid
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from mediary.config import Settings
from mediary.imports.letterboxd.reader import (
    LetterboxdFilm,
    film_keys,
    load_letterboxd_settings,
    read_export,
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
from mediary.library.enums import Medium
from mediary.library.models import Entry, EntrySession
from mediary.library.rules import latest_session

IMPORTER = "letterboxd"
MEDIUM = Medium.FILM


def score_source() -> ScoreSource:
    settings = load_letterboxd_settings()
    return ScoreSource(IMPORTER, settings.label, settings.scale_min, settings.scale_max)


def row_work(film: LetterboxdFilm) -> RowWork:
    return RowWork(key=film.key, title=film.title, year=film.year)


class _Run:
    def __init__(self, rows: LibraryRows) -> None:
        self.rows = rows
        self.report = rows.report
        self.source = score_source()

    def film(self, film: LetterboxdFilm) -> None:
        rows, report = self.rows, self.report
        row = row_work(film)
        known = any(key in rows.links for key in film_keys(film))
        entry = rows.find_entry(row, film_keys(film))
        if entry is None:
            report.skipped += 1
            return
        changed = self._watched(entry, film) if film.watched else self._watchlist(entry, film)
        if not known:
            report.created += 1
        elif changed:
            report.updated += 1
        else:
            report.skipped += 1

    def _watchlist(self, entry: Entry, film: LetterboxdFilm) -> bool:
        key = f"watchlist:{film.key}"
        if key in self.rows.links:
            return False
        self.rows.link(key, latest_session(entry.sessions))
        self.report.count("watchlist films")
        return True

    def _claimed(self, film: LetterboxdFilm) -> set[uuid.UUID]:
        """Sessions other rows own; the film's own watchlist SESSION may become its watch."""
        listed = self.rows.links.get(f"watchlist:{film.key}")
        return self.rows.claimed - ({listed.id} if listed is not None else set())

    def _watched(self, entry: Entry, film: LetterboxdFilm) -> bool:
        rows = self.rows
        changed = False
        watches: list[tuple[str, EntrySession, float | None, date | None]] = []
        if not film.diary or film.diary[0].rewatch:
            key = f"film:{film.key}"
            session = rows.links.get(key)
            if session is None:
                session = (
                    played_session(entry, self._claimed(film))
                    or claim_session(entry, self._claimed(film), None)
                    or rows.new_session(entry)
                )
                rows.link(key, session)
            changed |= rows.mark_finished(session, None)
            if not film.diary:
                changed |= rows.set_note(session, film.review)
            watches.append((key, session, None, None))
        for watch in film.diary:
            key = f"diary:{watch.key}"
            session = rows.links.get(key)
            if session is None:
                claimed = self._claimed(film)
                session = claim_session(entry, claimed, watch.watched_on) or rows.new_session(entry)
                rows.link(key, session)
            changed |= rows.mark_finished(session, watch.watched_on)
            changed |= rows.set_note(session, watch.review)
            watches.append((key, session, watch.rating, watch.watched_on))
        # The film's current rating (ratings.csv) is its latest watch's.
        key, session, _, day = watches[-1]
        if film.rating is not None:
            watches[-1] = (key, session, film.rating, film.rated_on or day)
        for key, session, value, day in watches:
            if value is not None:
                changed |= self._rate(film, key, session, value, day)
        return changed

    def _rate(
        self, film: LetterboxdFilm, key: str, session: EntrySession, value: float, day: date | None
    ) -> bool:
        rating = to_rating(value, self.source)
        if rating is None:
            return False
        changed = set_imported_score(session, self.source, value, day)
        scored = ScoredRow(
            key=key,
            title=film.title,
            value=value,
            rating=rating,
            payload={"site": self.source.label, "site_id": key, "title": film.title},
        )
        decision = self.rows.decision(ReviewKind.CONFLICT, key)
        return apply_rating(self.rows.db, session, self.source, scored, decision, self.report) or (
            changed
        )


def run_import(
    sessions: sessionmaker[Session],
    films: Sequence[LetterboxdFilm],
    *,
    dry_run: bool = False,
    match_settings: MatchSettings | None = None,
    found: Mapping[str, Mapping[str, str]] | None = None,
) -> tuple[ImportReport, list[NewEntry]]:
    """Apply the films in one transaction (rolled back on a dry run). Returns the report and
    the entries created (none on a dry run), to complete with metadata and a COVER."""
    report = ImportReport(importer=IMPORTER, dry_run=dry_run)
    with sessions() as db:
        rows = LibraryRows(
            db, IMPORTER, MEDIUM, report, match_settings or load_match_settings(), found
        )
        run = _Run(rows)
        for film in films:
            report.read += 1
            run.film(film)
        reconcile_favourites(db, report)
        if dry_run:
            db.rollback()
            return report, []
        db.commit()
    return report, rows.new_entries


def run_letterboxd_import(
    sessions: sessionmaker[Session],
    settings: Settings,
    path: Path,
    *,
    dry_run: bool = False,
    progress: Progress | None = None,
) -> ImportReport:
    """Read the export at `path` (ZIP or unpacked folder), import it, then complete the new
    films (TMDB / Wikidata metadata and a poster). Raises `LetterboxdError` when it can't be
    read."""
    films = read_export(path)
    if progress is not None:
        progress(0.0, f"{len(films)} films")
    keyed = [(row_work(f), film_keys(f)) for f in films]
    # A dry run stays offline: films not in the library are not searched.
    found = (
        {} if dry_run else search_new_works(sessions, settings, IMPORTER, MEDIUM, keyed, progress)
    )
    report, new_entries = run_import(sessions, films, dry_run=dry_run, found=found)
    complete_with_sources(sessions, settings, MEDIUM, report, new_entries, progress)
    if progress is not None:
        progress(1.0, "done")
    return report
