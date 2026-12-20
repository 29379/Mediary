"""Search every SOURCE of a MEDIUM at once (QUICK-ADD, IMPORT REVIEW's manual search).

The hits are merged into one result per WORK: two hits are the same WORK when they share an
external ID (e.g. Wikidata's Steam ID and Steam's own), also through a third hit. The hit
from the earliest SOURCE leads; later ones fill in what it lacks.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date

from mediary.config import ApiKeys
from mediary.library.enums import DatePrecision, Medium
from mediary.metadata.http import HttpClient
from mediary.metadata.registry import MEDIUM_SOURCES
from mediary.metadata.types import MetadataSource, SourceError, WorkCandidate, best_release

# The SOURCES searched per MEDIUM, in order. A MEDIUM missing here can't be searched yet.
SEARCH_SOURCES: dict[Medium, Callable[[HttpClient, ApiKeys], list[MetadataSource]]] = {
    medium: sources.match for medium, sources in MEDIUM_SOURCES.items()
}


@dataclass(frozen=True)
class SearchHit:
    """One WORK as the merged SOURCES describe it. `source` + `source_id` is the leading hit."""

    source: str
    source_id: str
    sources: tuple[str, ...]
    title: str
    polish_title: str | None
    release_date: date | None
    release_precision: DatePrecision
    external_ids: dict[str, str]
    cover_url: str | None
    kind: str | None
    creators: tuple[str, ...] = ()  # the MEDIUM's creator detail (film directors, ...)

    @property
    def year(self) -> int | None:
        if self.release_date is None or self.release_precision is DatePrecision.UNKNOWN:
            return None
        return self.release_date.year


@dataclass(frozen=True)
class SearchResult:
    hits: list[SearchHit]
    warnings: list[str]


def _ids(candidate: WorkCandidate) -> set[tuple[str, str]]:
    return {*candidate.external_ids.items(), (candidate.source, candidate.source_id)}


def group_candidates(groups: Sequence[Sequence[WorkCandidate]]) -> list[list[WorkCandidate]]:
    """Clusters of candidates sharing an external ID, in first-seen order. `groups` holds
    each SOURCE's hits, in SOURCE order, so a cluster's candidates are in SOURCE order too."""
    clusters: list[tuple[set[tuple[str, str]], list[WorkCandidate]]] = []
    for hits in groups:
        for candidate in hits:
            ids = _ids(candidate)
            joined = [cluster for cluster in clusters if cluster[0] & ids]
            if not joined:
                clusters.append((ids, [candidate]))
                continue
            first = joined[0]
            for other in joined[1:]:  # the candidate links two clusters: fold them together
                first[0].update(other[0])
                first[1].extend(other[1])
                clusters.remove(other)
            first[0].update(ids)
            first[1].append(candidate)
    order = {id(c): n for n, c in enumerate(c for hits in groups for c in hits)}
    return [sorted(members, key=lambda c: order[id(c)]) for _, members in clusters]


def merge(cluster: Sequence[WorkCandidate], creator_key: str | None = None) -> SearchHit:
    lead = cluster[0]
    ids: dict[str, str] = {}
    for candidate in cluster:
        for source, value in _ids(candidate):
            ids.setdefault(source, value)
    release = best_release(cluster)
    return SearchHit(
        source=lead.source,
        source_id=lead.source_id,
        sources=tuple(dict.fromkeys(c.source for c in cluster)),
        title=lead.title,
        polish_title=next((c.polish_title for c in cluster if c.polish_title), None),
        release_date=release.release_date if release else None,
        release_precision=release.release_precision if release else DatePrecision.UNKNOWN,
        external_ids=ids,
        cover_url=next((c.covers[0].url for c in cluster if c.covers), None),
        kind=next((str(c.details["kind"]) for c in cluster if c.details.get("kind")), None),
        creators=_creators(cluster, creator_key),
    )


def _creators(cluster: Sequence[WorkCandidate], key: str | None) -> tuple[str, ...]:
    found: object = next((c.details[key] for c in cluster if key and c.details.get(key)), [])
    return tuple(str(name) for name in found) if isinstance(found, list) else (str(found),)


def merge_candidates(
    groups: Sequence[Sequence[WorkCandidate]], creator_key: str | None = None
) -> list[SearchHit]:
    return [merge(cluster, creator_key) for cluster in group_candidates(groups)]


def search_sources(
    sources: Sequence[MetadataSource], query: str, limit: int, creator_key: str | None = None
) -> SearchResult:
    """Ask every usable SOURCE in order. A failing or disabled SOURCE becomes a warning.
    `creator_key` names the details key a hit's `creators` come from."""
    warnings: list[str] = []
    groups: list[list[WorkCandidate]] = []
    for source in sources:
        if source.disabled_reason:
            warnings.append(f"{source.name} skipped: {source.disabled_reason}")
            continue
        try:
            groups.append(source.search(query, limit))
        except SourceError as error:
            warnings.append(str(error))
    return SearchResult(merge_candidates(groups, creator_key), warnings)
