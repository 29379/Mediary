"""Per-SOURCE external-ID patterns (data in security.toml)."""

import pytest
from sqlalchemy.orm import Session, sessionmaker

from mediary.library.enums import Medium
from mediary.library.service import NewWork, create_entry
from mediary.metadata.types import WorkCandidate
from mediary.security.ids import is_valid_id, valid_ids


@pytest.mark.parametrize(
    ("source", "value"),
    [
        ("steam", "753640"),
        ("rawg", "outer-wilds"),
        ("rawg", "28"),
        ("wikidata", "Q55346576"),
        ("tmdb_movie", "329865"),
        ("hltb", "38140"),
        ("imdb", "tt2543164"),
        ("filmweb", "film/Nowy+początek-2016-722548"),
        ("musicbrainz_release_group", "1b022e01-4da6-387b-8658-8678046e4cef"),
        ("openlibrary", "OL27448W"),
        ("igdb", "outer-wilds"),
        ("somewhere_new", "abc-123"),  # the default pattern
    ],
)
def test_well_formed_ids(source: str, value: str) -> None:
    assert is_valid_id(source, value)


@pytest.mark.parametrize(
    ("source", "value"),
    [
        ("steam", "753640/../../x"),
        ("steam", "12a"),
        ("rawg", "../../users/me"),
        ("rawg", "Outer Wilds"),
        ("wikidata", "Q1; DROP"),
        ("tmdb_movie", "329865?api_key=x"),
        ("imdb", "nm0000001"),
        ("filmweb", "https://evil.example/film/x"),
        ("somewhere_new", "a/b"),
        ("steam", ""),
    ],
)
def test_malformed_ids(source: str, value: str) -> None:
    assert not is_valid_id(source, value)


def test_bad_ids_are_dropped_with_a_warning() -> None:
    warnings: list[str] = []

    kept = valid_ids({"steam": "1", "rawg": "../x"}, warnings.append)

    assert kept == {"steam": "1"}
    assert warnings == ["dropped a malformed rawg ID: '../x'"]


def test_a_source_response_never_carries_a_bad_id() -> None:
    candidate = WorkCandidate(
        "wikidata", "Q1", "Outer Wilds", external_ids={"rawg": "../../x", "steam": "753640"}
    )

    assert candidate.external_ids == {"steam": "753640"}


def test_quick_add_drops_a_bad_id(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        entry = create_entry(
            db,
            NewWork(
                medium=Medium.GAME,
                title="Outer Wilds",
                external_ids={"steam": "753640", "rawg": "a/b"},
            ),
        )
        stored = {e.source: e.value for e in entry.work.external_ids}

    assert stored == {"steam": "753640"}
