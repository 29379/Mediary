"""Enrichment: match unmatched WORKS of one MEDIUM to its SOURCES and fill in what they lack.

The SOURCES come from `mediary.metadata.registry` (games: Steam → RAWG → Wikidata, HLTB for
LENGTH; films: TMDB → Wikidata, LENGTH from TMDB's runtime). A WORK is unmatched while it has
no external ID from any of its MEDIUM's matching SOURCES. For each one the sources are
searched in order and the hits matched (`mediary.imports.matching`). An accepted hit stores
its external IDs, and its Polish title, release date, details and LENGTH (from the length
SOURCE, else from an accepted hit, converted to the MEDIUM's unit) fill the gaps. A hit
carrying an ID another hit was accepted with (e.g. Wikidata's Steam ID) is accepted by that
ID. Nothing is accepted → an IMPORT REVIEW item with the top candidates (an empty list when
nothing was found, for a manual search); its decision is applied on the next run.

Network calls happen outside transactions; each WORK is written in its own short one, so
job progress can be reported and an interrupted run loses at most one WORK. Re-runnable:
matched WORKS are skipped, and repeated searches come from the HTTP cache.
"""

import logging
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from functools import partial
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.config import Settings
from mediary.imports.matching import (
    Decision,
    LocalWork,
    MatchSettings,
    Reason,
    Scored,
    agrees_on_creator,
    creator_keys,
    detail_names,
    load_match_settings,
    match,
    rank,
    search_query,
    work_with_shared_id,
)
from mediary.imports.report import ImportReport
from mediary.imports.review import (
    ImportReviewItem,
    ReviewKind,
    ReviewState,
    queue_review,
    reopen,
)
from mediary.library import locks, protection
from mediary.library.enums import DatePrecision, Medium
from mediary.library.media import load_media_settings
from mediary.library.models import Work, WorkExternalId
from mediary.metadata.http import create_http_client
from mediary.metadata.registry import length_source, match_sources
from mediary.metadata.types import (
    PRECISION_RANK,
    MetadataSource,
    SourceError,
    WorkCandidate,
    best_release,
    lookup_id,
    takes_creator,
)
from mediary.security.ids import is_valid_id
from mediary.sorting.score import length_from_hours

IMPORTER = "enrichment"

log = logging.getLogger(__name__)

type Progress = Callable[[float, str], None]
type Runner = Callable[..., ImportReport]
type Kept = Callable[[str], None]


@dataclass(frozen=True)
class WorkSnapshot:
    id: uuid.UUID
    local: LocalWork
    release_date: date | None
    release_precision: DatePrecision
    length: float | None
    medium: Medium = Medium.GAME
    # Its makers' names (`creator_detail`, media.toml): a hit naming others is not accepted.
    creators: tuple[str, ...] = ()


@dataclass
class Outcome:
    """What the SOURCES said about one WORK. Built without touching the database."""

    accepted: list[WorkCandidate] = field(default_factory=list)  # in SOURCE order
    review: tuple[Scored, ...] = ()
    errors: list[str] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    length: WorkCandidate | None = None
    reasons: list[Reason] = field(default_factory=list)  # why each of `accepted` was

    def found_length(self) -> WorkCandidate | None:
        """The length SOURCE's hit, else the first accepted hit that has a LENGTH (TMDB's
        runtime). Game match SOURCES carry none, so games still take HLTB's only."""
        if self.length is not None:
            return self.length
        return next((c for c in self.accepted if c.length_hours), None)


NO_CANDIDATE = "no candidate from any source; search for it in Import review"


def candidate_payload(item: Scored) -> dict[str, Any]:
    """An IMPORT REVIEW candidate: enough to show it and to fetch it again."""
    candidate = item.candidate
    return {
        "source": candidate.source,
        "source_id": candidate.source_id,
        "title": candidate.title,
        "polish_title": candidate.polish_title,
        "year": candidate.year,
        "external_ids": dict(candidate.external_ids),
        "cover_url": candidate.covers[0].url if candidate.covers else None,
        "kind": candidate.details.get("kind"),
        "score": item.score,
    }


