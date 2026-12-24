"""MusicBrainz release-group client (no key; 1 req/s in sources.toml). An album WORK is a
release group: every edition (CD, vinyl, deluxe, regional) is one of its releases.

The SOURCE name is `musicbrainz_release_group`, the name Wikidata (P436), the link template
and the ID pattern use too. A search is one request; `details` takes two: the release group
(artist credit, first release date, type, genres, the Wikidata link) and a browse of its
official releases with their tracks, from which the track count and runtime are read.

Artists are stored two ways (stage 35 matches on artist + title): `artists`, the credited
artists' MusicBrainz names in credit order (the library's Creator column), and
`artist_credit`, the credit as printed ("Simon & Garfunkel", "Jay-Z feat. Rihanna").
"""

from collections import Counter
from typing import Any

from mediary.metadata.coverartarchive import front_thumbnail
from mediary.metadata.dates import parse_iso
from mediary.metadata.http import HttpClient, Params, fetch_json
from mediary.metadata.settings import MusicBrainzSettings, load_metadata_settings
from mediary.metadata.types import WorkCandidate
from mediary.security.ids import is_valid_id

SOURCE = "musicbrainz_release_group"
LOOKUP_INCLUDES = "artist-credits+url-rels+genres"
RELEASE_INCLUDES = "media+recordings"
WIKIDATA_RELATION = "wikidata"
WIKIDATA_PREFIX = "https://www.wikidata.org/wiki/"


class MusicBrainzClient:
    name = SOURCE
    creator_in_query = True  # "artist title" (`takes_creator`)

    def __init__(self, http: HttpClient, settings: MusicBrainzSettings | None = None) -> None:
        self._http = http
        self._settings = settings or load_metadata_settings().musicbrainz

    @property
    def disabled_reason(self) -> str | None:
        return None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        """Release groups matching `query`, plain text in which artist and title words both
        count (MusicBrainz's "indexed search", `dismax`: without it the words are matched
        against the title only, so "Jay-Z 4:44" found titles naming Jay-Z, beta round). One
        request; singles (`excluded_primary_types`) are dropped, so twice `limit` is asked
        for; the hits carry no track count or runtime (`details` has them)."""
        if not query.strip():
            return []
        params: Params = {"query": query, "dismax": "true", "limit": limit * 2, "fmt": "json"}
        data = fetch_json(self._http, SOURCE, f"{self._settings.base_url}/release-group", params)
        groups = (data or {}).get("release-groups") or []
        excluded = {kind.casefold() for kind in self._settings.excluded_primary_types}
        kept = [
            group
            for group in groups
            if "id" in group and str(group.get("primary-type") or "").casefold() not in excluded
        ]
        return [parse_release_group(group, self._settings) for group in kept[:limit]]

    def details(self, source_id: str) -> WorkCandidate | None:
        if not is_valid_id(SOURCE, source_id):
            return None
        base = self._settings.base_url
        lookup: Params = {"inc": LOOKUP_INCLUDES, "fmt": "json"}
        group = fetch_json(
            self._http, SOURCE, f"{base}/release-group/{source_id}", lookup, missing_ok=True
        )
        if not group:
            return None
        browse: Params = {
            "release-group": source_id,
            "status": self._settings.release_status,
            "inc": RELEASE_INCLUDES,
            "limit": self._settings.max_releases,
            "fmt": "json",
        }
        data = fetch_json(self._http, SOURCE, f"{base}/release", browse, missing_ok=True)
        releases = (data or {}).get("releases") or []
        return parse_release_group(group, self._settings, releases)


def parse_release_group(
    group: dict[str, Any],
    settings: MusicBrainzSettings,
    releases: list[dict[str, Any]] | None = None,
) -> WorkCandidate:
    """A search hit or a looked-up release group (+ its releases) → a candidate."""
    group_id = str(group["id"])
    released, precision = parse_iso(group.get("first-release-date"))
    credit = group.get("artist-credit") or []
    details: dict[str, Any] = {
        "artists": artist_names(credit),
        "artist_credit": artist_credit(credit),
        "kind": group.get("primary-type"),
        "secondary_types": list(group.get("secondary-types") or []),
        "genres": _genres(group, settings.max_genres),
    }
    length_hours = None
    if releases is not None:
        tracks, runtime = representative_tracks(releases)
        details["tracks"] = tracks
        details["runtime"] = runtime
        length_hours = runtime / 60 if runtime else None
    return WorkCandidate(
        source=SOURCE,
        source_id=group_id,
        title=(group.get("title") or "").strip(),
        release_date=released,
        release_precision=precision,
        external_ids=_external_ids(group_id, group),
        length_hours=length_hours,
        covers=(front_thumbnail(group_id),),
        details=details,
    )


def artist_names(credit: list[dict[str, Any]]) -> list[str]:
    """The credited artists' own names (not the credited spelling), in credit order."""
    names = [((part.get("artist") or {}).get("name") or part.get("name") or "") for part in credit]
    return list(dict.fromkeys(name.strip() for name in names if name.strip()))


def artist_credit(credit: list[dict[str, Any]]) -> str:
    """The credit as printed: each credited name followed by its join phrase."""
    return "".join(f"{part.get('name') or ''}{part.get('joinphrase') or ''}" for part in credit)


def representative_tracks(releases: list[dict[str, Any]]) -> tuple[int | None, int | None]:
    """(track count, runtime in whole minutes) of the release group's usual edition: the most
    common track count among the releases (bonus-track and deluxe editions are the rarer
    ones), then the earliest release with that count whose every track has a length."""
    counted = [(release, _track_lengths(release)) for release in releases]
    counted = [(release, lengths) for release, lengths in counted if lengths]
    if not counted:
        return None, None
    common = Counter(len(lengths) for _, lengths in counted).most_common()
    tracks = max(common, key=lambda pair: (pair[1], -pair[0]))[0]
    same = sorted(
        (item for item in counted if len(item[1]) == tracks),
        key=lambda item: (not item[0].get("date"), item[0].get("date") or ""),
    )
    timed = next((lengths for _, lengths in same if None not in lengths), None)
    if timed is None:
        return tracks, None
    milliseconds = sum(length for length in timed if length is not None)
    return tracks, round(milliseconds / 60000) or None


def _track_lengths(release: dict[str, Any]) -> list[int | None]:
    return [
        track.get("length")
        for medium in release.get("media") or []
        for track in medium.get("tracks") or []
    ]


def _genres(group: dict[str, Any], limit: int) -> list[str]:
    """The release group's own genres (not its artists'), most voted first."""
    genres = sorted(group.get("genres") or [], key=lambda genre: -int(genre.get("count") or 0))
    return [str(genre["name"]) for genre in genres if genre.get("name")][:limit]


def _external_ids(group_id: str, group: dict[str, Any]) -> dict[str, str]:
    ids = {SOURCE: group_id}
    for relation in group.get("relations") or []:
        resource = str((relation.get("url") or {}).get("resource") or "")
        if relation.get("type") == WIKIDATA_RELATION and resource.startswith(WIKIDATA_PREFIX):
            ids["wikidata"] = resource.removeprefix(WIKIDATA_PREFIX)
    return ids
