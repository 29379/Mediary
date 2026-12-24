import json
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from mediary import __version__
from mediary.db import utcnow
from mediary.metadata.http import (
    HttpClient,
    JsonCache,
    SourcesSettings,
    create_http_client,
    load_sources_settings,
    retry_after_seconds,
)


class FakeTime:
    """A clock that only moves when the client sleeps."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_settings(**hosts: dict[str, float]) -> SourcesSettings:
    base = load_sources_settings().model_dump()
    base["default"] = {"rate": 100.0, "burst": 100, "cache_days": 0}
    base["hosts"] = {host.replace("_", "."): limits for host, limits in hosts.items()}
    return SourcesSettings.model_validate(base)


class Recorder:
    """A MockTransport handler that replays queued responses and records requests."""

    def __init__(self, *responses: httpx.Response) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.responses:
            return self.responses.pop(0)
        return httpx.Response(200, json={"ok": True})


def make_client(
    tmp_path: Path, recorder: Recorder, time: FakeTime, settings: SourcesSettings | None = None
) -> HttpClient:
    return HttpClient(
        settings or make_settings(),
        tmp_path / "cache",
        transport=httpx.MockTransport(recorder),
        clock=time.clock,
        sleep=time.sleep,
    )


def test_requests_identify_mediary(tmp_path: Path) -> None:
    recorder = Recorder()
    with make_client(tmp_path, recorder, FakeTime()) as client:
        client.get("https://example.org/x")

    agent = recorder.requests[0].headers["User-Agent"]
    assert agent == f"Mediary/{__version__} (+https://github.com/29379/Mediary)"


def test_limiter_spaces_requests_per_host(tmp_path: Path) -> None:
    time = FakeTime()
    settings = make_settings(slow_example_org={"rate": 0.5, "burst": 1})
    with make_client(tmp_path, Recorder(), time, settings) as client:
        for _ in range(3):
            client.get("https://slow.example.org/x")
        client.get("https://fast.example.org/x")  # another host has its own bucket

    assert time.sleeps == [pytest.approx(2.0), pytest.approx(2.0)]


def test_limiter_allows_a_burst_then_refills(tmp_path: Path) -> None:
    time = FakeTime()
    settings = make_settings(api_example_org={"rate": 1.0, "burst": 2})
    with make_client(tmp_path, Recorder(), time, settings) as client:
        client.get("https://api.example.org/a")
        client.get("https://api.example.org/b")
        client.get("https://api.example.org/c")
        time.now += 10  # idle time refills the bucket, up to the burst
        client.get("https://api.example.org/d")
        client.get("https://api.example.org/e")

    assert time.sleeps == [pytest.approx(1.0)]


def test_retry_honours_retry_after(tmp_path: Path) -> None:
    time = FakeTime()
    recorder = Recorder(httpx.Response(429, headers={"Retry-After": "7"}))
    with make_client(tmp_path, recorder, time) as client:
        response = client.get("https://example.org/x")

    assert response.status_code == 200
    assert len(recorder.requests) == 2
    assert 7.0 in time.sleeps


def test_retry_backs_off_then_gives_up(tmp_path: Path) -> None:
    time = FakeTime()
    recorder = Recorder(*(httpx.Response(503) for _ in range(4)))
    with make_client(tmp_path, recorder, time) as client, pytest.raises(httpx.HTTPStatusError):
        client.get("https://example.org/x")

    assert len(recorder.requests) == 4  # 1 + max_retries
    backoffs = [s for s in time.sleeps if s >= 1]
    assert backoffs == [2.0, 4.0, 8.0]


@pytest.mark.parametrize("status", [502, 504])
def test_gateway_errors_are_retried(tmp_path: Path, status: int) -> None:
    # K.21: MusicBrainz answers 504 when overloaded; it is retried like 503.
    recorder = Recorder(httpx.Response(status))
    with make_client(tmp_path, recorder, FakeTime()) as client:
        response = client.get("https://example.org/x")

    assert response.status_code == 200
    assert len(recorder.requests) == 2


def test_other_errors_are_not_retried(tmp_path: Path) -> None:
    recorder = Recorder(httpx.Response(404))
    client = make_client(tmp_path, recorder, FakeTime())
    with client, pytest.raises(httpx.HTTPStatusError):
        client.get("https://example.org/x")

    assert len(recorder.requests) == 1


def test_retry_after_parses_http_dates() -> None:
    now = utcnow().replace(microsecond=0)
    when = (now + timedelta(seconds=30)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    response = httpx.Response(429, headers={"Retry-After": when})

    assert retry_after_seconds(response, now) == 30.0
    assert retry_after_seconds(httpx.Response(429, headers={"Retry-After": "soon"}), now) is None
    assert retry_after_seconds(httpx.Response(429), now) is None


def test_json_cache_hit_makes_no_request(tmp_path: Path) -> None:
    recorder = Recorder(httpx.Response(200, json={"name": "Elden Ring"}))
    with make_client(tmp_path, recorder, FakeTime()) as client:
        first = client.get_json("https://example.org/app", {"id": 1, "key": "SECRET"})
        second = client.get_json("https://example.org/app", {"key": "OTHER", "id": 1})

    assert len(recorder.requests) == 1
    assert (first.from_cache, second.from_cache) == (False, True)
    assert second.data == {"name": "Elden Ring"}
    assert second.fetched_at == first.fetched_at
    files = list((tmp_path / "cache" / "example.org").glob("*.json"))
    assert len(files) == 1
    assert "SECRET" not in files[0].read_text("utf-8")
    assert json.loads(files[0].read_text("utf-8"))["fetched_at"]


def test_refresh_bypasses_the_cache(tmp_path: Path) -> None:
    recorder = Recorder(httpx.Response(200, json=[1]), httpx.Response(200, json=[2]))
    with make_client(tmp_path, recorder, FakeTime()) as client:
        client.get_json("https://example.org/x")
        refreshed = client.get_json("https://example.org/x", refresh=True)
        cached = client.get_json("https://example.org/x")

    assert refreshed.data == [2]
    assert cached.data == [2]
    assert len(recorder.requests) == 2


def test_expired_cache_is_refetched(tmp_path: Path) -> None:
    settings = make_settings(tmdb_example_org={"rate": 100.0, "burst": 100, "cache_days": 180})
    url = "https://tmdb.example.org/movie/1"
    stale = utcnow() - timedelta(days=181)
    JsonCache(tmp_path / "cache").write(httpx.URL(url), {"old": True}, stale)
    recorder = Recorder(httpx.Response(200, json={"old": False}))
    with make_client(tmp_path, recorder, FakeTime(), settings) as client:
        result = client.get_json(url)

    assert result.data == {"old": False}
    assert len(recorder.requests) == 1


def test_default_sources_config_loads(tmp_path: Path) -> None:
    settings = load_sources_settings()

    assert settings.for_host("store.steampowered.com").rate == pytest.approx(0.66)
    assert settings.for_host("api.themoviedb.org").cache_days == 180
    assert settings.for_host("unknown.example.org") == settings.default
    with create_http_client(tmp_path, transport=httpx.MockTransport(Recorder())) as client:
        client.get_json("https://example.org/x")
    assert (tmp_path / "cache" / "example.org").is_dir()