class Enricher:
    """Searches and matches one WORK at a time. Holds no database session."""

    def __init__(
        self,
        sources: Sequence[MetadataSource],
        length_source: MetadataSource | None,
        settings: MatchSettings,
        id_index: dict[tuple[str, str], uuid.UUID],
    ) -> None:
        self.sources = [source for source in sources if not source.disabled_reason]
        self.length_source = length_source
        self.settings = settings
        self.id_index = id_index

    def search(self, work: WorkSnapshot) -> Outcome:
        """Search every SOURCE ("creator title" where the MEDIUM searches that way) and
        accept exact hits whose makers agree with the WORK's; else rank every hit for review."""
        outcome = Outcome()
        hits: dict[str, list[WorkCandidate]] = {}
        medium = load_media_settings()[work.medium]
        for source in self.sources:
            with_creator = medium.search_with_creator and takes_creator(source)
            query = search_query(work.local.title, work.creators, with_creator)
            try:
                hits[source.name] = source.search(
                    query, self.settings.search_limit, year=work.local.year
                )
            except SourceError as error:
                outcome.errors.append(str(error))
        wanted = creator_keys(work.creators)
        agreeing = {
            name: [hit for hit in found if agrees_on_creator(wanted, hit, medium.creator_detail)]
            for name, found in hits.items()
        }
        known = dict(work.local.external_ids)
        pending = list(hits)
        # Repeat while something is accepted: a later hit's IDs can confirm an earlier one.
        progress = True
        while progress:
            progress = False
            for name in list(pending):
                local = LocalWork(work.local.title, work.local.year, work.local.polish_title, known)
                result = match(local, agreeing[name], self.settings)
                if result.decision is not Decision.ACCEPT or result.accepted is None:
                    continue
                pending.remove(name)
                if self.accept(work, result.accepted, known, outcome):
                    outcome.reasons.append(result.reason)
                    progress = True
        if not outcome.accepted:
            every_hit = [c for name in hits for c in hits[name]]
            outcome.review = rank(work.local, every_hit, self.settings)
        outcome.length = self.find_length(work, known)
        return outcome

    def apply_choice(self, work: WorkSnapshot, choice: Mapping[str, Any]) -> Outcome:
        """The candidate the user confirmed or picked in IMPORT REVIEW, fetched in full."""
        outcome = Outcome()
        source = next((s for s in self.sources if s.name == choice.get("source")), None)
        if source is None:
            outcome.errors.append(f"{choice.get('source')}: source not available")
            return outcome
        source_id = str(choice.get("source_id"))
        if not is_valid_id(source.name, source_id):
            outcome.errors.append(f"{source.name}: {source_id[:80]!r} is not a valid ID")
            return outcome
        try:
            candidate = source.details(source_id)
        except SourceError as error:
            outcome.errors.append(str(error))
            return outcome
        if candidate is None:
            outcome.errors.append(f"{source.name}: {choice.get('source_id')} no longer exists")
            return outcome
        known = dict(work.local.external_ids)
        self.accept(work, candidate, known, outcome)
        outcome.length = self.find_length(work, known)
        return outcome

    def lookup(self, work: WorkSnapshot) -> Outcome:
        """The details of every SOURCE the WORK already has an ID for (QUICK-ADD), including
        IDs the fetched details carry. No search: the IDs came from a chosen candidate."""
        outcome = Outcome()
        known = dict(work.local.external_ids)
        pending = list(self.sources)
        progress = True
        while progress:
            progress = False
            for source in list(pending):
                source_id = lookup_id(source, known)
                if source_id is None:
                    continue
                pending.remove(source)
                try:
                    candidate = source.details(source_id)
                except SourceError as error:
                    outcome.errors.append(str(error))
                    continue
                if candidate is not None and self.accept(work, candidate, known, outcome):
                    outcome.reasons.append(Reason.EXTERNAL_ID)
                    progress = True
        outcome.length = self.find_length(work, known)
        return outcome

    def refresh(self, work: WorkSnapshot) -> Outcome:
        """A manual Enrich / refresh: the details of every SOURCE the WORK has an ID for
        (`lookup`), then a search of the SOURCES it still has no ID from."""
        outcome = self.lookup(work)
        known = dict(work.local.external_ids)
        for candidate in outcome.accepted:
            for name, value in candidate.external_ids.items():
                known.setdefault(name, value)
        rest = [source for source in self.sources if source.name not in known]
        if rest:
            local = LocalWork(work.local.title, work.local.year, work.local.polish_title, known)
            more = Enricher(rest, None, self.settings, self.id_index).search(
                replace(work, local=local)
            )
            outcome.accepted.extend(more.accepted)
            outcome.reasons.extend(more.reasons)
            outcome.errors.extend(more.errors)
            outcome.duplicates.extend(more.duplicates)
            if not outcome.accepted:
                outcome.review = more.review
        return outcome

    def accept(
        self,
        work: WorkSnapshot,
        candidate: WorkCandidate,
        known: dict[str, str],
        outcome: Outcome,
    ) -> bool:
        """Accept unless one of the candidate's IDs already belongs to another WORK."""
        same = work_with_shared_id(candidate.external_ids, self.id_index, exclude=work.id)
        if same is not None and same.shared is not None:
            source, value = same.shared
            outcome.duplicates.append(
                f"{candidate.source} hit {candidate.title!r} shares {source}:{value} "
                f"with another work ({same.work_id})"
            )
            return False
        outcome.accepted.append(candidate)
        for name, value in candidate.external_ids.items():
            known.setdefault(name, value)
        return True

    def find_length(self, work: WorkSnapshot, known: Mapping[str, str]) -> WorkCandidate | None:
        source = self.length_source
        if source is None or source.disabled_reason or work.length is not None:
            return None
        try:
            source_id = known.get(source.name)
            if source_id is not None:
                found = source.details(source_id)
                return found if found and found.length_hours else None
            hits = source.search(work.local.title, self.settings.search_limit)
        except SourceError as error:
            log.warning("length lookup failed: %s", error)
            return None
        result = match(LocalWork(work.local.title, work.local.year), hits, self.settings)
        accepted = result.accepted if result.decision is Decision.ACCEPT else None
        return accepted if accepted and accepted.length_hours else None


