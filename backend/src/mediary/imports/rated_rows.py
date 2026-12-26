"""The shared core of IMPORTERS that bring a user's rated rows of one MEDIUM into the library
(Letterboxd, Filmweb, RYM and the generic CSV).

A row names a WORK by title + year (no external ID), and may name its creator (RYM: the
album's artist; then a WORK or hit whose creators are known must agree). It is matched, in
order, by:

1. its IMPORT LINK from an earlier run (the SESSION it became);
2. an IMPORT REVIEW MATCH decision: a library WORK, a searched hit (its WORK, created from
   the hit when it isn't in the library yet), or "keep unmatched" (a WORK from the row alone);
3. an exact normalised title (original or Polish) + year (± tolerance) that only one library
   WORK of the MEDIUM has; several → a MATCH item in IMPORT REVIEW, and the row waits;
4. the IDs of the MEDIUM's SOURCES' exact title + year hit (films: TMDB, then Wikidata),
   searched before the write transaction (`search_new_works`): a library WORK owning one of
   them is the row's (an English and an original title of one film meet here);
5. otherwise a **new WORK + ENTRY** from the row (with those IDs). After the run each new
   ENTRY is completed like a QUICK-ADD (`complete_new_entries`): metadata and a COVER; with no
   accepted hit, an unsure match goes to IMPORT REVIEW as an enrichment item.

`claim_session` says which SESSION of an ENTRY a watch / rating lands on, so two sources (or
an earlier QUICK-ADD) of the same watch share one SESSION instead of duplicating it.
"""

import logging
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.config import Settings
from mediary.covers.pipeline import CoverPipeline, cover_sources
from mediary.covers.storage import CoverStore
from mediary.imports.enrichment import IMPORTER as ENRICHMENT
from mediary.imports.library_match import (
    IdIndex,
    LibraryWork,
    chosen_work,
    library_candidate,
    local_work,
    work_creators,
)
from mediary.imports.links import ImportLink, load_links
from mediary.imports.matching import (
    Decision,
    LocalWork,
    MatchSettings,
    agrees_on_creator,
    creator_keys,
    load_match_settings,
    match,
    normalise_title,
    search_query,
)
from mediary.imports.report import ImportReport
from mediary.imports.review import ImportReviewItem, ReviewKind, ReviewState, queue_review
from mediary.library import locks, protection
from mediary.library.deletions import BLOCKED, Deletions
from mediary.library.enums import DatePrecision, Medium, Status
from mediary.library.media import load_media_settings
from mediary.library.models import Entry, EntrySession, Period, Work, WorkExternalId
from mediary.library.quick_add import complete_entry
from mediary.library.rules import assign_period, queue_replay, representative_ratings
from mediary.metadata.http import create_http_client
from mediary.metadata.registry import length_source, match_sources
from mediary.metadata.types import MetadataSource, SourceError, takes_creator
from mediary.security.ids import valid_ids

# The report's "<noun> added to the library" where the MEDIUM's name plus "s" reads wrong.
ADDED_NOUN: Mapping[Medium, str] = {Medium.TV: "TV shows"}

log = logging.getLogger(__name__)

type Progress = Callable[[float, str], None]


@dataclass(frozen=True)
class RowWork:
    """The WORK a source row names. `key` is the source's own key for it (review items)."""

    key: str
    title: str
    year: int | None = None
    polish_title: str | None = None
    creator: str | None = None  # its maker as the source credits it (RYM: the artist)
    aka: str | None = None  # another title it goes by (generic CSV: the site's title)


@dataclass(frozen=True)
class NewEntry:
    """An ENTRY the run created, to complete with metadata and a COVER afterwards."""

    work_id: uuid.UUID
    entry_id: uuid.UUID
    title: str


def is_blank(session: EntrySession) -> bool:
    """A Backlog SESSION nothing was recorded on (a new ENTRY's, or a watchlist one)."""
    return (
        session.status is Status.BACKLOG
        and session.start_date is None
        and session.finish_date is None
        and session.quality is None
        and session.enjoyment is None
        and not session.note
    )


def claim_session(
    entry: Entry, claimed: Iterable[uuid.UUID], day: date | None
) -> EntrySession | None:
    """The SESSION a new watch on `day` lands on, among those no row of this IMPORTER owns
    yet: one finished that same day, else a blank Backlog one. None = add a new SESSION."""
    taken = set(claimed)
    free = [s for s in entry.sessions if s.id not in taken]
    if day is not None:
        same_day = next((s for s in free if s.finish_date == day), None)
        if same_day is not None:
            return same_day
    return next((s for s in free if is_blank(s)), None)


