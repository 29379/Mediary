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

import math
import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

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
from mediary.imports.report import ImportReport
from mediary.imports.review import (
    ImportReviewItem,
    ReviewKind,
    ReviewState,
    queue_review,
    reopen,
)
from mediary.imports.saved_pages import glitchwave, hltb, metacritic
from mediary.imports.saved_pages.page import SavedRating
from mediary.imports.saved_pages.settings import SiteSpec, load_saved_pages_settings, site_spec
from mediary.library.enums import Medium
from mediary.library.models import Entry, EntrySession, ImportedScore, Work, WorkExternalId
from mediary.library.rules import (
    MAX_RATING,
    MIN_RATING,
    latest_session,
    representative_ratings,
)

MEDIUM = Medium.GAME

PARSERS: Mapping[str, Callable[[str], list[SavedRating]]] = {
    glitchwave.SITE: glitchwave.parse,
    metacritic.SITE: metacritic.parse,
    hltb.SITE: hltb.parse,
}
SITES = tuple(PARSERS)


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
    files = sorted({file for pattern in patterns for file in path.glob(pattern)})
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
        html = file.read_bytes().decode("utf-8", errors="replace")
        for row in parse(html):
            found.setdefault(row.key, row)
    if not found:
        raise SavedPagesError(
            f"no {site_spec(site).label} games found in {path}: is it a saved ratings page?"
        )
    return list(found.values())


# --- pure rules ------------------------------------------------------------------------


def to_rating(value: float, spec: SiteSpec) -> int | None:
    """A site score → the stored 1-10 (half stars), rounded half up; None = not rated."""
    if value == 0 and spec.zero_unrated:
        return None
    rating = math.floor(value * MAX_RATING / spec.scale_max + 0.5)
    return min(max(rating, MIN_RATING), MAX_RATING)


def stars_text(rating: int) -> str:
    return f"{rating / 2:g} ★"


def decided_site_rating(decision: ImportReviewItem) -> int | None:
    """The site's rating when the conflict was queued (candidate 1; candidate 0 is the
    library's own)."""
    if len(decision.candidates) < 2:
        return None
    rating = decision.candidates[1].get("rating")
    return rating if isinstance(rating, int) else None


def conflict_ratings(choice: Mapping[str, Any]) -> tuple[int, int, bool] | None:
    """(quality, enjoyment, unsplit) from a conflict decision: `{"fields": {...}}` takes each
    rating from its candidate (still UNSPLIT only when both come from one candidate); a
    picked candidate fills both."""
    fields = choice.get("fields")
    if isinstance(fields, Mapping):
        quality, enjoyment = fields.get("quality"), fields.get("enjoyment")
        if not isinstance(quality, Mapping) or not isinstance(enjoyment, Mapping):
            return None
        picked: tuple[Any, Any, bool] = (
            quality.get("rating"),
            enjoyment.get("rating"),
            quality == enjoyment,
        )
    else:
        rating = choice.get("rating")
        picked = (rating, rating, True)
    quality, enjoyment, unsplit = picked
    if not (_valid_rating(quality) and _valid_rating(enjoyment)):
        return None
    return int(quality), int(enjoyment), unsplit


def _valid_rating(value: object) -> bool:
    return (
        isinstance(value, int) and not isinstance(value, bool) and MIN_RATING <= value <= MAX_RATING
    )


# --- the import ------------------------------------------------------------------------


class _Run:
    """One site's import inside one database transaction."""

    def __init__(
        self, db: Session, report: ImportReport, spec: SiteSpec, match_settings: MatchSettings
    ) -> None:
        self.db = db
        self.report = report
        self.spec = spec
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
        if session is None:
            entry = self._find_entry(row)
            if entry is None:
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
        score = next((s for s in session.imported_scores if s.source == self.spec.name), None)
        if score is None:
            session.imported_scores.append(
                ImportedScore(
                    source=self.spec.name,
                    value=row.value,
                    scale_min=self.spec.scale_min,
                    scale_max=self.spec.scale_max,
                    rated_on=row.rated_on,
                )
            )
            return True
        changed = False
        if score.value != row.value:
            score.value = row.value
            changed = True
        if row.rated_on is not None and score.rated_on != row.rated_on:
            score.rated_on = row.rated_on
            changed = True
        return changed

    def _ratings(self, session: EntrySession, row: SavedRating, rating: int) -> bool:
        if session.quality is None and session.enjoyment is None:
            session.quality = session.enjoyment = rating
            session.unsplit = True
            self.report.count("ratings set")
            return True
        if (session.quality, session.enjoyment) == (rating, rating):
            return False
        if not session.unsplit:
            self.report.count("your own ratings kept")
            return False
        decision = self.decisions.get((ReviewKind.CONFLICT, row.key))
        if decision is not None and decision.state is not ReviewState.OPEN:
            if decided_site_rating(decision) == rating:
                return self._apply_conflict(session, decision, row)
            # The site's score changed since the decision: ask again (K.9).
            reopen(decision)
            self.report.count("changed site ratings reopened")
        self._queue_conflict(session, row, rating)
        return False

    def _queue_conflict(self, session: EntrySession, row: SavedRating, rating: int) -> None:
        current = session.quality if session.quality is not None else session.enjoyment
        assert current is not None and row.value is not None
        origin = ", ".join(
            sorted({s.source for s in session.imported_scores if s.source != self.spec.name})
        )
        candidates = [
            {"source": origin or "Mediary", "value": stars_text(current), "rating": current},
            {
                "source": self.spec.label,
                "value": f"{stars_text(rating)} ({row.value:g} of {self.spec.scale_max:g})",
                "rating": rating,
            },
        ]
        queue_review(
            self.db,
            importer=self.spec.name,
            kind=ReviewKind.CONFLICT,
            source_key=row.key,
            title=f"{row.title}: rating",
            payload={"site": self.spec.label, "site_id": row.key, "title": row.title},
            candidates=candidates,
        )
        self.report.count("rating conflicts sent to review")

    def _apply_conflict(
        self, session: EntrySession, decision: ImportReviewItem, row: SavedRating
    ) -> bool:
        if decision.state in (ReviewState.UNMATCHED, ReviewState.CONFIRMED) or not decision.choice:
            return False  # keep the current ratings (candidate 0)
        picked = conflict_ratings(decision.choice)
        if picked is None:
            self.report.warn(f"{row.title!r}: the review decision has no usable rating")
            return False
        quality, enjoyment, unsplit = picked
        if (session.quality, session.enjoyment, session.unsplit) == picked:
            return False
        session.quality, session.enjoyment, session.unsplit = quality, enjoyment, unsplit
        self.report.count("review decisions applied")
        return True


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