def review_payload(work: WorkSnapshot) -> dict[str, Any]:
    """An IMPORT REVIEW item's payload. `medium` is written for every MEDIUM but games (the
    review page's default), so its manual search asks the right SOURCES."""
    payload: dict[str, Any] = {
        "work_id": str(work.id),
        "title": work.local.title,
        "year": work.local.year,
    }
    if work.medium is not Medium.GAME:
        payload["medium"] = work.medium.value
    return payload


def _snapshot(work: Work) -> WorkSnapshot:
    year = (
        work.release_date.year
        if work.release_date and work.release_precision is not DatePrecision.UNKNOWN
        else None
    )
    ids = {external.source: external.value for external in work.external_ids}
    creator_key = load_media_settings()[work.medium].creator_detail
    return WorkSnapshot(
        id=work.id,
        local=LocalWork(work.original_title, year, work.polish_title, ids),
        release_date=work.release_date,
        release_precision=work.release_precision,
        length=work.length,
        medium=work.medium,
        creators=tuple(detail_names(work.details or {}, creator_key)),
    )


def _store(
    db: Session,
    work: Work,
    outcome: Outcome,
    settings: MatchSettings,
    index: dict[tuple[str, str], uuid.UUID],
    *,
    overwrite: bool = False,
    kept: Kept | None = None,
) -> bool:
    """Write an outcome's IDs and missing metadata onto `work`. Returns whether it changed.
    Locked fields keep the user's value (`mediary.library.locks`). `overwrite` (a manual
    Enrich / refresh) replaces the SOURCE-owned details the SOURCES give, as the A5 refresh
    does; the Polish title, release date and LENGTH are still only filled (or a year
    refined), since they may be the user's own (e.g. the sheet's hours)."""
    changed = False
    found = [*outcome.accepted, *([outcome.length] if outcome.length else [])]
    for candidate in found:
        for source, value in candidate.external_ids.items():
            if not locks.may_add_id(work, source) or (source, value) in index:
                continue
            work.external_ids.append(WorkExternalId(source=source, value=value))
            index[(source, value)] = work.id
            changed = True
    polish = next((c.polish_title for c in outcome.accepted if c.polish_title), None)
    if polish is not None and work.polish_title is None:
        changed |= locks.write(work, "polish_title", polish, kept)
    release = best_release(outcome.accepted)
    if release is not None and _better_date(work, release):
        dated = (release.release_date, release.release_precision)
        changed |= locks.write(work, "release_date", dated, kept)
    details = dict(work.details)
    fetched_creators = None  # for creators the user edited (kept, only their fetched value)
    for key in settings.detail_keys:
        detail = next((c.details[key] for c in outcome.accepted if c.details.get(key)), None)
        if detail is not None and locks.is_creator_locked(work, key):
            fetched_creators = detail
        elif detail is not None and (overwrite or key not in details):
            details[key] = detail
    if details != work.details:
        work.details = details
        changed = True
    if fetched_creators is not None:
        locks.write(work, locks.CREATORS, fetched_creators, kept)
    length_hit = outcome.found_length()
    hours = length_hit.length_hours if length_hit is not None else None
    if hours and work.length is None:
        length = length_from_hours(hours, load_media_settings()[work.medium])
        changed |= locks.write(work, "length", length, kept)
    db.flush()
    return changed


