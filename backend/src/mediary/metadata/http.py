"""The shared HTTP client: identifying User-Agent, per-host token buckets, retries on
429/503 (honouring Retry-After) and an on-disk JSON response cache under data/cache/.

Every SOURCE client gets its `HttpClient` from `create_http_client`.
"""

import hashlib
import json
import threading
import time
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any, Self

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    NonNegativeFloat,
    NonNegativeInt,
    PositiveFloat,
    PositiveInt,
)

from mediary import __version__
from mediary.db import utcnow
from mediary.metadata.types import SourceError

RETRY_STATUSES = frozenset({429, 503})
CACHE_DIR_NAME = "cache"

type Clock = Callable[[], float]
type Sleep = Callable[[float], None]
type Params = Mapping[str, str | int | float]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ClientSettings(_Frozen):
    contact_url: str
    timeout_seconds: PositiveFloat
    max_retries: NonNegativeInt
    backoff_seconds: NonNegativeFloat
    max_retry_after_seconds: NonNegativeFloat
    secret_params: tuple[str, ...]


class HostSettings(_Frozen):
    rate: PositiveFloat
    burst: PositiveInt
    cache_days: NonNegativeInt = 0


class SourcesSettings(_Frozen):
    client: ClientSettings
    default: HostSettings
    hosts: dict[str, HostSettings]

    def for_host(self, host: str) -> HostSettings:
        return self.hosts.get(host, self.default)


@cache
def load_sources_settings() -> SourcesSettings:
    text = resources.files("mediary.metadata").joinpath("defaults/sources.toml").read_text("utf-8")
    return SourcesSettings.model_validate(tomllib.loads(text))


def user_agent(contact_url: str) -> str:
    return f"Mediary/{__version__} (+{contact_url})"


class TokenBucket:
    """Allows `burst` requests at once, then one every 1/`rate` seconds."""

    def __init__(self, rate: float, burst: int, clock: Clock, sleep: Sleep) -> None:
        self._rate = rate
        self._burst = float(burst)
        self._tokens = float(burst)
        self._clock = clock
        self._sleep = sleep
        self._last = clock()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            now = self._clock()
            self._tokens = min(self._burst, self._tokens + (now - self._last) * self._rate)
            self._last = now
            if self._tokens < 1.0:
                self._sleep((1.0 - self._tokens) / self._rate)
                self._tokens = 1.0
                self._last = self._clock()
            self._tokens -= 1.0


def retry_after_seconds(response: httpx.Response, now: datetime) -> float | None:
    """The Retry-After header as seconds (delta or HTTP date), or None when absent/invalid."""
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    try:
        return max(float(value), 0.0)
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max((when.replace(tzinfo=None) - now).total_seconds(), 0.0)


@dataclass(frozen=True)
class CachedJson:
    data: Any
    fetched_at: datetime
    from_cache: bool


