from collections.abc import Callable
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from mediary.library.enums import DatePrecision
from mediary.metadata.hltb import HltbClient, default_backend
from mediary.metadata.http import HttpClient, load_sources_settings, user_agent


class FakeBackend:
    """Stands in for `howlongtobeatpy.HowLongToBeat`, replaying recorded entries."""

    def __init__(self, entries: list[Any] | None = None, error: Exception | None = None) -> None:
        self.entries = entries
        self.error = error
        self.calls: list[object] = []

    def search(self, game_name: str) -> list[Any] | None:
        self.calls.append(game_name)
        if self.error:
            raise self.error
        return self.entries

    def search_from_id(self, game_id: int) -> Any:
        self.calls.append(game_id)
        found = [e for e in self.entries or [] if e.game_id == game_id]
        return found[0] if found else None


@pytest.fixture
def entries(fixture_json: Callable[[str], Any]) -> list[Any]:
    return [SimpleNamespace(**row) for row in fixture_json("hltb/search_outer_wilds.json")]


def test_search_returns_candidates_with_length(http: HttpClient, entries: list[Any]) -> None:
    found = HltbClient(http, backend=FakeBackend(entries)).search("Outer Wilds")

    assert [c.title for c in found] == [
        "Outer Wilds",
        "Outer Wilds: Echoes of the Eye",
        "Outer Wilds Text Adventure",  # the recorded leading zero-width space is gone
    ]
    game = found[0]
    assert (game.source, game.source_id, game.length_hours) == ("hltb", "57527", 17.1)
    assert (game.release_date, game.release_precision) == (date(2019, 1, 1), DatePrecision.YEAR)
    assert game.external_ids == {"hltb": "57527"}
    assert game.details["kind"] == "game"


def test_main_story_hours(http: HttpClient, entries: list[Any]) -> None:
    assert HltbClient(http, backend=FakeBackend(entries)).main_story_hours("Outer Wilds") == 17.1
    assert HltbClient(http, backend=FakeBackend([])).main_story_hours("Nothing") is None


def test_results_are_cached(http: HttpClient, entries: list[Any]) -> None:
    backend = FakeBackend(entries)
    HltbClient(http, backend=backend).search("Outer Wilds")
    HltbClient(http, backend=backend).search("Outer Wilds", limit=1)
    assert backend.calls == ["Outer Wilds"]


@pytest.mark.parametrize(
    "backend", [FakeBackend(error=RuntimeError("layout changed")), FakeBackend()]
)
def test_any_failure_is_none_and_not_cached(
    http: HttpClient, backend: FakeBackend, caplog: pytest.LogCaptureFixture
) -> None:
    client = HltbClient(http, backend=backend)

    assert client.search("Outer Wilds") == []
    assert client.main_story_hours("Outer Wilds") is None
    assert len(backend.calls) == 2  # the failure was retried, not cached
    assert "HLTB" in caplog.text


def test_details_by_id(http: HttpClient, entries: list[Any]) -> None:
    client = HltbClient(http, backend=FakeBackend(entries))
    found = client.details("96280")
    assert found is not None and found.title == "Outer Wilds: Echoes of the Eye"
    assert client.details("1") is None
    assert client.details("not-a-number") is None


def test_the_library_identifies_as_mediary() -> None:
    from howlongtobeatpy.HTMLRequests import HTMLRequests

    default_backend(0.4)
    assert user_agent(load_sources_settings().client.contact_url) == HTMLRequests.USER_AGENT
