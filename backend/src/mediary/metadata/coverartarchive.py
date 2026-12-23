"""Cover Art Archive (no key): the front image of a MusicBrainz release group.

CAA has no IDs of its own: it is looked up by the WORK's `musicbrainz_release_group` ID (its
`id_source`), so it is a cover-only SOURCE (`registry.MediumSources.covers`): never searched or
matched against. The candidate URL is built without a request; `front-<size>` redirects to the
image on archive.org (both hosts are in covers.toml), and a release group without art answers
404, which the cover pipeline turns into a warning and the next candidate.
"""

from mediary.metadata.settings import CoverArtArchiveSettings, load_metadata_settings
from mediary.metadata.types import CoverCandidate, WorkCandidate
from mediary.security.ids import is_valid_id

SOURCE = "coverartarchive"
ID_SOURCE = "musicbrainz_release_group"


def front_url(settings: CoverArtArchiveSettings, release_group: str, size: str) -> str:
    return f"{settings.base_url}/release-group/{release_group}/front-{size}"


def front_thumbnail(
    release_group: str, settings: CoverArtArchiveSettings | None = None
) -> CoverCandidate:
    """The small front image a MusicBrainz search hit shows (display only, not a cover)."""
    settings = settings or load_metadata_settings().coverartarchive
    url = front_url(settings, release_group, settings.thumbnail_size)
    return CoverCandidate(url, SOURCE, "thumbnail")


class CoverArtArchiveClient:
    name = SOURCE
    id_source = ID_SOURCE  # the WORK's external ID it reads (gather_candidates)

    def __init__(self, settings: CoverArtArchiveSettings | None = None) -> None:
        self._settings = settings or load_metadata_settings().coverartarchive

    @property
    def disabled_reason(self) -> str | None:
        return None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        return []  # CAA can't be searched: its covers hang off MusicBrainz IDs

    def details(self, source_id: str) -> WorkCandidate | None:
        """The release group's front cover as the one candidate; no request is made."""
        if not is_valid_id(ID_SOURCE, source_id):
            return None
        url = front_url(self._settings, source_id, self._settings.cover_size)
        return WorkCandidate(
            source=SOURCE,
            source_id=source_id,
            title="",
            external_ids={ID_SOURCE: source_id},
            covers=(CoverCandidate(url, SOURCE, "front"),),
        )