def played_session(entry: Entry, claimed: Iterable[uuid.UUID]) -> EntrySession | None:
    """The SESSION an undated "seen it" row lands on: the latest rated one, else the latest
    played one, when no row of this IMPORTER owns it yet."""
    taken = set(claimed)
    rated = representative_ratings(entry)
    if rated is not None and rated.session.id not in taken:
        return rated.session
    played = [s for s in entry.sessions if s.status is not Status.BACKLOG and s.id not in taken]
    return max(played, key=lambda s: s.sequence) if played else None


class LibraryRows:
    """One import run's view of the library for one MEDIUM, inside one transaction."""

    def __init__(
        self,
        db: Session,
        importer: str,
        medium: Medium,
        report: ImportReport,
        match_settings: MatchSettings,
        found: Mapping[str, Mapping[str, str]] | None = None,
    ) -> None:
        self.db = db
        self.found = found or {}  # row key → the external IDs its SOURCE search accepted
        self.importer = importer
        self.medium = medium
        self.report = report
        self.match_settings = match_settings
        self.links = load_links(db, importer)
        self.decisions = {
            (item.kind, item.source_key): item
            for item in db.scalars(
                select(ImportReviewItem).where(ImportReviewItem.importer == importer)
            )
        }
        self.id_index: IdIndex = {
            (row.source, row.value): row.work_id for row in db.scalars(select(WorkExternalId))
        }
        entries = db.scalars(
            select(Entry)
            .join(Work)
            .where(Work.medium == medium)
            .options(
                selectinload(Entry.sessions).selectinload(EntrySession.imported_scores),
                selectinload(Entry.work).selectinload(Work.external_ids),
            )
        )
        self.entries: dict[uuid.UUID, Entry] = {entry.work_id: entry for entry in entries}
        self.by_title: dict[str, list[LibraryWork]] = defaultdict(list)
        for entry in self.entries.values():
            self._index(entry)
        self.periods = list(db.scalars(select(Period)))
        self.new_entries: list[NewEntry] = []
        # The ENTRIES this run created: their MEDIUM's protected default doesn't apply to the
        # run that makes them (ADR-0027), so their own rows are written.
        self.created_ids: set[uuid.UUID] = set()
        # PROTECTED entries and DELETED ENTRIES (stage 48, ADR-0023).
        self.defaults = protection.load_defaults(db)
        self.deleted = Deletions.load(db)
        # WORKS the user kept unmatched in IMPORT REVIEW (enrichment): never searched again.
        self.kept_unmatched = {
            item.source_key
            for item in db.scalars(
                select(ImportReviewItem).where(
                    ImportReviewItem.importer == ENRICHMENT,
                    ImportReviewItem.state == ReviewState.UNMATCHED,
                )
            )
        }

    def _index(self, entry: Entry) -> None:
        work = LibraryWork(entry.work_id, local_work(entry.work), work_creators(entry.work))
        for key in work.local.keys:
            self.by_title[key].append(work)

    @property
    def claimed(self) -> set[uuid.UUID]:
        """The SESSIONS rows of this IMPORTER already own."""
        return {session.id for session in self.links.values()}

    def decision(self, kind: ReviewKind, key: str) -> ImportReviewItem | None:
        return self.decisions.get((kind, key))

    # --- finding the ENTRY --------------------------------------------------------------

    def protected(self, entry: Entry) -> bool:
        """A PROTECTED entry (stage 48): the row is skipped and counted, the entry untouched.
        An ENTRY this run created counts as new (only its own switch protects it, ADR-0027)."""
        if protection.is_protected(entry, self.defaults, new=entry.id in self.created_ids):
            self.report.count(protection.SKIPPED)
            return True
        return False

    def find_entry(self, row: RowWork, link_keys: Sequence[str]) -> Entry | None:
        """The row's ENTRY by the order in the module docstring; None = it waits in review,
        or its ENTRY is protected, or it was deleted by the owner (stage 48)."""
        for key in link_keys:
            linked = self.links.get(key)
            if linked is not None:
                if self.protected(linked.entry):
                    return None
                self._adopt(linked.entry, row)
                return linked.entry
        found = self._find_unlinked(row, link_keys)
        return None if found is None or self.protected(found) else found

    def _find_unlinked(self, row: RowWork, link_keys: Sequence[str]) -> Entry | None:
        decision = self.decisions.get((ReviewKind.MATCH, row.key))
        if decision is not None and decision.state is not ReviewState.OPEN:
            return self._decided(row, decision, link_keys)
        exact = self._exact(row)
        if len(exact) == 1:
            self.report.count("matched in the library by title")
            return self.entries[exact[0].id]
        if exact:
            self._queue_match(row, exact)
            return None
        ids = self.found.get(row.key, {})
        owners = [self.id_index[pair] for pair in ids.items() if pair in self.id_index]
        owner = next((self.entries[o] for o in owners if o in self.entries), None)
        if owner is not None:
            self.report.count("matched in the library by a source id")
            return owner
        free = {s: v for s, v in ids.items() if (s, v) not in self.id_index}
        return self.create(row, {"external_ids": free} if free else None, link_keys)

    def needs_search(self, row: RowWork, link_keys: Sequence[str]) -> bool:
        """`find_entry` would reach the SOURCE search (step 4) for this row, or the row's
        linked WORK still has no external ID (searched again on every run, `_adopt`)."""
        linked = next((self.links[key] for key in link_keys if key in self.links), None)
        if linked is not None:
            return self._unmatched(linked.entry, row)
        if self.deleted.blocked(self.importer, link_keys):
            return False  # deleted by the owner (stage 48): never re-created, so not searched
        return (ReviewKind.MATCH, row.key) not in self.decisions and not self._exact(row)

    def _unmatched(self, entry: Entry, row: RowWork) -> bool:
        """An earlier run's WORK that no SOURCE matched (no external ID), which the user has
        not kept unmatched (for this row or in enrichment review)."""
        if entry.work.external_ids or str(entry.work_id) in self.kept_unmatched:
            return False
        decision = self.decisions.get((ReviewKind.MATCH, row.key))
        return decision is None or decision.state is not ReviewState.UNMATCHED

    def _adopt(self, entry: Entry, row: RowWork) -> None:
        """Give a WORK an earlier run left without IDs those this run's search accepted
        (`found`, e.g. after MusicBrainz was unavailable), then complete it like a new one."""
        ids = self.found.get(row.key)
        if not ids or not self._unmatched(entry, row):
            return
        work = entry.work
        added = {
            source: value
            for source, value in valid_ids(ids, self.report.warn).items()
            if (source, value) not in self.id_index and locks.may_add_id(work, source)
        }
        if not added:
            if any(pair in self.id_index for pair in ids.items()):
                self.report.warn(
                    f"{work.original_title!r}: found again, but another entry already has its "
                    "IDs (merge the two with Merge into… on the entry page)"
                )
            return
        for source, value in added.items():
            work.external_ids.append(WorkExternalId(source=source, value=value))
            self.id_index[(source, value)] = work.id
        creator_key = load_media_settings()[self.medium].creator_detail
        if row.creator and creator_key and work.details == {creator_key: [row.creator]}:
            work.details = {}  # the row's own name: the SOURCE's names replace it
        if all(new.work_id != work.id for new in self.new_entries):
            self.new_entries.append(NewEntry(work.id, entry.id, work.original_title))
        self.report.count("earlier imports matched on a new search")

    def _exact(self, row: RowWork) -> list[LibraryWork]:
        tolerance = self.match_settings.year_tolerance
        found: dict[uuid.UUID, LibraryWork] = {}
        for title in (row.title, row.polish_title, row.aka):
            if not title:
                continue
            for work in self.by_title.get(normalise_title(title), []):
                if work.made_by(row.creator) and (
                    row.year is None
                    or work.local.year is None
                    or abs(work.local.year - row.year) <= tolerance
                ):
                    found[work.id] = work
        return list(found.values())

    def _queue_match(self, row: RowWork, exact: Sequence[LibraryWork]) -> None:
        queue_review(
            self.db,
            importer=self.importer,
            kind=ReviewKind.MATCH,
            source_key=row.key,
            title=row.title,
            payload={
                "medium": self.medium.value,
                "title": row.title,
                "polish_title": row.polish_title,
                "year": row.year,
                "creator": row.creator,
            },
            candidates=[library_candidate(1.0, work) for work in exact],
        )
        self.report.add_unmatched(
            f"{self.importer}:{row.key}", row.title, "several library entries share the title"
        )
        self.report.count("sent to import review")

    def _decided(
        self, row: RowWork, decision: ImportReviewItem, link_keys: Sequence[str] = ()
    ) -> Entry | None:
        if decision.state is ReviewState.UNMATCHED or not decision.choice:
            # kept unmatched: a WORK of its own, no external IDs
            return self.create(row, link_keys=link_keys)
        work_id = chosen_work(decision.choice, self.id_index)
        if work_id is not None:
            entry = self.entries.get(work_id)
            if entry is None:
                self.report.warn(f"{row.title!r}: the work picked in review is not a {self.medium}")
            return entry
        return self.create(row, decision.choice, link_keys)

    # --- creating -----------------------------------------------------------------------

    def create(
        self,
        row: RowWork,
        hit: Mapping[str, Any] | None = None,
        link_keys: Sequence[str] = (),
    ) -> Entry | None:
        """A new WORK + ENTRY (one blank Backlog SESSION), from the row or a searched hit.
        None when the owner deleted the ENTRY these link keys or IDs belonged to (stage 48)."""
        title = str(hit.get("title") or row.title) if hit else row.title
        polish = (hit.get("polish_title") if hit else None) or row.polish_title
        year = hit.get("year") if hit and isinstance(hit.get("year"), int) else row.year
        raw_ids = {str(s): str(v) for s, v in ((hit or {}).get("external_ids") or {}).items()}
        ids = valid_ids(raw_ids, self.report.warn)
        if self.deleted.blocked(self.importer, link_keys, ids):
            self.report.count(BLOCKED)
            return None
        creator_key = load_media_settings()[self.medium].creator_detail
        # With no SOURCE ID the row's creator is all there is (the Creator column); with one,
        # completing the entry fills the SOURCE's own names.
        details = {creator_key: [row.creator]} if row.creator and creator_key and not ids else {}
        work = Work(
            medium=self.medium,
            original_title=title,
            polish_title=polish if isinstance(polish, str) and polish != title else None,
            release_date=date(year, 1, 1) if year else None,
            release_precision=DatePrecision.YEAR if year else DatePrecision.UNKNOWN,
            external_ids=[WorkExternalId(source=s, value=v) for s, v in ids.items()],
            details=details,
        )
        entry = Entry(work=work, sessions=[EntrySession(sequence=1, status=Status.BACKLOG)])
        self.db.add(entry)
        self.db.flush()
        self.entries[work.id] = entry
        self.created_ids.add(entry.id)
        for source, value in ids.items():
            self.id_index[(source, value)] = work.id
        self._index(entry)
        self.new_entries.append(NewEntry(work.id, entry.id, title))
        self.report.count(
            f"{ADDED_NOUN.get(self.medium, self.medium.value + 's')} added to the library"
        )
        return entry

    # --- sessions -----------------------------------------------------------------------

    def link(self, key: str, session: EntrySession) -> None:
        self.db.add(ImportLink(importer=self.importer, source_key=key, session=session))
        self.links[key] = session

    def new_session(self, entry: Entry) -> EntrySession:
        session = queue_replay(entry)
        self.report.count("sessions added")
        return session

    def mark_finished(self, session: EntrySession, day: date | None) -> bool:
        """Finished (watched), on `day` when known; a dated SESSION is placed in its PERIOD.
        A date already there is kept. True when anything changed."""
        changed = False
        if session.status is Status.BACKLOG:
            session.status = Status.FINISHED
            changed = True
        if day is not None and session.finish_date is None:
            session.finish_date = day
            session.finish_precision = DatePrecision.DAY
            changed = True
        if changed:
            placed = assign_period(session, self.periods)
            if placed is not None and placed not in self.periods:
                self.periods.append(placed)
                self.report.count("periods created")
        return changed

    def set_note(self, session: EntrySession, note: str | None) -> bool:
        """The imported review as the THOUGHTS NOTE (Private), only where there is none."""
        if not note or session.note == note:
            return False
        if session.note:
            self.report.count("your own notes kept")
            return False
        session.note = note
        self.report.count("notes added")
        return True


