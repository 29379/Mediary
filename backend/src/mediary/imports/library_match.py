"""Matching import rows to games already in the library (shared by the Steam and saved-page
IMPORTERS): similar-title candidates for IMPORT REVIEW, and the WORK a review decision names."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from mediary.imports.matching import (
    LocalWork,
    MatchSettings,
    creator_keys,
    detail_names,
    normalise_title,
    similarity,
)
from mediary.library.media import load_media_settings
from mediary.library.models import Work

LIBRARY = "library"  # the candidate source of a game already in the library

type IdIndex = dict[tuple[str, str], uuid.UUID]


@dataclass(frozen=True)
class LibraryWork:
    """A library WORK as the title matcher sees it."""

    id: uuid.UUID
    local: LocalWork
    # Normalised names of its makers (albums: the artists), for rows that name them (RYM).
    creators: frozenset[str] = field(default_factory=frozenset)

    def made_by(self, creator: str | None) -> bool:
        """The row's creator agrees with this WORK's, or one of them is unknown."""
        if not creator or not self.creators:
            return True
        return not self.creators.isdisjoint(creator_keys([creator]))


def local_work(work: Work) -> LocalWork:
    return LocalWork(
        title=work.original_title,
        year=work.release_date.year if work.release_date else None,
        polish_title=work.polish_title,
        external_ids={external.source: external.value for external in work.external_ids},
    )


def work_creators(work: Work) -> frozenset[str]:
    """The normalised names in the WORK's creator detail (`media.toml creator_detail`)."""
    key = load_media_settings()[work.medium].creator_detail
    return frozenset(creator_keys(detail_names(work.details or {}, key)))


def similar_works(
    title: str, library: Sequence[LibraryWork], settings: MatchSettings
) -> list[tuple[float, LibraryWork]]:
    """Library WORKS whose title (or Polish title) is similar enough, best first."""
    key = normalise_title(title)
    scored: list[tuple[float, LibraryWork]] = []
    for work in library:
        best = max((similarity(key, other) for other in work.local.keys), default=0.0)
        if best >= settings.min_similarity:
            scored.append((best, work))
    scored.sort(key=lambda pair: (-pair[0], pair[1].local.title.casefold()))
    return scored[: settings.review_candidates]


def library_candidate(score: float | None, work: LibraryWork) -> dict[str, Any]:
    """An IMPORT REVIEW candidate for a library WORK (`work_id` says which)."""
    return {
        "source": LIBRARY,
        "source_id": str(work.id),
        "title": work.local.title,
        "polish_title": work.local.polish_title,
        "year": work.local.year,
        "external_ids": dict(work.local.external_ids),
        "cover_url": None,
        "kind": "already in your library",
        "score": None if score is None else round(score, 3),
        "work_id": str(work.id),
    }


def chosen_work(
    choice: Mapping[str, Any] | None, id_index: Mapping[tuple[str, str], uuid.UUID]
) -> uuid.UUID | None:
    """The library WORK a review decision names: a candidate's `work_id`, else the WORK
    owning one of its external IDs (a manual-search hit)."""
    if not choice:
        return None
    raw = choice.get("work_id")
    if isinstance(raw, str):
        try:
            return uuid.UUID(raw)
        except ValueError:
            pass
    ids = choice.get("external_ids") or {}
    return next((id_index[k] for k in ((s, str(v)) for s, v in ids.items()) if k in id_index), None)