def _better_date(work: Work, candidate: WorkCandidate) -> bool:
    """Fill an unknown date, or refine a known year with a more precise date in that year."""
    if work.release_date is None or work.release_precision is DatePrecision.UNKNOWN:
        return True
    finer = PRECISION_RANK[candidate.release_precision] > PRECISION_RANK[work.release_precision]
    return finer and candidate.year == work.release_date.year


def unmatched_works(
    db: Session, source_names: set[str], limit: int | None, medium: Medium = Medium.GAME
) -> list[WorkSnapshot]:
    works = db.scalars(
        select(Work)
        .where(Work.medium == medium)
        .options(selectinload(Work.external_ids))
        .order_by(Work.original_title)
    )
    found = [
        _snapshot(work)
        for work in works
        if not source_names & {external.source for external in work.external_ids}
    ]
    return found[:limit] if limit is not None else found


def run_enrichment(
    sessions: sessionmaker[Session],
    sources: Sequence[MetadataSource],
    length_source: MetadataSource | None = None,
    *,
    limit: int | None = None,
    progress: Progress | None = None,
    settings: MatchSettings | None = None,
    medium: Medium = Medium.GAME,
) -> ImportReport:
    """Enrich every unmatched WORK of `medium` (at most `limit`). Commits after each WORK."""
    settings = settings or load_match_settings()
    report = ImportReport(importer=IMPORTER)
    for source in sources:
        if source.disabled_reason:
            report.warn(f"{source.name} skipped: {source.disabled_reason}")
    with sessions() as db:
        # PROTECTED entries (stage 48) are left alone; the report says how many.
        protected = protection.protected_work_ids(db)
        found = unmatched_works(db, {source.name for source in sources}, None, medium)
        works = [work for work in found if work.id not in protected]
        if len(works) < len(found):
            report.count(protection.SKIPPED, len(found) - len(works))
        works = works[:limit] if limit is not None else works
        index: dict[tuple[str, str], uuid.UUID] = {
            (row.source, row.value): row.work_id for row in db.scalars(select(WorkExternalId))
        }
        decisions = {
            item.source_key: item
            for item in db.scalars(
                select(ImportReviewItem).where(ImportReviewItem.importer == IMPORTER)
            )
        }
    report.read = len(works)
    enricher = Enricher(sources, length_source, settings, index)
    for number, work in enumerate(works):
        if progress is not None:
            progress(number / max(len(works), 1), work.local.title)
        _enrich_one(sessions, enricher, work, decisions.get(str(work.id)), settings, report)
    if progress is not None:
        progress(1.0, "done")
    return report