# --- searching rows not in the library ----------------------------------------------------

type Lookup = Callable[[RowWork], Mapping[str, str]]


def source_lookup(
    sources: Sequence[MetadataSource], settings: MatchSettings, medium: Medium | None = None
) -> Lookup:
    """The external IDs of the first SOURCE's exact title + year hit for a row (searched by
    its title, then its Polish title; "creator title" where the MEDIUM's SOURCES search that
    way, `search_with_creator`); a hit naming makers must share one with the row's creator.
    {} when none is exact. A SOURCE error counts as none."""
    active = [source for source in sources if not source.disabled_reason]
    medium_settings = load_media_settings()[medium] if medium is not None else None
    creator_key = medium_settings.creator_detail if medium_settings else None
    with_creator = bool(medium_settings and medium_settings.search_with_creator)

    def lookup(row: RowWork) -> Mapping[str, str]:
        local = LocalWork(row.title, row.year, row.polish_title)
        creators = [row.creator] if row.creator else []
        wanted = creator_keys(creators)
        titles = (row.title, row.polish_title, row.aka)
        for source in active:
            by_creator = with_creator and takes_creator(source)
            queries = dict.fromkeys(search_query(t, creators, by_creator) for t in titles if t)
            for query in queries:
                try:
                    hits = source.search(query, settings.search_limit, year=row.year)
                except SourceError as error:
                    log.warning("%s search for %r failed: %s", source.name, query, error)
                    continue
                hits = [hit for hit in hits if agrees_on_creator(wanted, hit, creator_key)]
                result = match(local, hits, settings)
                if result.decision is Decision.ACCEPT and result.accepted is not None:
                    return dict(result.accepted.external_ids)
        return {}

    return lookup


