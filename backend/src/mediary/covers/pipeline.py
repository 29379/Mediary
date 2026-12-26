"""The cover pipeline: COVER CANDIDATES → download → auto-crop → derivatives → current (README §8).

Candidates come from the MEDIUM's SOURCES in the order set in covers.toml, looked up by the
external IDs the WORK already has (enrichment stores them). A SOURCE with a `resolve` method
(SteamGridDB, stage 46) finds a WORK it has no ID for by title + year, and the ID is stored.
A fetch asks the SOURCES lazily: the next one only when the earlier ones gave no usable new
image ("choose another" lists them all). A fetch skips every URL and every
original hash the entry has had, rejected or not, so a re-fetch never returns an image it already
tried; when nothing new is left the result is `exhausted` and the current cover is unchanged.

Network work happens outside any database transaction; each stored cover is one short one.
"""

import enum
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mediary.config import ApiKeys, Settings
from mediary.covers import service
from mediary.covers.models import Cover, set_current
from mediary.covers.settings import CoverSettings, load_cover_settings
from mediary.covers.storage import CoverStore, CoverStoreError, content_hash
from mediary.library import locks, protection
from mediary.library.enums import Medium
from mediary.library.models import Work, WorkExternalId
from mediary.metadata.http import (
    HttpClient,
    ResponseTooLargeError,
    UnsafeUrlError,
    create_http_client,
)
from mediary.metadata.registry import cover_only_sources, match_sources
from mediary.metadata.types import (
    CoverCandidate,
    MetadataSource,
    SourceError,
    id_source,
    lookup_id,
)

type Progress = Callable[[float, str], None]


class FetchStatus(enum.StrEnum):
    FETCHED = "fetched"  # a new (or chosen) cover is now current
    EXHAUSTED = "exhausted"  # no candidate left that was not tried; nothing changed
    FAILED = "failed"  # the entry is gone or the chosen candidate could not be used
    PROTECTED = "protected"  # a bulk job left a PROTECTED entry alone (stage 48)


@dataclass(frozen=True)
class FetchResult:
    entry_id: uuid.UUID
    status: FetchStatus
    message: str
    cover_id: uuid.UUID | None = None
    warnings: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "entry_id": str(self.entry_id),
            "status": self.status.value,
            "message": self.message,
            "cover_id": str(self.cover_id) if self.cover_id else None,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class EntrySnapshot:
    """What a fetch needs to know about an entry, read before any network call."""

    entry_id: uuid.UUID
    title: str
    medium: Medium
    external_ids: Mapping[str, str]
    tried_urls: frozenset[str]
    tried_hashes: frozenset[str]
    rejected_urls: frozenset[str] = field(default_factory=frozenset)
    work_id: uuid.UUID | None = None  # None: a friend's WORK (nothing is stored on it)
    year: int | None = None
    polish_title: str | None = None


@dataclass(frozen=True)
class CandidateView:
    candidate: CoverCandidate
    tried: bool  # the entry already has (or had) a cover from this URL
    rejected: bool  # ... and the user rejected it


def snapshot(db: Session, entry_id: uuid.UUID) -> EntrySnapshot:
    entry = service.load_entry(db, entry_id)
    covers = service.entry_covers(db, entry_id)
    return EntrySnapshot(
        entry_id=entry.id,
        title=entry.work.original_title,
        medium=entry.work.medium,
        external_ids={ext.source: ext.value for ext in entry.work.external_ids},
        tried_urls=frozenset(c.url for c in covers if c.url),
        tried_hashes=frozenset(c.original_hash for c in covers),
        rejected_urls=frozenset(c.url for c in covers if c.url and c.rejected),
        work_id=entry.work.id,
        year=entry.work.release_date.year if entry.work.release_date else None,
        polish_title=entry.work.polish_title,
    )


def source_candidates(
    ids: Mapping[str, str], source: MetadataSource, warnings: list[str]
) -> list[CoverCandidate]:
    """One SOURCE's images for the WORK (none without an ID, or on an error: a warning)."""
    source_id = lookup_id(source, ids)
    if source_id is None or source.disabled_reason:
        return []
    try:
        candidate = source.details(source_id)
    except SourceError as error:
        warnings.append(str(error))
        return []
    return list(candidate.covers) if candidate else []