def run_medium_enrichment(
    sessions: sessionmaker[Session],
    settings: Settings,
    *,
    medium: Medium,
    limit: int | None = None,
    progress: Progress | None = None,
) -> ImportReport:
    """Enrichment with the MEDIUM's real SOURCES (`mediary.metadata.registry`)."""
    with create_http_client(settings.data_dir) as http:
        return run_enrichment(
            sessions,
            match_sources(medium, http, settings.keys),
            length_source(medium, http),
            limit=limit,
            progress=progress,
            medium=medium,
        )


def run_game_enrichment(
    sessions: sessionmaker[Session],
    settings: Settings,
    *,
    limit: int | None = None,
    progress: Progress | None = None,
) -> ImportReport:
    """Enrichment with the real game SOURCES (Steam → RAWG → Wikidata, HLTB for length)."""
    return run_medium_enrichment(
        sessions, settings, medium=Medium.GAME, limit=limit, progress=progress
    )


def enrichment_runner(medium: Medium) -> Runner:
    """The entry point for a MEDIUM's enrichment, called as `runner(sessions, settings, *,
    limit, progress)`. Games keep their named one (`run_game_enrichment`)."""
    if medium is Medium.GAME:
        return run_game_enrichment
    return partial(run_medium_enrichment, medium=medium)


def enrich_work(
    sessions: sessionmaker[Session],
    sources: Sequence[MetadataSource],
    length_source: MetadataSource | None,
    work_id: uuid.UUID,
    *,
    settings: MatchSettings | None = None,
    manual: bool = False,
    new: bool = False,
) -> ImportReport:
    """Enrich one WORK (after QUICK-ADD). With an ID from a matching SOURCE, those SOURCES'
    details fill the gaps; without one (a manual entry), it is searched like in a full run.

    `manual` is the entry page's Enrich / refresh (stage 29): every SOURCE is asked (by ID,
    then a search of those without one, even after "keep unmatched"), and the details they
    give replace the stored ones (as the A5 refresh does); titles, dates and LENGTH are filled
    only when empty, and locked fields stay as edited."""
    settings = settings or load_match_settings()
    report = ImportReport(importer=IMPORTER)
    with sessions() as db:
        row = db.get(Work, work_id, options=[selectinload(Work.external_ids)])
        if row is None:
            report.warn(f"work {work_id} not found")
            return report
        # A `new` WORK (its ENTRY was just created, ADR-0027): only the ENTRY's own switch.
        if protection.work_is_protected(db, work_id, new=new):
            report.count(protection.SKIPPED)
            report.skipped = 1
            return report
        work = _snapshot(row)
        index: dict[tuple[str, str], uuid.UUID] = {
            (r.source, r.value): r.work_id for r in db.scalars(select(WorkExternalId))
        }
        decision = db.scalar(
            select(ImportReviewItem).where(
                ImportReviewItem.importer == IMPORTER,
                ImportReviewItem.source_key == str(work_id),
            )
        )
    report.read = 1
    enricher = Enricher(sources, length_source, settings, index)
    has_id = bool({source.name for source in sources} & work.local.external_ids.keys())
    if manual:
        _refresh_one(sessions, enricher, work, decision, settings, report, has_id=has_id)
    else:
        _enrich_one(sessions, enricher, work, decision, settings, report, lookup=has_id, new=new)
    return report


