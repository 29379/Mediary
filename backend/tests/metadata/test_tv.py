"""TV SOURCES (stage 38): TMDB TV and TVmaze clients over fixtures (no network), the TV source
order, the TVmaze lookup by IMDb ID, and TV search answering without a TMDB key.

`tmdb/search_tv_harbour.json`, `tmdb/tv_9999101.json`, `tmdb/tv_9999102.json` are synthetic,
shaped after TMDB's v3 TV responses. `tvmaze/` was recorded on 23/12/2026 (Twin Peaks, trimmed:
TVmaze counts the 2017 revival as season 3, so 48 regular episodes)."""

import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx
import pytest

from mediary.config import ApiKeys
from mediary.imports.enrichment import Enricher, WorkSnapshot
from mediary.imports.matching import LocalWork, load_match_settings
from mediary.library.enums import DatePrecision, Medium
from mediary.metadata import registry
from mediary.metadata.http import HttpClient
from mediary.metadata.search import search_sources
from mediary.metadata.tmdb import TV_SOURCE, TmdbClient, episode_runtime
from mediary.metadata.tv import tv_match_sources
from mediary.metadata.tvmaze import TvmazeClient
from mediary.metadata.types import WorkCandidate, fetched_on_key, lookup_id
from mediary.security.ids import is_valid_id

KEY = "secret-tmdb-key"
NO_KEYS = ApiKeys(rawg="", tmdb="", steam="", discogs="")
TWIN_PEAKS = "156"


@pytest.fixture
def tv_site(site: Any) -> Any:
    site.json(lambda r: r.url.path == "/3/search/tv", "tmdb/search_tv_harbour.json")
    site.json(lambda r: r.url.path == "/3/tv/9999101", "tmdb/tv_9999101.json")
    site.json(lambda r: r.url.path == "/3/tv/9999102", "tmdb/tv_9999102.json")
    site.json(lambda r: r.url.path == "/search/shows", "tvmaze/search_twin_peaks.json")
    site.json(lambda r: r.url.path == f"/shows/{TWIN_PEAKS}", "tvmaze/show_156.json")
    site.route(
        lambda r: (
            httpx.Response(301, headers={"Location": f"/shows/{TWIN_PEAKS}"})
            if r.url.path == "/lookup/shows" and r.url.params.get("imdb") == "tt0098936"
            else None
        )
    )
    site.route(lambda r: httpx.Response(404, json={"status_code": 34}))
    return site


# --- TMDB TV -----------------------------------------------------------------------------------


def test_tmdb_tv_shares_the_client_and_names_its_source() -> None:
    assert TmdbClient(None, KEY, kind="tv").name == TV_SOURCE == "tmdb_tv"  # type: ignore[arg-type]
    assert TmdbClient(None, KEY).name == "tmdb_movie"  # type: ignore[arg-type]
    assert is_valid_id(TV_SOURCE, "9999101") and not is_valid_id(TV_SOURCE, "abc")


def test_tmdb_tv_details_give_seasons_episodes_and_length(tv_site: Any, http: HttpClient) -> None:
    show = TmdbClient(http, KEY, kind="tv").details("9999101")

    assert show is not None
    assert (show.source, show.title) == ("tmdb_tv", "Harbour Lights")
    assert show.polish_title == "Światła portu"  # from the `pl` translation's `name`
    assert show.aliases == ("Światła portu",)  # the original title
    assert (show.release_date, show.release_precision) == (date(2021, 3, 5), DatePrecision.DAY)
    assert show.length_hours == 18  # 24 episodes x 45 min = 1080 min
    assert show.details["creators"] == ["Anna Nowak", "Jan Kowalski"]
    assert (show.details["seasons"], show.details["episodes"]) == (2, 24)
    assert show.details["episode_runtime"] == 45
    assert fetched_on_key("tmdb_tv") in show.details
    assert show.external_ids == {
        "tmdb_tv": "9999101",
        "imdb": "tt9999101",
        "wikidata": "Q999999101",
    }
    assert [(c.source, c.url) for c in show.covers] == [
        ("tmdb_tv", "https://image.tmdb.org/t/p/w780/harbour.jpg"),
        ("tmdb_tv", "https://image.tmdb.org/t/p/w780/harbour-pl.jpg"),
    ]
    request = tv_site.requests[-1]
    assert request.url.params["append_to_response"] == "external_ids,translations,images"


