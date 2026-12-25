"""Saved-page import (README §7 backfill): Glitchwave, Metacritic and HLTB scores from pages
the user saved, into the games already in the library. Mediary never contacts these sites.

Each game on a page is keyed on the site's own id (from its link). A game is matched to a
library WORK by, in order: its IMPORT LINK from an earlier run; an IMPORT REVIEW decision;
the site id as a WORK external ID (HLTB only); an exact normalised title that only one
library game has (years must agree within the tolerance when both are known). Anything else
goes to IMPORT REVIEW (importer = the site, source key = its id) with similar library games
as candidates; a game not in the library is added with QUICK-ADD first, then re-run.

A matched game's score is kept as an IMPORTED SCORE (site scale, rated date) on the ENTRY's
latest rated SESSION (else its latest). Ratings:

- none yet → both copied from the score, flagged UNSPLIT;
- split by the user → never touched;
- UNSPLIT and different (e.g. from the spreadsheet) → a rating CONFLICT in IMPORT REVIEW;
  the decision (which value fills quality / enjoyment) is applied on the next run.

Re-runs update the IMPORTED SCORE in place and add nothing twice.
"""

import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.imports.library_match import (
    IdIndex,
    LibraryWork,
    chosen_work,
    library_candidate,
    local_work,
    similar_works,
)
from mediary.imports.links import ImportLink, load_links
from mediary.imports.matching import MatchSettings, load_match_settings, normalise_title
from mediary.imports.ratings import (
    ScoredRow,
    ScoreSource,
    apply_rating,
    conflict_ratings,
    set_imported_score,
)
from mediary.imports.ratings import to_rating as shared_to_rating
from mediary.imports.report import ImportReport
from mediary.imports.review import ImportReviewItem, ReviewKind, ReviewState, queue_review
from mediary.imports.saved_pages import glitchwave, hltb, metacritic
from mediary.imports.saved_pages.page import SavedRating
from mediary.imports.saved_pages.settings import SiteSpec, load_saved_pages_settings, site_spec
from mediary.library import protection
from mediary.library.enums import Medium
from mediary.library.models import Entry, EntrySession, Work, WorkExternalId
from mediary.library.rules import latest_session, representative_ratings
from mediary.security.files import FileLimitError, read_capped
from mediary.security.settings import load_security_settings

MEDIUM = Medium.GAME

PARSERS: Mapping[str, Callable[[str], list[SavedRating]]] = {
    glitchwave.SITE: glitchwave.parse,
    metacritic.SITE: metacritic.parse,
    hltb.SITE: hltb.parse,
}
SITES = tuple(PARSERS)

__all__ = ["SITES", "conflict_ratings", "read_saved_pages", "run_import", "to_rating"]


class SavedPagesError(Exception):
    """The pages can't be read (no files, or no games of that site in them)."""


# --- reading files ---------------------------------------------------------------------


def page_files(path: Path) -> list[Path]:
    """`path` itself, or the saved pages in that folder (by name)."""
    if path.is_file():
        return [path]
    if not path.is_dir():
        raise SavedPagesError(f"no file or folder at {path}")
    patterns = load_saved_pages_settings().file_patterns
    # Only the folder itself (no sub-folders), at most `max_walk_files` pages.
    cap = load_security_settings().files.max_walk_files
    files = sorted({file for pattern in patterns for file in path.glob(pattern)})[:cap]
    if not files:
        raise SavedPagesError(f"no saved pages ({', '.join(patterns)}) in {path}")
    return files


def read_saved_pages(site: str, path: Path) -> list[SavedRating]:
    """Every game in the saved pages, each site id once (the first one found)."""
    parse = PARSERS.get(site)
    if parse is None:
        raise SavedPagesError(f"unknown site {site!r} (one of {', '.join(SITES)})")
    found: dict[str, SavedRating] = {}
    for file in page_files(path):
        try:
            html = read_capped(file).decode("utf-8", errors="replace")
        except FileLimitError as error:
            raise SavedPagesError(str(error)) from None
        for row in parse(html):
            found.setdefault(row.key, row)
    if not found:
        raise SavedPagesError(
            f"no {site_spec(site).label} games found in {path}: is it a saved ratings page?"
        )
    return list(found.values())


# --- pure rules ------------------------------------------------------------------------


def score_source(spec: SiteSpec) -> ScoreSource:
    return ScoreSource(
        importer=spec.name,
        label=spec.label,
        scale_min=spec.scale_min,
        scale_max=spec.scale_max,
        zero_unrated=spec.zero_unrated,
    )


def to_rating(value: float, spec: SiteSpec) -> int | None:
    """A site score → the stored 1-10 (half stars), rounded half up; None = not rated."""
    return shared_to_rating(value, score_source(spec))


# --- the import ------------------------------------------------------------------------