class JsonCache:
    """One JSON file per request under <data>/cache/<host>/, keyed by the redacted URL."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def _path(self, url: httpx.URL) -> Path:
        digest = hashlib.sha256(str(url).encode("utf-8")).hexdigest()
        return self._root / url.host / f"{digest}.json"

    def read(self, url: httpx.URL) -> CachedJson | None:
        path = self._path(url)
        if not path.is_file():
            return None
        stored = json.loads(path.read_text("utf-8"))
        return CachedJson(stored["body"], datetime.fromisoformat(stored["fetched_at"]), True)

    def write(self, url: httpx.URL, data: Any, fetched_at: datetime) -> None:
        path = self._path(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {"url": str(url), "fetched_at": fetched_at.isoformat(), "body": data}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, ensure_ascii=False), "utf-8")
        tmp.replace(path)


class HttpClient:
    """Use as a context manager so the underlying connection pool is closed."""

    def __init__(
        self,
        settings: SourcesSettings,
        cache_dir: Path,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Clock = time.monotonic,
        sleep: Sleep = time.sleep,
    ) -> None:
        self._settings = settings
        self._cache = JsonCache(cache_dir)
        self._clock = clock
        self._sleep = sleep
        self._buckets: dict[str, TokenBucket] = {}
        self._buckets_lock = threading.Lock()
        self._http = httpx.Client(
            headers={"User-Agent": user_agent(settings.client.contact_url)},
            timeout=settings.client.timeout_seconds,
            follow_redirects=True,
            transport=transport,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def get(self, url: str, params: Params | None = None) -> httpx.Response:
        """A rate-limited GET with retries. Raises httpx.HTTPStatusError on a final error."""
        request_url = httpx.URL(url, params=params)
        bucket = self._bucket(request_url.host)
        client = self._settings.client
        for attempt in range(client.max_retries + 1):
            bucket.acquire()
            response = self._http.get(request_url)
            if response.status_code not in RETRY_STATUSES or attempt == client.max_retries:
                break
            delay = retry_after_seconds(response, utcnow())
            if delay is None:
                delay = client.backoff_seconds * 2**attempt
            response.close()
            self._sleep(min(delay, client.max_retry_after_seconds))
        response.raise_for_status()
        return response

    def get_json(
        self, url: str, params: Params | None = None, *, refresh: bool = False
    ) -> CachedJson:
        """A GET whose JSON body is cached on disk; fresh cache hits make no request."""
        request_url = httpx.URL(url, params=params)
        return self._cached(
            self._redacted(request_url), lambda: self.get(url, params).json(), refresh=refresh
        )

    def cached_json(
        self, cache_url: str, produce: Callable[[], Any], *, refresh: bool = False
    ) -> CachedJson:
        """Caches what `produce` returns (JSON-serialisable) under `cache_url`, for SOURCES
        reached through a third-party library instead of `get`. Call `throttle` inside it."""
        return self._cached(self._redacted(httpx.URL(cache_url)), produce, refresh=refresh)

    def throttle(self, host: str) -> None:
        """Waits for the host's rate limit, for requests that don't go through `get`."""
        self._bucket(host).acquire()

    def _cached(
        self, cache_key: httpx.URL, produce: Callable[[], Any], *, refresh: bool
    ) -> CachedJson:
        if not refresh:
            cached = self._cache.read(cache_key)
            if cached is not None and self._is_fresh(cache_key.host, cached.fetched_at):
                return cached
        data = produce()
        fetched_at = utcnow()
        self._cache.write(cache_key, data, fetched_at)
        return CachedJson(data, fetched_at, False)

    def _is_fresh(self, host: str, fetched_at: datetime) -> bool:
        days = self._settings.for_host(host).cache_days
        return days == 0 or utcnow() - fetched_at < timedelta(days=days)

    def _redacted(self, url: httpx.URL) -> httpx.URL:
        secrets = set(self._settings.client.secret_params)
        kept = [(key, value) for key, value in url.params.multi_items() if key not in secrets]
        return url.copy_with(params=httpx.QueryParams(sorted(kept)))

    def _bucket(self, host: str) -> TokenBucket:
        with self._buckets_lock:
            if host not in self._buckets:
                limits = self._settings.for_host(host)
                self._buckets[host] = TokenBucket(
                    limits.rate, limits.burst, self._clock, self._sleep
                )
            return self._buckets[host]


def fetch_json(
    http: HttpClient,
    source: str,
    url: str,
    params: Params | None = None,
    *,
    missing_ok: bool = False,
    refresh: bool = False,
) -> Any:
    """`get_json` for SOURCE clients: failures become `SourceError` (a 404 becomes None when
    `missing_ok`; `refresh` skips the cache). Messages never contain the URL, which may carry
    an API key."""
    cached = fetch_cached(http, source, url, params, missing_ok=missing_ok, refresh=refresh)
    return None if cached is None else cached.data


def fetch_cached(
    http: HttpClient,
    source: str,
    url: str,
    params: Params | None = None,
    *,
    missing_ok: bool = False,
    refresh: bool = False,
) -> CachedJson | None:
    """`fetch_json` that also says when the response was fetched (for SOURCES whose terms cap
    how long their data may be kept)."""
    try:
        return http.get_json(url, params, refresh=refresh)
    except httpx.HTTPStatusError as error:
        if missing_ok and error.response.status_code == 404:
            return None
        raise SourceError(source, f"HTTP {error.response.status_code}") from error
    except httpx.HTTPError as error:
        raise SourceError(source, type(error).__name__) from error
    except ValueError as error:
        raise SourceError(source, "response is not JSON") from error


def create_http_client(
    data_dir: Path,
    *,
    transport: httpx.BaseTransport | None = None,
    clock: Clock = time.monotonic,
    sleep: Sleep = time.sleep,
) -> HttpClient:
    return HttpClient(
        load_sources_settings(),
        data_dir / CACHE_DIR_NAME,
        transport=transport,
        clock=clock,
        sleep=sleep,
    )