def test_the_last_episode_runtime_stands_in(tv_site: Any, http: HttpClient) -> None:
    show = TmdbClient(http, KEY, kind="tv").details("9999102")

    assert show is not None and show.length_hours == 6 * 52 / 60
    assert episode_runtime({"episode_run_time": [], "last_episode_to_air": None}) is None
    assert episode_runtime({"episode_run_time": [40, 60, 50]}) == 50


def test_tmdb_tv_search_uses_the_first_air_date_year(tv_site: Any, http: HttpClient) -> None:
    found = TmdbClient(http, KEY, kind="tv").search("Harbour Lights", year=2021)

    assert [c.title for c in found] == ["Harbour Lights", "Harbour Lights Revisited"]
    searches = [r for r in tv_site.requests if r.url.path == "/3/search/tv"]
    assert searches[0].url.params["first_air_date_year"] == "2021"
    assert "year" not in searches[0].url.params


def test_tmdb_tv_is_disabled_without_a_key(tv_site: Any, http: HttpClient) -> None:
    client = TmdbClient(http, "", kind="tv")

    assert client.disabled_reason is not None
    assert client.search("Dark") == [] and client.details("9999101") is None
    assert tv_site.requests == []


# --- TVmaze --------------------------------------------------------------------------------------


def test_tvmaze_details_count_regular_episodes(tv_site: Any, http: HttpClient) -> None:
    show = TvmazeClient(http).details(TWIN_PEAKS)

    assert show is not None
    assert (show.title, show.release_date) == ("Twin Peaks", date(1990, 4, 8))
    assert (show.details["seasons"], show.details["episodes"]) == (3, 48)
    assert show.length_hours == pytest.approx(2975 / 60)  # the episodes' runtimes added up
    assert show.external_ids == {"tvmaze": TWIN_PEAKS, "imdb": "tt0098936"}
    [cover] = show.covers
    assert cover.source == "tvmaze" and cover.url.startswith("https://static.tvmaze.com/")
    # Episodes, crew and AKAs in one request (K.30); the recorded show has neither of the two.
    assert tv_site.requests[-1].url.params.get_list("embed[]") == ["episodes", "crew", "akas"]
    assert "creators" not in show.details and show.polish_title is None


def test_tvmaze_looks_a_show_up_by_its_imdb_id(tv_site: Any, http: HttpClient) -> None:
    client = TvmazeClient(http)

    show = client.details("tt0098936")

    assert show is not None and show.source_id == TWIN_PEAKS
    assert client.details("tt-1; DROP") is None
    assert client.details("../shows/1") is None
    assert client.lookup_imdb("tt0000001") is None  # unknown to TVmaze: a 404
    paths = [r.url.path for r in tv_site.requests]
    # The lookup's redirect is followed (/shows/156), then the show is read with its episodes.
    assert paths == [
        "/lookup/shows",
        f"/shows/{TWIN_PEAKS}",
        f"/shows/{TWIN_PEAKS}",
        "/lookup/shows",
    ]


def test_tvmaze_search_completes_each_hit(tv_site: Any, http: HttpClient) -> None:
    found = TvmazeClient(http).search("twin peaks")

    assert [(c.source, c.source_id, c.details["episodes"]) for c in found] == [
        ("tvmaze", TWIN_PEAKS, 48)
    ]


def _show(show_id: int, premiered: str, **embedded: Any) -> dict[str, Any]:
    return {"id": show_id, "name": f"Show {show_id}", "premiered": premiered, "_embedded": embedded}


def test_tvmaze_reads_creators_and_a_polish_title(site: Any, http: HttpClient) -> None:
    # K.30 (beta round): without a TMDB key, creators and the Polish title came only from Wikidata.
    crew = [
        {"type": "Executive Producer", "person": {"name": "Ann Producer"}},
        {"type": "Creator", "person": {"name": "Jan Twórca"}},
        {"type": "Creator", "person": {"name": "Jan Twórca"}},
    ]
    akas = [
        {"name": "Serial", "country": {"code": "DE"}},
        {"name": "Serial PL", "country": {"code": "PL"}},
    ]
    site.json(lambda r: r.url.path == "/shows/7", _show(7, "2001-01-01", crew=crew, akas=akas))

    show = TvmazeClient(http).details("7")

    assert show is not None
    assert (show.details["creators"], show.polish_title) == (["Jan Twórca"], "Serial PL")