def _refresh_one(
    sessions: sessionmaker[Session],
    enricher: Enricher,
    work: WorkSnapshot,
    decision: ImportReviewItem | None,
    settings: MatchSettings,
    report: ImportReport,
    *,
    has_id: bool,
) -> None:
    """The manual Enrich / refresh of one WORK (`enrich_work(..., manual=True)`)."""
    title = work.local.title
    chosen = decision.choice if decision is not None else None
    if has_id:
        outcome = enricher.refresh(work)
    elif chosen is not None:
        outcome = enricher.apply_choice(work, chosen)
    else:
        outcome = enricher.search(work)
    for duplicate in outcome.duplicates:
        report.warn(f"{title!r}: possible duplicate: {duplicate}")
        report.count("possible duplicates")
    if not outcome.accepted and outcome.errors:
        report.warn(f"{title!r}: {'; '.join(outcome.errors)}; nothing changed")
        report.skipped += 1
        return
    with sessions.begin() as db:
        row = db.get(Work, work.id, options=[selectinload(Work.external_ids)])
        if row is None:  # deleted while the job ran
            report.skipped += 1
            return
        if protection.work_is_protected(db, work.id):  # protected while the job ran
            report.count(protection.SKIPPED)
            report.skipped += 1
            return
        changed = _store(
            db, row, outcome, settings, enricher.id_index, overwrite=True, kept=report.count
        )
        item = db.scalar(
            select(ImportReviewItem).where(
                ImportReviewItem.importer == IMPORTER,
                ImportReviewItem.source_key == str(work.id),
            )
        )
        if outcome.accepted:
            report.count("refreshed from sources")
            if item is not None:
                db.delete(item)  # answered by this match
        else:
            if item is not None and item.state is not ReviewState.OPEN:
                reopen(item)  # asked again: the user changed something (e.g. the title)
            queue_review(
                db,
                importer=IMPORTER,
                kind=ReviewKind.MATCH,
                source_key=str(work.id),
                title=title,
                payload=review_payload(work),
                candidates=[candidate_payload(scored) for scored in outcome.review],
            )
            report.count("sent to review")
            if not outcome.review:
                report.add_unmatched(str(work.id), title, NO_CANDIDATE)
    if changed:
        report.updated += 1
    else:
        report.skipped += 1


def _enrich_one(
    sessions: sessionmaker[Session],
    enricher: Enricher,
    work: WorkSnapshot,
    decision: ImportReviewItem | None,
    settings: MatchSettings,
    report: ImportReport,
    *,
    lookup: bool = False,
    new: bool = False,
) -> None:
    title = work.local.title
    if lookup:
        outcome = enricher.lookup(work)
    elif decision is not None and decision.state is ReviewState.UNMATCHED:
        report.count("kept unmatched")
        report.skipped += 1
        return
    elif decision is not None and decision.choice is not None:
        outcome = enricher.apply_choice(work, decision.choice)
    else:
        outcome = enricher.search(work)
    for duplicate in outcome.duplicates:
        report.warn(f"{title!r}: possible duplicate: {duplicate}")
        report.count("possible duplicates")
    if not outcome.accepted and outcome.errors:
        # Don't send a WORK to review on half the evidence; the next run retries it.
        report.warn(f"{title!r}: {'; '.join(outcome.errors)}; retried next run")
        report.skipped += 1
        return
    with sessions.begin() as db:
        row = db.get(Work, work.id, options=[selectinload(Work.external_ids)])
        if row is None:  # deleted while the job ran
            report.skipped += 1
            return
        if protection.work_is_protected(db, work.id, new=new):  # protected while the job ran
            report.count(protection.SKIPPED)
            report.skipped += 1
            return
        changed = _store(db, row, outcome, settings, enricher.id_index)
        if outcome.accepted:
            if lookup:
                report.count("details fetched by id")
            elif decision is not None and decision.choice is not None:
                report.count("matched from review")
            else:
                first, *linked = outcome.reasons
                by_id = first is Reason.EXTERNAL_ID
                report.count("matched by id" if by_id else "matched by title + year")
                # Further sources accepted through an ID an earlier hit carried.
                if Reason.EXTERNAL_ID in linked:
                    report.count("linked by id", linked.count(Reason.EXTERNAL_ID))
        else:
            # With no candidate at all it still goes to review, with an empty list, so a
            # manual search there can resolve it (a typo, another title; S6.2 round 2).
            queue_review(
                db,
                importer=IMPORTER,
                kind=ReviewKind.MATCH,
                source_key=str(work.id),
                title=title,
                payload=review_payload(work),
                candidates=[candidate_payload(item) for item in outcome.review],
            )
            report.count("sent to review")
            if not outcome.review:
                report.add_unmatched(str(work.id), title, NO_CANDIDATE)
        if outcome.found_length() is not None and work.length is None:
            report.count("lengths filled")
    if changed:
        report.updated += 1
    else:
        report.skipped += 1
