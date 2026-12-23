"""Film SOURCES: the registry, search merging and the CLI (no network)."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from mediary import cli
from mediary.config import ApiKeys
from mediary.library.enums import DatePrecision, Medium
from mediary.metadata import registry
from mediary.metadata.films import film_match_sources
from mediary.metadata.http import HttpClient
from mediary.metadata.search import merge_candidates
from mediary.metadata.types import WorkCandidate

NO_KEYS = ApiKeys(rawg="", tmdb="", steam="", discogs="")

TMDB_ARRIVAL = WorkCandidate(
    source="tmdb_movie",
    source_id="329865",
    title="Arrival",
    polish_title="Nowy początek",
    release_date=date(2016, 11, 10),
    release_precision=DatePrecision.DAY,
    external_ids={"tmdb_movie": "329865", "imdb": "tt2543164", "wikidata": "Q20022969"},
    length_hours=116 / 60,
    details={"directors": ["Denis Villeneuve"]},
)
WIKIDATA_ARRIVAL = WorkCandidate(
    source="wikidata",
    source_id="Q20022969",
    title="Arrival",
    release_date=date(2016, 9, 1),
    release_precision=DatePrecision.DAY,
    external_ids={"wikidata": "Q20022969", "tmdb_movie": "329865"},
)


def test_film_sources_in_readme_order(http: HttpClient) -> None:
    sources = film_match_sources(http, NO_KEYS)
    assert [s.name for s in sources] == ["tmdb_movie", "wikidata"]
    assert [s.name for s in sources if s.disabled_reason] == ["tmdb_movie"]


def test_registry_lists_every_medium(http: HttpClient) -> None:
    assert set(Medium) == registry.SOURCE_MEDIA
    assert [s.name for s in registry.all_sources(Medium.FILM, http, NO_KEYS)] == [
        "tmdb_movie",
        "wikidata",
    ]
    assert registry.length_source(Medium.FILM, http) is None
    assert [s.name for s in registry.all_sources(Medium.GAME, http, NO_KEYS)] == [
        "steam",
        "rawg",
        "wikidata",
        "hltb",
    ]
    assert [s.name for s in registry.match_sources(Medium.TV, http, NO_KEYS)] == [
        "tmdb_tv",
        "tvmaze",
        "wikidata",
    ]


def test_tmdb_and_wikidata_hits_sharing_an_id_merge() -> None:
    [hit] = merge_candidates([[TMDB_ARRIVAL], [WIKIDATA_ARRIVAL]], "directors")

    assert (hit.source, hit.sources) == ("tmdb_movie", ("tmdb_movie", "wikidata"))
    assert hit.polish_title == "Nowy początek"
    # The earliest year, then the most precise date; a tie keeps the leading SOURCE's.
    assert hit.year == 2016 and hit.release_date == date(2016, 11, 10)
    assert hit.creators == ("Denis Villeneuve",)
    assert hit.external_ids["imdb"] == "tt2543164"


def test_creators_are_empty_without_a_key() -> None:
    [hit] = merge_candidates([[TMDB_ARRIVAL]])
    assert hit.creators == ()


def test_cli_meta_search_film_uses_the_film_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[Medium] = []

    class Disabled:
        name = "tmdb_movie"
        disabled_reason = "no TMDB key"

    def fake_all_sources(medium: Medium, *_: Any) -> list[Any]:
        asked.append(medium)
        return [Disabled()]

    monkeypatch.setenv("MEDIARY_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli, "all_sources", fake_all_sources)
    cli.main(["meta", "search", "film", "Arrival"])

    assert asked == [Medium.FILM]
    assert "== tmdb_movie\n  disabled: no TMDB key" in capsys.readouterr().out


def test_cli_offers_only_media_with_sources() -> None:
    assert cli.MEDIA_WITH_SOURCES == ["game", "book", "film", "tv", "album"]
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["enrich", "comic"])
