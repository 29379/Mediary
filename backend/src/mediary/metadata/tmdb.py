"""TMDB movie client: search + details (key from data/config.local.toml). Without a key the
client is disabled and sends nothing. TMDB's terms ask for an attribution notice wherever its
data is shown and for cached data to be at most 6 months old (sources.toml keeps responses 180
days; the entry page refreshes older WORK data, see `mediary.imports.refresh`).

The SOURCE name is `tmdb_movie`, the name Wikidata (P4947), the link template and the credit
use too. One details request per film carries the credits (directors), the cross-IDs (IMDb,
Wikidata), the translations (the Polish title) and the posters.
"""

from typing import Any

from mediary.metadata.dates import parse_iso
from mediary.metadata.http import HttpClient, Params, fetch_cached, fetch_json
from mediary.metadata.settings import TmdbSettings, load_metadata_settings
from mediary.metadata.types import CoverCandidate, WorkCandidate, fetched_on_key

SOURCE = "tmdb_movie"
NO_KEY = "no TMDB key in data/config.local.toml ([keys] tmdb)"
APPENDED = "credits,external_ids,translations,images"
DIRECTOR = "Director"


class TmdbClient:
    name = SOURCE

    def __init__(self, http: HttpClient, key: str, settings: TmdbSettings | None = None) -> None:
        self._http = http
        self._key = key.strip()
        self._settings = settings or load_metadata_settings().tmdb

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
        year_param: Params = {} if year is None else {"year": year}
        params: Params = {
            "api_key": self._key,
            "query": query,
            "language": self._settings.language,
            "include_adult": "false",
            **year_param,
        }
        data = fetch_json(self._http, SOURCE, f"{self._settings.base_url}/search/movie", params)
        return [str(movie["id"]) for movie in (data or {}).get("results", []) if "id" in movie]

    def details(self, source_id: str) -> WorkCandidate | None:
        if not self._key or not source_id.isdigit():
            return None
        settings = self._settings
        params: Params = {
            "api_key": self._key,
            "language": settings.language,
            "append_to_response": APPENDED,
            "include_image_language": ",".join(settings.image_languages),
        }
        url = f"{settings.base_url}/movie/{source_id}"
        cached = fetch_cached(self._http, SOURCE, url, params, missing_ok=True)
        if cached is None or not cached.data:
            return None
        return parse_movie(cached.data, settings, cached.fetched_at.date().isoformat())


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


def _external_ids(movie_id: str, movie: dict[str, Any]) -> dict[str, str]:
    ids = {SOURCE: movie_id}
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


def _polish_title(movie: dict[str, Any], settings: TmdbSettings) -> str | None:
    translations = (movie.get("translations") or {}).get("translations") or []
    polish = [t for t in translations if t.get("iso_639_1") == settings.polish_language]
    # Poland's own translation first, then any other Polish one.
    polish.sort(key=lambda t: t.get("iso_3166_1") != settings.polish_language.upper())
    for translation in polish:
        title = ((translation.get("data") or {}).get("title") or "").strip()
        if title:
            return title
    return None


def _posters(movie: dict[str, Any], settings: TmdbSettings) -> tuple[CoverCandidate, ...]:
    """The main poster first, then other posters, up to `max_posters`. Sizes are left out:
    TMDB scales every poster to `poster_size`."""
    base = f"{settings.image_url}{settings.poster_size}"
    paths = [movie.get("poster_path")] + [
        poster.get("file_path") for poster in (movie.get("images") or {}).get("posters") or []
    ]
    unique = [path for path in dict.fromkeys(paths) if path]
    return tuple(
        CoverCandidate(f"{base}{path}", SOURCE, "poster") for path in unique[: settings.max_posters]
    )