def rows_to_search(
    sessions: sessionmaker[Session],
    importer: str,
    medium: Medium,
    rows: Sequence[tuple[RowWork, Sequence[str]]],
    match_settings: MatchSettings,
) -> list[RowWork]:
    """The rows (with their IMPORT LINK keys) the library can't place by itself. Read only."""
    with sessions() as db:
        library = LibraryRows(db, importer, medium, ImportReport(importer=importer), match_settings)
        return [row for row, keys in rows if library.needs_search(row, keys)]


def search_new_works(
    sessions: sessionmaker[Session],
    settings: Settings,
    importer: str,
    medium: Medium,
    rows: Sequence[tuple[RowWork, Sequence[str]]],
    progress: Progress | None = None,
    match_settings: MatchSettings | None = None,
) -> dict[str, Mapping[str, str]]:
    """Row key → accepted external IDs for every row not in the library, searched with the
    MEDIUM's SOURCES outside any write transaction (network calls must not lock the DB)."""
    match_settings = match_settings or load_match_settings()
    pending = rows_to_search(sessions, importer, medium, rows, match_settings)
    if not pending:
        return {}
    found: dict[str, Mapping[str, str]] = {}
    with create_http_client(settings.data_dir) as http:
        lookup = source_lookup(match_sources(medium, http, settings.keys), match_settings, medium)
        for number, row in enumerate(pending):
            if progress is not None:
                progress(0.1 * number / len(pending), f"searching {row.title}")
            ids = lookup(row)
            if ids:
                found[row.key] = ids
    return found


