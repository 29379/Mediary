"""TMDB client for movies and TV shows: search + details (key from data/config.local.toml).
Without a key the client is disabled and sends nothing. TMDB's terms ask for an attribution
notice wherever its data is shown and for cached data to be at most 6 months old (sources.toml
keeps responses 180 days; the entry page refreshes older WORK data, `mediary.imports.refresh`).

The SOURCE names are `tmdb_movie` and `tmdb_tv`, the names Wikidata (P4947 / P4983), the link
templates and the credit use too. One details request per film carries the credits (directors),
the cross-IDs (IMDb, Wikidata), the translations (the Polish title) and the posters; a show's
carries its creators, seasons, episodes and episode runtime (LENGTH = episodes x runtime).
"""

import statistics
from typing import Any, Literal

from mediary.metadata.dates import parse_iso
from mediary.metadata.http import HttpClient, Params, fetch_cached, fetch_json
from mediary.metadata.settings import TmdbSettings, load_metadata_settings
from mediary.metadata.types import CoverCandidate, WorkCandidate, fetched_on_key

SOURCE = "tmdb_movie"
TV_SOURCE = "tmdb_tv"
type Kind = Literal["movie", "tv"]
NO_KEY = "no TMDB key in data/config.local.toml ([keys] tmdb)"
APPENDED = {
    "movie": "credits,external_ids,translations,images",
    "tv": "external_ids,translations,images",
}
YEAR_PARAM = {"movie": "year", "tv": "first_air_date_year"}
DIRECTOR = "Director"


class TmdbClient:
    """`kind` "movie" (SOURCE `tmdb_movie`) or "tv" (SOURCE `tmdb_tv`)."""

    def __init__(
        self,
        http: HttpClient,
        key: str,
        settings: TmdbSettings | None = None,
        *,
        kind: Kind = "movie",
    ) -> None:
        self._http = http
        self._key = key.strip()
        self._settings = settings or load_metadata_settings().tmdb
        self.kind: Kind = kind
        self.name = SOURCE if kind == "movie" else TV_SOURCE

    @property
    def disabled_reason(self) -> str | None:
        return None if self._key else NO_KEY

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        """Search hits, each completed with its details (one request per hit, cached). With a
        `year`, the hits released that year come first, then the title-only ones: a film known
        here by another title (Letterboxd's English name of a Polish film) is often past the
        first few title-only hits (round 4, S27.6)."""
        if not self._key:
            return []
        ids = self._search_ids(query, year) if year is not None else []
        ids += [movie_id for movie_id in self._search_ids(query, None) if movie_id not in ids]
        candidates = (self.details(movie_id) for movie_id in ids[:limit])
        return [candidate for candidate in candidates if candidate is not None]

    def _search_ids(self, query: str, year: int | None) -> list[str]:
        # `year`: any release that year, in any country (not only the primary one).
        year_param: Params = {} if year is None else {YEAR_PARAM[self.kind]: year}
        params: Params = {
            "api_key": self._key,
            "query": query,
            "language": self._settings.language,
            "include_adult": "false",
            **year_param,
        }
        url = f"{self._settings.base_url}/search/{self.kind}"
        data = fetch_json(self._http, self.name, url, params)
        return [str(movie["id"]) for movie in (data or {}).get("results", []) if "id" in movie]

    def details(self, source_id: str) -> WorkCandidate | None:
        if not self._key or not source_id.isdigit():
            return None
        settings = self._settings
        params: Params = {
            "api_key": self._key,
            "language": settings.language,
            "append_to_response": APPENDED[self.kind],
            "include_image_language": ",".join(settings.image_languages),
        }
        url = f"{settings.base_url}/{self.kind}/{source_id}"
        cached = fetch_cached(self._http, self.name, url, params, missing_ok=True)
        if cached is None or not cached.data:
            return None
        parse = parse_movie if self.kind == "movie" else parse_show
        return parse(cached.data, settings, cached.fetched_at.date().isoformat())


def parse_movie(
    movie: dict[str, Any], settings: TmdbSettings, fetched_on: str | None = None
) -> WorkCandidate:
    """A details payload (with the appended credits, IDs, translations, images) → a candidate."""
    movie_id = str(movie["id"])
    released, precision = parse_iso(movie.get("release_date"))
    title = (movie.get("title") or "").strip()
    original = (movie.get("original_title") or "").strip()
    polish = _polish_title(movie, settings)
    runtime = movie.get("runtime") or None  # minutes; TMDB gives 0 when unknown
    details: dict[str, Any] = {
        "directors": _directors(movie),
        "genres": [genre["name"] for genre in movie.get("genres") or []],
        "description": _overview(movie),
        "runtime": runtime,
        "original_language": movie.get("original_language"),
    }
    if fetched_on is not None:
        details[fetched_on_key(SOURCE)] = fetched_on
    return WorkCandidate(
        source=SOURCE,
        source_id=movie_id,
        title=title or original,
        polish_title=polish if polish and polish != title else None,
        aliases=(original,) if original and original != title else (),
        release_date=released,
        release_precision=precision,
        external_ids=_external_ids(movie_id, movie),
        length_hours=runtime / 60 if runtime else None,
        covers=_posters(movie, settings),
        details=details,
    )


