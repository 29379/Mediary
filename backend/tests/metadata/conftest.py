"""Fixture-backed HTTP for the SOURCE client tests. No test reaches the network."""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from mediary.metadata.http import HttpClient, load_sources_settings

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "metadata"

type Route = Callable[[httpx.Request], httpx.Response | None]


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text("utf-8"))


class FakeSite:
    """Answers each request with the first route that returns a response; records requests.
    Unrouted requests fail the test with a 599, so nothing silently passes."""

    def __init__(self) -> None:
        self.routes: list[Route] = []
        self.requests: list[httpx.Request] = []

    def route(self, route: Route) -> None:
        self.routes.append(route)

    def json(self, match: Callable[[httpx.Request], bool], fixture: str | Any) -> None:
        body = load_fixture(fixture) if isinstance(fixture, str) else fixture
        self.route(lambda request: httpx.Response(200, json=body) if match(request) else None)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        for route in self.routes:
            response = route(request)
            if response is not None:
                return response
        return httpx.Response(599, text=f"unrouted: {request.url}")


@pytest.fixture
def fixture_json() -> Callable[[str], Any]:
    return load_fixture


@pytest.fixture
def site() -> FakeSite:
    return FakeSite()


@pytest.fixture
def http(tmp_path: Path, site: FakeSite) -> Iterator[HttpClient]:
    with HttpClient(
        load_sources_settings(),
        tmp_path / "cache",
        transport=httpx.MockTransport(site),
        clock=lambda: 0.0,
        sleep=lambda _: None,
    ) as client:
        yield client