def gather_candidates(
    entry: EntrySnapshot, sources: Sequence[MetadataSource]
) -> tuple[list[CoverCandidate], list[str]]:
    """Every source's images for the WORK, in source order, without repeated URLs."""
    found: list[CoverCandidate] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for source in sources:
        for cover in source_candidates(entry.external_ids, source, warnings):
            if cover.url not in seen:
                seen.add(cover.url)
                found.append(cover)
    return found, warnings


class CoverPipeline:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        store: CoverStore,
        http: HttpClient,
        sources: Mapping[Medium, Sequence[MetadataSource]],
        settings: CoverSettings | None = None,
    ) -> None:
        self.sessions = sessions
        self.store = store
        self.http = http
        self.sources = sources
        self.settings = settings or load_cover_settings()

    def candidates(self, entry_id: uuid.UUID) -> tuple[list[CandidateView], list[str]]:
        """Every candidate ("choose another"), marked when already tried or rejected."""
        with self.sessions() as db:
            entry = snapshot(db, entry_id)
        sources = self.sources.get(entry.medium, ())
        resolve_warnings: list[str] = []
        for source in sources:
            entry = self._resolve(entry, source, resolve_warnings)
        found, warnings = gather_candidates(entry, sources)
        warnings = resolve_warnings + warnings
        views = [
            CandidateView(c, c.url in entry.tried_urls, c.url in entry.rejected_urls) for c in found
        ]
        return views, warnings

    def fetch(
        self, entry_id: uuid.UUID, url: str | None = None, *, new: bool = False
    ) -> FetchResult:
        """Fetch a new cover (the first untried candidate), or the candidate with `url`. `new`:
        the ENTRY was just created, so an ID a SOURCE resolves is stored unless the ENTRY's own
        switch protects it (ADR-0027)."""
        try:
            with self.sessions() as db:
                entry = snapshot(db, entry_id)
        except service.NotFoundError as error:
            return FetchResult(entry_id, FetchStatus.FAILED, str(error))
        if url is not None and url in entry.tried_urls:
            return self._make_current(entry_id, url)
        if url is not None:
            return self._fetch_chosen(entry, url)
        warnings: list[str] = []
        seen: set[str] = set()
        for source in self.sources.get(entry.medium, ()):
            entry = self._resolve(entry, source, warnings, new=new)
            for candidate in source_candidates(entry.external_ids, source, warnings):
                if candidate.url in seen or candidate.url in entry.tried_urls:
                    continue
                seen.add(candidate.url)
                data = self._download(candidate, warnings)
                if data is None or content_hash(data) in entry.tried_hashes:
                    continue  # unusable, or the same image under another URL
                cover = self._store(entry_id, candidate, data, warnings)
                if cover is not None:
                    message = f"new cover from {candidate.source} ({candidate.kind})"
                    return FetchResult(
                        entry_id, FetchStatus.FETCHED, message, cover, tuple(warnings)
                    )
        message = f"no new cover candidate for {entry.title}; the cover is unchanged"
        if not any(source in entry.external_ids for source in self._source_names(entry.medium)):
            message += " (the work has no source IDs yet: run enrichment first)"
        return FetchResult(entry_id, FetchStatus.EXHAUSTED, message, None, tuple(warnings))

    def _fetch_chosen(self, entry: EntrySnapshot, url: str) -> FetchResult:
        """The candidate the user chose under "Choose another" (any SOURCE)."""
        found, warnings = gather_candidates(entry, self.sources.get(entry.medium, ()))
        candidate = next((c for c in found if c.url == url), None)
        if candidate is None:
            message = "that image is not one of this entry's cover candidates"
            return FetchResult(
                entry.entry_id, FetchStatus.FAILED, message, warnings=tuple(warnings)
            )
        data = self._download(candidate, warnings)
        cover = None if data is None else self._store(entry.entry_id, candidate, data, warnings)
        if cover is None:
            message = "the image could not be used"
            return FetchResult(entry.entry_id, FetchStatus.FAILED, message, None, tuple(warnings))
        message = f"new cover from {candidate.source} ({candidate.kind})"
        return FetchResult(entry.entry_id, FetchStatus.FETCHED, message, cover, tuple(warnings))

    def _resolve(
        self,
        entry: EntrySnapshot,
        source: MetadataSource,
        warnings: list[str],
        *,
        new: bool = False,
    ) -> EntrySnapshot:
        """`entry` with the SOURCE's ID found by title + year when it has none and the SOURCE
        can `resolve` (SteamGridDB). On an ENTRY's WORK the ID is stored too, unless another
        WORK owns it or the user locked that SOURCE (then it is not used either)."""
        resolve = getattr(source, "resolve", None)
        name = id_source(source)
        if resolve is None or source.disabled_reason or lookup_id(source, entry.external_ids):
            return entry
        try:
            found = resolve(entry.title, entry.year, entry.polish_title)
        except SourceError as error:
            warnings.append(str(error))
            return entry
        if found is None:
            return entry
        stored = entry.work_id is None or self._store_id(
            entry.work_id, name, found, warnings, new=new
        )
        if not stored:
            return entry
        return replace(entry, external_ids={**entry.external_ids, name: found})

    def _store_id(
        self, work_id: uuid.UUID, source: str, value: str, warnings: list[str], *, new: bool = False
    ) -> bool:
        with self.sessions.begin() as db:
            owner = db.scalar(
                select(WorkExternalId.work_id).where(
                    WorkExternalId.source == source, WorkExternalId.value == value
                )
            )
            if owner is not None:
                if owner != work_id:
                    warnings.append(f"{source}:{value} already belongs to another work")
                return owner == work_id
            work = db.get(Work, work_id)
            if work is None or not locks.may_add_id(work, source):
                return False
            if protection.work_is_protected(db, work_id, new=new):
                return True  # PROTECTED (stage 48): used for this fetch, never stored
            work.external_ids.append(WorkExternalId(source=source, value=value))
        return True

    def replace_source(self, entry_id: uuid.UUID, source: str) -> str:
        """Re-fetch an entry whose current cover came from `source`, keeping that cover
        unless another SOURCE gives a new one (`mediary covers refetch --current-source`,
        stage 46): the next image of the same SOURCE (another RAWG in-game shot) is not
        better, so the earlier cover is made current again. Returns the outcome label."""
        if self.is_protected(entry_id):
            return FetchStatus.PROTECTED.value
        with self.sessions() as db:
            covers = service.entry_covers(db, entry_id)
            before = next((cover.id for cover in covers if cover.current), None)
        result = self.fetch(entry_id)
        if result.status is not FetchStatus.FETCHED or result.cover_id is None:
            return result.status.value
        with self.sessions.begin() as db:
            new = db.get(Cover, result.cover_id)
            if new is not None and new.source == source and before is not None:
                service.choose(db, entry_id, before)
                return f"kept (only {source} images left)"
            return f"new cover from {new.source if new else '?'}"

    def is_protected(self, entry_id: uuid.UUID) -> bool:
        with self.sessions() as db:
            return protection.entry_is_protected(db, entry_id)

    def bulk_refetch(
        self, entry_ids: Sequence[uuid.UUID], progress: Progress | None = None
    ) -> list[FetchResult]:
        results: list[FetchResult] = []
        for done, entry_id in enumerate(entry_ids):
            if self.is_protected(entry_id):  # PROTECTED (stage 48): left alone
                message = "protected; unprotect it to re-fetch its cover"
                results.append(FetchResult(entry_id, FetchStatus.PROTECTED, message))
            else:
                results.append(self.fetch(entry_id))
            if progress is not None:
                progress((done + 1) / len(entry_ids), results[-1].message)
        return results

    def first_image(
        self, medium: Medium, title: str, external_ids: Mapping[str, str]
    ) -> tuple[CoverCandidate, bytes, list[str]] | None:
        """The first candidate image of a WORK that downloads (FRIENDS' works, stage 41: no
        ENTRY, nothing tried before). Same SOURCES, order and safe download as `fetch`."""
        work = EntrySnapshot(
            entry_id=uuid.uuid4(),
            title=title,
            medium=medium,
            external_ids=external_ids,
            tried_urls=frozenset(),
            tried_hashes=frozenset(),
        )
        warnings: list[str] = []
        for source in self.sources.get(medium, ()):
            work = self._resolve(work, source, warnings)
            for candidate in source_candidates(work.external_ids, source, warnings):
                data = self._download(candidate, warnings)
                if data is not None:
                    return candidate, data, warnings
        return None

    def _source_names(self, medium: Medium) -> list[str]:
        """The external-ID keys the MEDIUM's cover SOURCES read (incl. their `lookup_by`)."""
        return [
            key
            for source in self.sources.get(medium, ())
            for key in (id_source(source), *getattr(source, "lookup_by", ()))
        ]

    def _download(self, candidate: CoverCandidate, warnings: list[str]) -> bytes | None:
        """The image bytes through the safe download (https, the SOURCE's allowlisted hosts on
        every redirect hop, public addresses only, capped at `max_image_bytes`); None, with a
        warning, when it is refused or fails, so the next candidate is tried."""
        url = self.http.redact(candidate.url)
        hosts = self.settings.pipeline.image_hosts.get(candidate.source, ())
        try:
            return self.http.download(candidate.url, hosts, self.settings.pipeline.max_image_bytes)
        except httpx.HTTPStatusError as error:
            warnings.append(f"download failed: HTTP {error.response.status_code} ({url})")
        except (UnsafeUrlError, ResponseTooLargeError) as error:
            warnings.append(f"download refused: {error} ({url})")
        except httpx.HTTPError as error:
            warnings.append(f"download failed: {type(error).__name__} ({url})")
        return None

    def _store(
        self, entry_id: uuid.UUID, candidate: CoverCandidate, data: bytes, warnings: list[str]
    ) -> uuid.UUID | None:
        with self.sessions.begin() as db:
            entry = service.load_entry(db, entry_id)
            covers = service.entry_covers(db, entry_id)
            try:
                cover = service.add_image(
                    db,
                    self.store,
                    entry,
                    covers,
                    data,
                    source=candidate.source,
                    url=candidate.url,
                    settings=self.settings,
                    check=candidate.kind in self.settings.pipeline.check_kinds,
                )
            except CoverStoreError as error:
                warnings.append(f"unusable image: {error} ({candidate.url})")
                return None
            db.flush()
            return cover.id

    def _make_current(self, entry_id: uuid.UUID, url: str) -> FetchResult:
        with self.sessions.begin() as db:
            covers = service.entry_covers(db, entry_id)
            chosen: Cover = next(c for c in covers if c.url == url)
            set_current(covers, chosen)
            return FetchResult(entry_id, FetchStatus.FETCHED, "earlier cover chosen", chosen.id)


def cover_sources(http: HttpClient, keys: ApiKeys) -> dict[Medium, list[MetadataSource]]:
    """The SOURCE clients per MEDIUM, in the order covers.toml gives: its match SOURCES and
    its cover-only ones (Cover Art Archive)."""
    order = load_cover_settings().pipeline.sources
    picked: dict[Medium, list[MetadataSource]] = {}
    for medium, names in order.items():
        clients = [*match_sources(medium, http, keys), *cover_only_sources(medium, http, keys)]
        by_name = {source.name: source for source in clients}
        picked[medium] = [by_name[name] for name in names if name in by_name]
    return picked


@contextmanager
def open_pipeline(sessions: sessionmaker[Session], settings: Settings) -> Iterator[CoverPipeline]:
    """A pipeline with the real SOURCE clients and an HTTP client that is closed afterwards."""
    with create_http_client(settings.data_dir) as http:
        yield CoverPipeline(
            sessions,
            CoverStore.for_data_dir(settings.data_dir),
            http,
            cover_sources(http, settings.keys),
        )