def test_tvmaze_search_puts_the_wanted_year_first(site: Any, http: HttpClient) -> None:
    # K.30: TVmaze's search ignores the year, so a remake used to win over the original.
    hits = [{"show": _show(1, "2020-05-01")}, {"show": _show(2, "1999-09-01")}]
    site.json(lambda r: r.url.path == "/search/shows", hits)
    site.json(lambda r: r.url.path == "/shows/1", _show(1, "2020-05-01"))
    site.json(lambda r: r.url.path == "/shows/2", _show(2, "1999-09-01"))

    client = TvmazeClient(http)

    assert [c.source_id for c in client.search("show", year=1999)] == ["2", "1"]
    assert [c.source_id for c in client.search("show")] == ["1", "2"]


# --- the TV SOURCES -----------------------------------------------------------------------------


def test_tv_sources_in_readme_order(http: HttpClient) -> None:
    sources = tv_match_sources(http, NO_KEYS)

    assert [s.name for s in sources] == ["tmdb_tv", "tvmaze", "wikidata"]
    assert [s.name for s in sources if s.disabled_reason] == ["tmdb_tv"]
    assert Medium.TV in registry.SOURCE_MEDIA
    assert registry.length_source(Medium.TV, http) is None


def test_tv_search_answers_from_tvmaze_without_a_tmdb_key(
    tv_site: Any, http: HttpClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC2: TMDB disabled → TVmaze (and Wikidata) still answer."""
    sources = tv_match_sources(http, NO_KEYS)
    wikidata = sources[2]
    monkeypatch.setattr(wikidata, "search", lambda *a, **k: [])

    result = search_sources(sources, "twin peaks", 5, "creators")

    assert [(hit.title, hit.year) for hit in result.hits] == [("Twin Peaks", 1990)]
    assert any("tmdb_tv skipped" in warning for warning in result.warnings)
    assert not [r for r in tv_site.requests if r.url.host == "api.themoviedb.org"]


@dataclass
class FakeSource:
    name: str
    answers: dict[str, WorkCandidate]
    lookup_by: tuple[str, ...] = ()
    disabled_reason: str | None = None
    asked: list[str] = field(default_factory=list)

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[Any]:
        return []

    def details(self, source_id: str) -> WorkCandidate | None:
        self.asked.append(source_id)
        return self.answers.get(source_id)


def test_lookup_reaches_tvmaze_through_the_imdb_id_tmdb_gives() -> None:
    tmdb = FakeSource(
        "tmdb_tv",
        {"1": WorkCandidate("tmdb_tv", "1", "Show", external_ids={"tmdb_tv": "1", "imdb": "tt1"})},
    )
    tvmaze = FakeSource(
        "tvmaze",
        {"tt1": WorkCandidate("tvmaze", "7", "Show", external_ids={"tvmaze": "7", "imdb": "tt1"})},
        lookup_by=("imdb",),
    )
    assert lookup_id(tvmaze, {"imdb": "tt1"}) == "tt1"
    assert lookup_id(tvmaze, {"tvmaze": "7", "imdb": "tt1"}) == "7"
    assert lookup_id(tmdb, {"imdb": "tt1"}) is None

    work = WorkSnapshot(
        id=uuid.uuid4(),
        local=LocalWork("Show", None, None, {"tmdb_tv": "1"}),
        release_date=None,
        release_precision=DatePrecision.UNKNOWN,
        length=None,
        medium=Medium.TV,
    )
    outcome = Enricher([tmdb, tvmaze], None, load_match_settings(), {}).lookup(work)

    assert (tmdb.asked, tvmaze.asked) == (["1"], ["tt1"])
    assert {c.source for c in outcome.accepted} == {"tmdb_tv", "tvmaze"}
