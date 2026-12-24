"""The common shape every SOURCE client returns (README §7)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from mediary.library.enums import DatePrecision
from mediary.security.ids import valid_ids


class SourceError(Exception):
    """A SOURCE could not be reached or answered with something unusable."""

    def __init__(self, source: str, message: str) -> None:
        super().__init__(f"{source}: {message}")
        self.source = source


@dataclass(frozen=True)
class CoverCandidate:
    url: str
    source: str
    kind: str  # header, capsule, hero, background, screenshot, image, ...
    width: int | None = None
    height: int | None = None


@dataclass(frozen=True)
class WorkCandidate:
    """One WORK as one SOURCE describes it. `external_ids` maps a source name to its ID."""

    source: str
    source_id: str
    title: str
    polish_title: str | None = None
    aliases: tuple[str, ...] = ()
    release_date: date | None = None
    release_precision: DatePrecision = DatePrecision.UNKNOWN
    external_ids: Mapping[str, str] = field(default_factory=dict)
    length_hours: float | None = None
    covers: tuple[CoverCandidate, ...] = ()
    # Medium-specific metadata (developers, publishers, genres, platforms, kind, ...).
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # A SOURCE's response is untrusted: an ID not matching its SOURCE's pattern (data in
        # security.toml) is dropped here, before it is stored or put in another request.
        object.__setattr__(self, "external_ids", valid_ids(self.external_ids))

    @property
    def year(self) -> int | None:
        if self.release_date is None or self.release_precision is DatePrecision.UNKNOWN:
            return None
        return self.release_date.year


class MetadataSource(Protocol):
    """A SOURCE client. `disabled_reason` is None when the source can be used."""

    name: str

    @property
    def disabled_reason(self) -> str | None: ...

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        """Candidates for `query`. `year` is the release year when known: a SOURCE that can
        narrow its search by it does (TMDB, round 4), the others ignore it."""
        ...

    def details(self, source_id: str) -> WorkCandidate | None: ...


def takes_creator(source: MetadataSource) -> bool:
    """Whether a SOURCE's free-text search understands "creator title" (`creator_in_query`:
    MusicBrainz, Open Library). The others get the title alone: Wikidata finds nothing for
    "author title" (K.27, beta round)."""
    return bool(getattr(source, "creator_in_query", False))


def id_source(source: MetadataSource) -> str:
    """The external-ID key a SOURCE looks a WORK up by: its own name, unless it names another
    SOURCE's in `id_source` (Cover Art Archive reads MusicBrainz release-group IDs)."""
    return str(getattr(source, "id_source", source.name))


def lookup_id(source: MetadataSource, ids: Mapping[str, str]) -> str | None:
    """The ID to ask a SOURCE's `details` for: the WORK's ID of `id_source(source)`, else one of
    the other IDs the SOURCE can look a WORK up by (`lookup_by`: TVmaze takes an IMDb ID)."""
    own = ids.get(id_source(source))
    if own is not None:
        return own
    for key in getattr(source, "lookup_by", ()):
        value = ids.get(str(key))
        if value is not None:
            return value
    return None


def fetched_on_key(source: str) -> str:
    """The WORK.details key holding the day a SOURCE's data was fetched, for SOURCES whose
    terms cap how long it may be kept (`refresh_days` in metadata_sources.toml)."""
    return f"{source}_fetched_on"


PRECISION_RANK = {
    DatePrecision.UNKNOWN: 0,
    DatePrecision.YEAR: 1,
    DatePrecision.MONTH: 2,
    DatePrecision.DAY: 3,
}


def best_release(candidates: Sequence[WorkCandidate]) -> WorkCandidate | None:
    """The earliest known release year; within it, the most precise date."""
    known = [c for c in candidates if c.release_date and c.year is not None]
    return min(
        known,
        key=lambda c: (c.year, -PRECISION_RANK[c.release_precision]),
        default=None,
    )
