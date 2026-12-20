"""Secrets out of logs: errors and printed tracebacks never show an API key (ADR-0007)."""

import traceback
from pathlib import Path
from typing import Any

import httpx
import pytest

from mediary.metadata.hltb import HltbClient
from mediary.metadata.http import HttpClient, load_sources_settings, redact_url
from mediary.metadata.steam_owned import SteamOwnedClient
from mediary.metadata.types import SourceError

KEY = "SECRETKEY123"
STEAM_ID = "12345678901234567"


def test_a_forced_steam_failure_prints_no_key(http: HttpClient, site: Any) -> None:
    site.route(lambda request: httpx.Response(500))

    with pytest.raises(SourceError) as error:
        SteamOwnedClient(http, KEY, STEAM_ID).owned_games()
    printed = "".join(traceback.format_exception(error.value))

    assert "HTTP 500" in printed
    assert KEY not in printed
    assert STEAM_ID not in printed


def test_a_raw_http_error_names_the_url_redacted(http: HttpClient, site: Any) -> None:
    site.route(lambda request: httpx.Response(403))

    with pytest.raises(httpx.HTTPStatusError) as error:
        http.get("https://api.rawg.io/api/games/x", {"key": KEY, "page": 1})

    assert KEY not in str(error.value)
    assert "key=%2A%2A%2A" in str(error.value) or "key=***" in str(error.value)


def test_redact_url() -> None:
    url = "https://api.example/x?api_key=abc&q=outer&token=t"

    assert redact_url(url, ["api_key", "token"]) == (
        "https://api.example/x?api_key=%2A%2A%2A&q=outer&token=%2A%2A%2A"
    )
    assert redact_url("https://api.example/x", ["key"]) == "https://api.example/x"


def test_json_bodies_are_capped(tmp_path: Path) -> None:
    settings = load_sources_settings()
    small = settings.model_copy(
        update={"client": settings.client.model_copy(update={"max_response_bytes": 100})}
    )
    body = httpx.Response(200, json={"text": "x" * 500})
    with (
        HttpClient(
            small, tmp_path, transport=httpx.MockTransport(lambda _: body), sleep=lambda _: None
        ) as http,
        pytest.raises(httpx.HTTPError, match="larger than 100 bytes"),
    ):
        http.get("https://api.example.test/big")


def test_hltb_takes_three_tokens_per_lookup(http: HttpClient) -> None:
    taken: list[str] = []
    http.throttle = taken.append  # type: ignore[method-assign]

    class Backend:
        def search(self, game_name: str) -> list[Any]:
            return []

        def search_from_id(self, game_id: int) -> Any:
            return None

    HltbClient(http, backend=Backend()).search("Outer Wilds")

    assert taken == ["howlongtobeat.com"] * 3