def parse_show(
    show: dict[str, Any], settings: TmdbSettings, fetched_on: str | None = None
) -> WorkCandidate:
    """A TV details payload (with the appended IDs, translations, images) → a candidate.
    LENGTH = episodes x episode runtime, in hours here (minutes on the WORK)."""
    show_id = str(show["id"])
    released, precision = parse_iso(show.get("first_air_date"))
    title = (show.get("name") or "").strip()
    original = (show.get("original_name") or "").strip()
    polish = _polish_title(show, settings, field="name")
    episodes = _count(show.get("number_of_episodes"))
    runtime = episode_runtime(show)
    details: dict[str, Any] = {
        "creators": list(
            dict.fromkeys(p["name"] for p in show.get("created_by") or [] if p.get("name"))
        ),
        "genres": [genre["name"] for genre in show.get("genres") or []],
        "description": _overview(show),
        "seasons": _count(show.get("number_of_seasons")),
        "episodes": episodes,
        "episode_runtime": runtime,
        "original_language": show.get("original_language"),
    }
    if fetched_on is not None:
        details[fetched_on_key(TV_SOURCE)] = fetched_on
    minutes = episodes * runtime if episodes and runtime else None
    return WorkCandidate(
        source=TV_SOURCE,
        source_id=show_id,
        title=title or original,
        polish_title=polish if polish and polish != title else None,
        aliases=(original,) if original and original != title else (),
        release_date=released,
        release_precision=precision,
        external_ids=_external_ids(show_id, show, TV_SOURCE),
        length_hours=minutes / 60 if minutes else None,
        covers=_posters(show, settings, TV_SOURCE),
        details=details,
    )


def episode_runtime(show: dict[str, Any]) -> float | None:
    """Minutes per episode: the median of `episode_run_time` (often empty since 2023), else the
    last aired episode's runtime."""
    listed = [m for m in show.get("episode_run_time") or [] if isinstance(m, int | float) and m > 0]
    if listed:
        return float(statistics.median(listed))
    last = (show.get("last_episode_to_air") or {}).get("runtime")
    return float(last) if isinstance(last, int | float) and last > 0 else None


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _external_ids(movie_id: str, movie: dict[str, Any], source: str = SOURCE) -> dict[str, str]:
    ids = {source: movie_id}
    extra = movie.get("external_ids") or {}
    imdb = extra.get("imdb_id") or movie.get("imdb_id")
    if imdb:
        ids["imdb"] = str(imdb)
    if extra.get("wikidata_id"):
        ids["wikidata"] = str(extra["wikidata_id"])
    return ids


def _directors(movie: dict[str, Any]) -> list[str]:
    crew = (movie.get("credits") or {}).get("crew") or []
    names = [person["name"] for person in crew if person.get("job") == DIRECTOR]
    return list(dict.fromkeys(names))


def _polish_title(
    movie: dict[str, Any], settings: TmdbSettings, field: str = "title"
) -> str | None:
    translations = (movie.get("translations") or {}).get("translations") or []
    polish = [t for t in translations if t.get("iso_639_1") == settings.polish_language]
    # Poland's own translation first, then any other Polish one.
    polish.sort(key=lambda t: t.get("iso_3166_1") != settings.polish_language.upper())
    for translation in polish:
        title = ((translation.get("data") or {}).get(field) or "").strip()
        if title:
            return title
    return None


def _posters(
    movie: dict[str, Any], settings: TmdbSettings, source: str = SOURCE
) -> tuple[CoverCandidate, ...]:
    """The main poster first, then other posters, up to `max_posters`. Sizes are left out:
    TMDB scales every poster to `poster_size`."""
    base = f"{settings.image_url}{settings.poster_size}"
    paths = [movie.get("poster_path")] + [
        poster.get("file_path") for poster in (movie.get("images") or {}).get("posters") or []
    ]
    unique = [path for path in dict.fromkeys(paths) if path]
    return tuple(
        CoverCandidate(f"{base}{path}", source, "poster") for path in unique[: settings.max_posters]
    )


def _overview(payload: dict[str, Any]) -> str | None:
    """TMDB's plot overview (English), or None when it has none."""
    value = payload.get("overview")
    return value.strip() or None if isinstance(value, str) else None
