"""Searching every SOURCE at once: hits merged and deduped by external ID (no network)."""

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mediary.library.enums import DatePrecision, Medium
from mediary.metadata import search
from mediary.metadata.search import merge_candidates, search_sources
from mediary.metadata.types import CoverCandidate, SourceError, WorkCandidate


def hit(
    source: str,
    source_id: str,
    title: str,
    released: date | None = None,
    *,
    ids: dict[str, str] | None = None,
    polish: str | None = None,
    cover: bool = True,
) -> WorkCandidate:
    return WorkCandidate(
        source=source,
        source_id=source_id,
        title=title,
        polish_title=polish,
        release_date=released,
        release_precision=DatePrecision.DAY if released else DatePrecision.UNKNOWN,
        external_ids={source: source_id, **(ids or {})},
        covers=(CoverCandidate(f"https://img/{source}/{source_id}.jpg", source, "header"),)
        if cover
        else (),
        details={"kind": "game"},
    )


class FakeSource:
    def __init__(
        self, name: str, hits: list[WorkCandidate], *, error: str = "", off: str = ""
    ) -> None:
        self.name = name
        self.hits = hits
        self.error = error
        self.off = off
        self.queries: list[tuple[str, int]] = []

    @property
    def disabled_reason(self) -> str | None:
        return self.off or None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        self.queries.append((query, limit))
        if self.error:
            raise SourceError(self.name, self.error)
        return self.hits[:limit]

    def details(self, source_id: str) -> WorkCandidate | None:
        return next((c for c in self.hits if c.source_id == source_id), None)


STEAM_HADES = hit("steam", "1145360", "Hades", date(2020, 9, 17))
STEAM_HADES_2 = hit("steam", "1145350", "Hades II", date(2025, 9, 25))
RAWG_HADES = hit("rawg", "hades-2", "Hades", date(2020, 9, 17), cover=False)
WIKIDATA_HADES = hit(
    "wikidata",
    "Q63206035",
    "Hades",
    date(2018, 12, 6),
    ids={"steam": "1145360", "rawg": "hades-2"},
    polish="Hades (pl)",
    cover=False,
)
WIKIDATA_OTHER = hit("wikidata", "Q1", "Hades (comic)", cover=False)


def test_hits_sharing_an_id_merge_and_the_first_source_leads() -> None:
    merged = merge_candidates(
        [[STEAM_HADES, STEAM_HADES_2], [RAWG_HADES], [WIKIDATA_HADES, WIKIDATA_OTHER]]
    )

    assert [(m.source, m.source_id) for m in merged] == [
        ("steam", "1145360"),
        ("steam", "1145350"),
        ("wikidata", "Q1"),
    ]
    hades = merged[0]
    assert hades.sources == ("steam", "rawg", "wikidata")
    assert hades.external_ids == {"steam": "1145360", "rawg": "hades-2", "wikidata": "Q63206035"}
    assert hades.title == "Hades"
    assert hades.polish_title == "Hades (pl)"  # filled from a later source
    assert hades.year == 2018  # the earliest known release, as enrichment takes it
    assert hades.cover_url == "https://img/steam/1145360.jpg"
    assert hades.kind == "game"


def test_a_later_hit_can_join_two_earlier_clusters() -> None:
    """RAWG and Steam share nothing directly; Wikidata carries both IDs and links them."""
    merged = merge_candidates([[RAWG_HADES], [STEAM_HADES], [WIKIDATA_HADES]])

    assert len(merged) == 1
    assert merged[0].sources == ("rawg", "steam", "wikidata")
    assert merged[0].cover_url == "https://img/steam/1145360.jpg"


def test_search_sources_skips_disabled_and_reports_errors() -> None:
    steam = FakeSource("steam", [STEAM_HADES])
    rawg = FakeSource("rawg", [RAWG_HADES], off="no API key")
    wikidata = FakeSource("wikidata", [WIKIDATA_HADES], error="HTTP 503")

    result = search_sources([steam, rawg, wikidata], "Hades", 3)

    assert [h.source_id for h in result.hits] == ["1145360"]
    assert result.warnings == ["rawg skipped: no API key", "wikidata: HTTP 503"]
    assert steam.queries == [("Hades", 3)]
    assert rawg.queries == []


@pytest.fixture
def fake_sources(monkeypatch: pytest.MonkeyPatch) -> list[FakeSource]:
    sources = [FakeSource("steam", [STEAM_HADES]), FakeSource("wikidata", [WIKIDATA_HADES])]
    monkeypatch.setitem(search.SEARCH_SOURCES, Medium.GAME, lambda *_: sources)
    return sources


def test_api_search_merges_and_marks_entries_already_in_the_library(
    app_client: TestClient, fake_sources: list[FakeSource]
) -> None:
    body: dict[str, Any] = {
        "medium": "game",
        "title": "Hades",
        "external_ids": {"wikidata": "Q63206035"},
    }
    owner = app_client.post("/api/entries", json=body).json()["id"]

    response = app_client.get("/api/search", params={"medium": "game", "q": " Hades "})

    assert response.status_code == 200
    out = response.json()
    assert out["warnings"] == []
    [found] = out["hits"]
    assert (found["source"], found["source_id"], found["year"]) == ("steam", "1145360", 2018)
    assert found["release_precision"] == "day"
    assert found["sources"] == ["steam", "wikidata"]
    assert found["entry_id"] == owner
    assert fake_sources[0].queries == [("Hades", 5)]


def test_api_search_rejects_unsupported_media_and_short_queries(
    app_client: TestClient, fake_sources: list[FakeSource]
) -> None:
    # No book SOURCES yet (stage 33).
    assert app_client.get("/api/search", params={"medium": "book", "q": "Up"}).status_code == 422
    assert app_client.get("/api/search", params={"medium": "game", "q": "H"}).status_code == 422
    assert fake_sources[0].queries == []