# --- completing new entries ------------------------------------------------------------

type Complete = Callable[[NewEntry], Mapping[str, Any]]


def complete_new_entries(
    report: ImportReport,
    new_entries: Sequence[NewEntry],
    complete: Complete,
    progress: Progress | None = None,
) -> None:
    """Metadata and a COVER for each new entry (`complete` = QUICK-ADD's background part).
    A failure is a warning; the entry stays as imported."""
    total = len(new_entries)
    for number, new in enumerate(new_entries):
        if progress is not None:
            progress(0.1 + 0.9 * number / total, new.title)
        try:
            outcome = complete(new)
        except Exception as error:  # one bad entry must not stop the others
            log.exception("completing %s failed", new.title)
            report.warn(f"{new.title!r}: metadata / cover failed: {error}")
            continue
        report.count("new entries completed")
        if (outcome.get("cover") or {}).get("status") == "fetched":
            report.count("covers fetched")


def complete_with_sources(
    sessions: sessionmaker[Session],
    settings: Settings,
    medium: Medium,
    report: ImportReport,
    new_entries: Sequence[NewEntry],
    progress: Progress | None = None,
) -> None:
    """`complete_new_entries` with the MEDIUM's real SOURCES and the cover pipeline."""
    if not new_entries:
        return
    with create_http_client(settings.data_dir) as http:
        pipeline = CoverPipeline(
            sessions,
            CoverStore.for_data_dir(settings.data_dir),
            http,
            cover_sources(http, settings.keys),
        )
        sources = match_sources(medium, http, settings.keys)
        length = length_source(medium, http)

        def complete(new: NewEntry) -> Mapping[str, Any]:
            return complete_entry(
                sessions, sources, length, pipeline, new.work_id, new.entry_id, new=True
            )

        complete_new_entries(report, new_entries, complete, progress)