class _Run:
    """One site's import inside one database transaction."""

    def __init__(
        self, db: Session, report: ImportReport, spec: SiteSpec, match_settings: MatchSettings
    ) -> None:
        self.db = db
        self.report = report
        self.spec = spec
        self.source = score_source(spec)
        self.match_settings = match_settings
        self.links = load_links(db, spec.name)
        self.decisions = {
            (item.kind, item.source_key): item
            for item in db.scalars(
                select(ImportReviewItem).where(ImportReviewItem.importer == spec.name)
            )
        }
        self.id_index: IdIndex = {
            (row.source, row.value): row.work_id for row in db.scalars(select(WorkExternalId))
        }
        entries = db.scalars(
            select(Entry)
            .join(Work)
            .where(Work.medium == MEDIUM)
            .options(
                selectinload(Entry.sessions).selectinload(EntrySession.imported_scores),
                selectinload(Entry.work).selectinload(Work.external_ids),
            )
        )
        self.entries: dict[uuid.UUID, Entry] = {entry.work_id: entry for entry in entries}
        self.library = [LibraryWork(e.work_id, local_work(e.work)) for e in self.entries.values()]
        self.defaults = protection.load_defaults(db)  # PROTECTED entries (stage 48)
        self.by_title: dict[str, list[LibraryWork]] = defaultdict(list)
        for work in self.library:
            for key in work.local.keys:
                self.by_title[key].append(work)

    def row(self, row: SavedRating) -> None:
        report = self.report
        if row.value is None:
            report.skipped += 1
            report.count("no score on the page")
            return
        rating = to_rating(row.value, self.spec)
        if rating is None:
            report.skipped += 1
            report.count("not rated")
            return
        session = self.links.get(row.key)
        created = session is None
        if session is not None and self._protected(session.entry):
            report.skipped += 1
            return
        if session is None:
            entry = self._find_entry(row)
            if entry is None or self._protected(entry):
                report.skipped += 1
                return
            rated = representative_ratings(entry)
            session = rated.session if rated else latest_session(entry.sessions)
            self.db.add(ImportLink(importer=self.spec.name, source_key=row.key, session=session))
            self.links[row.key] = session
        changed = self._score(session, row)
        changed |= self._ratings(session, row, rating)
        if created:
            report.created += 1
        elif changed:
            report.updated += 1
        else:
            report.skipped += 1

    def _protected(self, entry: Entry) -> bool:
        """A PROTECTED entry (stage 48): no score, rating or link is written."""
        if protection.is_protected(entry, self.defaults):
            self.report.count(protection.SKIPPED)
            return True
        return False

    def _find_entry(self, row: SavedRating) -> Entry | None:
        decision = self.decisions.get((ReviewKind.MATCH, row.key))
        if decision is not None and decision.state is ReviewState.UNMATCHED:
            self.report.count("kept unmatched in review")
            return None
        if decision is not None and decision.choice:
            work_id = chosen_work(decision.choice, self.id_index)
            entry = self.entries.get(work_id) if work_id is not None else None
            if entry is None:
                self.report.warn(
                    f"{row.title!r}: the game picked in review is not in the library; "
                    "add it (QUICK-ADD) and run the import again"
                )
            return entry
        if self.spec.external_source:
            work_id = self.id_index.get((self.spec.external_source, row.key))
            if work_id is not None and work_id in self.entries:
                self.report.count(f"matched by {self.spec.external_source} id")
                return self.entries[work_id]
        exact = self._exact(row)
        if len(exact) == 1:
            self.report.count("matched by title")
            return self.entries[exact[0].id]
        self._queue_match(row, exact)
        return None

    def _exact(self, row: SavedRating) -> list[LibraryWork]:
        tolerance = self.match_settings.year_tolerance
        return [
            work
            for work in self.by_title.get(normalise_title(row.title), [])
            if row.year is None
            or work.local.year is None
            or abs(work.local.year - row.year) <= tolerance
        ]

    def _queue_match(self, row: SavedRating, exact: Sequence[LibraryWork]) -> None:
        if exact:
            scored: list[tuple[float | None, LibraryWork]] = [(1.0, work) for work in exact]
        else:
            scored = list(similar_works(row.title, self.library, self.match_settings))
        queue_review(
            self.db,
            importer=self.spec.name,
            kind=ReviewKind.MATCH,
            source_key=row.key,
            title=row.title,
            payload={
                "site": self.spec.label,
                "site_id": row.key,
                "title": row.title,
                "year": row.year,
                "score": row.value,
                "scale": [self.spec.scale_min, self.spec.scale_max],
                "rated_on": row.rated_on.isoformat() if row.rated_on else None,
            },
            candidates=[library_candidate(score, work) for score, work in scored],
        )
        reason = "several library games share the title" if exact else "no exact title match"
        self.report.add_unmatched(f"{self.spec.name}:{row.key}", row.title, reason)
        self.report.count("sent to import review")

    def _score(self, session: EntrySession, row: SavedRating) -> bool:
        assert row.value is not None
        return set_imported_score(session, self.source, row.value, row.rated_on)

    def _ratings(self, session: EntrySession, row: SavedRating, rating: int) -> bool:
        assert row.value is not None
        scored = ScoredRow(
            key=row.key,
            title=row.title,
            value=row.value,
            rating=rating,
            payload={"site": self.spec.label, "site_id": row.key, "title": row.title},
        )
        decision = self.decisions.get((ReviewKind.CONFLICT, row.key))
        return apply_rating(self.db, session, self.source, scored, decision, self.report)


def run_import(
    sessions: sessionmaker[Session],
    site: str,
    rows: Sequence[SavedRating],
    *,
    dry_run: bool = False,
    match_settings: MatchSettings | None = None,
) -> ImportReport:
    """Apply one site's games in one transaction (rolled back on a dry run)."""
    spec = site_spec(site)
    report = ImportReport(importer=site, dry_run=dry_run)
    with sessions() as db:
        run = _Run(db, report, spec, match_settings or load_match_settings())
        for row in rows:
            report.read += 1
            run.row(row)
        if dry_run:
            db.rollback()
        else:
            db.commit()
    return report


def run_saved_pages_import(
    sessions: sessionmaker[Session], site: str, path: Path, *, dry_run: bool = False
) -> ImportReport:
    """Read the saved pages at `path` (a file or a folder) and import them. Raises
    `SavedPagesError` when they can't be read."""
    return run_import(sessions, site, read_saved_pages(site, path), dry_run=dry_run)
