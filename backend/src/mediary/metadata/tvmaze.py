"""TVmaze client (no key; 20 calls / 10 s, sources.toml; images may be cached indefinitely,
README §7). The TV SOURCE that answers when TMDB has no key or no hit.

The SOURCE name is `tvmaze` (the external ID, Wikidata P8600, the link template). `search` is
one `/search/shows` request (hits premiered in the wanted year first: the search takes no year,
K.30), each hit completed with its details (cached); `details` reads the show with its
episodes, crew and AKAs embedded in the same request (`/shows/<id>?embed[]=episodes&...`): the
crew's "Creator"s become `creators`, a Polish AKA the Polish title (K.30, beta round; TVmaze
has one only for some shows); seasons and episodes count the
regular, numbered episodes, and LENGTH is their runtimes added up (the show's average runtime
stands in for an episode without one). A WORK without a TVmaze ID is looked up by its IMDb ID
(`lookup_by`): `/lookup/shows?imdb=` answers with a redirect to the show. Every ID is checked
against its pattern (security.toml) before a URL is built.
"""

from typing import Any

from mediary.metadata.dates import parse_iso
from mediary.metadata.http import HttpClient, fetch_json
from mediary.metadata.settings import TvmazeSettings, load_metadata_settings
from mediary.metadata.types import CoverCandidate, WorkCandidate
from mediary.security.ids import is_valid_id

EMBEDS = ("episodes", "crew", "akas")
CREATOR_ROLE = "Creator"
POLISH = "PL"

SOURCE = "tvmaze"
IMDB = "imdb"


class TvmazeClient:
    name = SOURCE
    # The other external IDs a WORK can be looked up by (`types.lookup_id`).
    lookup_by = (IMDB,)

    def __init__(self, http: HttpClient, settings: TvmazeSettings | None = None) -> None:
        self._http = http
        self._settings = settings or load_metadata_settings().tvmaze

    @property
    def disabled_reason(self) -> str | None:
        return None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        """Shows matching `query`, each with its details. TVmaze's search takes no year, so
        with `year` the shows premiered that year come first (then TVmaze's order)."""
        if not query.strip():
            return []
        data = fetch_json(
            self._http, SOURCE, f"{self._settings.base_url}/search/shows", {"q": query}
        )
        shows = [row.get("show") or {} for row in data or []]
        if year is not None:
            shows.sort(key=lambda show: str(show.get("premiered") or "")[:4] != str(year))
        ids = [str(show.get("id")) for show in shows]
        found = (self.details(show_id) for show_id in ids[: min(limit, self._settings.max_search)])
        return [candidate for candidate in found if candidate is not None]

    def details(self, source_id: str) -> WorkCandidate | None:
        """The show by its TVmaze ID, or by an IMDb ID (`tt…`) through the lookup."""
        if is_valid_id(IMDB, source_id):
            show_id = self.lookup_imdb(source_id)
            if show_id is None:
                return None
            source_id = show_id
        if not is_valid_id(SOURCE, source_id):
            return None
        data = fetch_json(
            self._http,
            SOURCE,
            f"{self._settings.base_url}/shows/{source_id}",
            {"embed[]": list(EMBEDS)},
            missing_ok=True,
        )
        return parse_show(data) if data else None

    def lookup_imdb(self, imdb: str) -> str | None:
        """The TVmaze ID of the show with this IMDb ID (None when TVmaze has none)."""
        if not is_valid_id(IMDB, imdb):
            return None
        data = fetch_json(
            self._http,
            SOURCE,
            f"{self._settings.base_url}/lookup/shows",
            {IMDB: imdb},
            missing_ok=True,
        )
        show_id = str((data or {}).get("id", ""))
        return show_id if is_valid_id(SOURCE, show_id) else None


def parse_show(show: dict[str, Any]) -> WorkCandidate:
    """A show (with `_embedded` episodes, crew and AKAs when there) → a candidate."""
    show_id = str(show["id"])
    embedded = show.get("_embedded") or {}
    released, precision = parse_iso(show.get("premiered"))
    average = _minutes(show.get("averageRuntime")) or _minutes(show.get("runtime"))
    episodes = [
        e
        for e in embedded.get("episodes") or []
        if e.get("type", "regular") == "regular" and e.get("number") is not None
    ]
    runtimes = [_minutes(e.get("runtime")) or average for e in episodes]
    minutes = sum(r for r in runtimes if r) if episodes and all(runtimes) else None
    details: dict[str, Any] = {
        "genres": list(show.get("genres") or []),
        "seasons": len({e.get("season") for e in episodes}) or None,
        "episodes": len(episodes) or None,
        "episode_runtime": average,
        "original_language": show.get("language"),
    }
    creators = _creators(embedded.get("crew") or [])
    if creators:
        details["creators"] = creators
    ids = {SOURCE: show_id}
    imdb = ((show.get("externals") or {}).get(IMDB) or "").strip()
    if imdb and is_valid_id(IMDB, imdb):
        ids[IMDB] = imdb
    image = (show.get("image") or {}).get("original")
    covers = (CoverCandidate(str(image), SOURCE, "poster"),) if image else ()
    return WorkCandidate(
        source=SOURCE,
        source_id=show_id,
        title=(show.get("name") or "").strip(),
        polish_title=_polish_aka(embedded.get("akas") or []),
        release_date=released,
        release_precision=precision,
        external_ids=ids,
        length_hours=minutes / 60 if minutes else None,
        covers=covers,
        details=details,
    )


def _minutes(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and value > 0 else None


def _creators(crew: list[dict[str, Any]]) -> list[str]:
    """The names credited as "Creator", each once, in TVmaze's order."""
    names = (
        str((member.get("person") or {}).get("name") or "").strip()
        for member in crew
        if member.get("type") == CREATOR_ROLE
    )
    return list(dict.fromkeys(name for name in names if name))


def _polish_aka(akas: list[dict[str, Any]]) -> str | None:
    """The show's Polish title (the first AKA whose country is Poland), if TVmaze has one."""
    for aka in akas:
        if ((aka.get("country") or {}).get("code") or "") == POLISH:
            name = str(aka.get("name") or "").strip()
            if name:
                return name
    return None
