"""The shared HTTP client: identifying User-Agent, per-host token buckets, retries on
429/502/503/504 (honouring Retry-After) and an on-disk JSON response cache under data/cache/.

Every body is read with a size cap and a total deadline. Errors never carry an API key: the
URL in a message is redacted and SOURCE errors are raised without their cause. Images go
through `download`, which follows redirects by hand and re-checks every hop (https only, an
allowlisted host, no private / loopback address).

Every SOURCE client gets its `HttpClient` from `create_http_client`.
"""

import hashlib
import ipaddress
import json
import socket
import threading
import time
import tomllib
from collections.abc import Callable, Collection, Mapping, Sequence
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

# Rate limited or an overloaded upstream (MusicBrainz answers 502 / 504 too, K.21).
RETRY_STATUSES = frozenset({429, 502, 503, 504})
CACHE_DIR_NAME = "cache"

type Clock = Callable[[], float]
type Sleep = Callable[[float], None]
type Params = Mapping[str, str | int | float | Sequence[str]]  # a list repeats the key
type Resolve = Callable[[str], list[str]]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ClientSettings(_Frozen):
    contact_url: str
    timeout_seconds: PositiveFloat
    max_retries: NonNegativeInt
    backoff_seconds: NonNegativeFloat
    max_retry_after_seconds: NonNegativeFloat
    secret_params: tuple[str, ...]
    max_response_bytes: PositiveInt  # a JSON (or other API) body larger than this is refused
    max_download_seconds: PositiveFloat  # a whole response, not one read
    max_redirects: NonNegativeInt  # hops `download` follows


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


class ResponseTooLargeError(httpx.HTTPError):
    """The body is over the cap, or took longer than the deadline, to arrive."""


class UnsafeUrlError(httpx.HTTPError):
    """A URL (or a redirect hop) `download` refuses to fetch."""


def redact_url(url: httpx.URL | str, secret_params: Collection[str]) -> str:
    """The URL with the values of secret query parameters replaced by `***`."""
    url = httpx.URL(url)
    if not url.params:
        return str(url)
    params: list[tuple[str, str | int | float | bool | None]] = [
        (key, "***" if key in secret_params else value) for key, value in url.params.multi_items()
    ]
    return str(url.copy_with(params=httpx.QueryParams(params)))


def resolve_addresses(host: str) -> list[str]:
    """The IP addresses `host` resolves to (the system resolver)."""
    return [str(info[4][0]) for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]


def host_allowed(host: str, allowed: Collection[str]) -> bool:
    """`host` is one of `allowed`, or under an entry written as `.example.com`."""
    host = host.casefold().rstrip(".")
    return any(
        host == entry or (entry.startswith(".") and host.endswith(entry))
        for entry in (a.casefold() for a in allowed)
    )


def _is_public(address: str) -> bool:
    try:
        return ipaddress.ip_address(address.split("%", 1)[0]).is_global
    except ValueError:
        return False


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
        resolve: Resolve | None = None,
    ) -> None:
        self._settings = settings
        self._cache = JsonCache(cache_dir)
        self._clock = clock
        self._sleep = sleep
        # Checks a host's addresses before an image download (None: not checked, e.g. with a
        # mocked transport, where no real address exists).
        self._resolve = resolve
        self._buckets: dict[str, TokenBucket] = {}
        self._buckets_lock = threading.Lock()
        self._http = httpx.Client(
            headers={"User-Agent": user_agent(settings.client.contact_url)},
            timeout=settings.client.timeout_seconds,
            follow_redirects=True,  # API calls go to fixed hosts; `download` disables this
            transport=transport,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def get(
        self, url: str, params: Params | None = None, headers: Mapping[str, str] | None = None
    ) -> httpx.Response:
        """A rate-limited GET with retries; the body is read with the size cap and deadline.
        `headers` are extra request headers (an API key belongs there, not in the URL).
        Raises httpx.HTTPStatusError (its message redacted) on a final error status."""
        request_url = httpx.URL(url, params=params)
        response = self._send(request_url, follow_redirects=True, headers=headers)
        if response.is_error:
            raise httpx.HTTPStatusError(
                f"HTTP {response.status_code} for {self.redact(request_url)}",
                request=response.request,
                response=response,
            )
        return response

    def download(
        self, url: str, allowed_hosts: Collection[str], max_bytes: int | None = None
    ) -> bytes:
        """An image (or other file) from a URL a SOURCE gave: https only, every hop on
        `allowed_hosts` and on a public address, redirects followed by hand (each re-checked),
        the body capped at `max_bytes`. Raises UnsafeUrlError, ResponseTooLargeError or
        httpx.HTTPStatusError."""
        current = httpx.URL(url)
        for _ in range(self._settings.client.max_redirects + 1):
            self._check_url(current, allowed_hosts)
            response = self._send(current, follow_redirects=False, max_bytes=max_bytes)
            if response.is_redirect:
                location = response.headers.get("Location", "")
                current = current.join(location)
                continue
            if response.is_error:
                raise httpx.HTTPStatusError(
                    f"HTTP {response.status_code} for {self.redact(current)}",
                    request=response.request,
                    response=response,
                )
            return response.content
        raise UnsafeUrlError(f"too many redirects from {self.redact(url)}")

    def redact(self, url: httpx.URL | str) -> str:
        return redact_url(url, self._settings.client.secret_params)

    def _check_url(self, url: httpx.URL, allowed_hosts: Collection[str]) -> None:
        if url.scheme != "https":
            raise UnsafeUrlError(f"not an https URL: {self.redact(url)}")
        if not host_allowed(url.host, allowed_hosts):
            raise UnsafeUrlError(f"{url.host} is not an allowed image host")
        addresses = [url.host] if _is_ip(url.host) else []
        if not addresses and self._resolve is not None:
            try:
                addresses = self._resolve(url.host)
            except OSError as error:
                raise httpx.ConnectError(f"{url.host} does not resolve") from error
        if not all(_is_public(address) for address in addresses):
            raise UnsafeUrlError(f"{url.host} points to a private or local address")

    def _send(
        self,
        url: httpx.URL,
        *,
        follow_redirects: bool,
        max_bytes: int | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        """One GET with the rate limit and retries, its body read under the caps."""
        bucket = self._bucket(url.host)
        client = self._settings.client
        for attempt in range(client.max_retries + 1):
            bucket.acquire()
            request = self._http.build_request("GET", url, headers=headers)
            response = self._http.send(request, stream=True, follow_redirects=follow_redirects)
            if response.status_code not in RETRY_STATUSES or attempt == client.max_retries:
                break
            delay = retry_after_seconds(response, utcnow())
            if delay is None:
                delay = client.backoff_seconds * 2**attempt
            response.close()
            self._sleep(min(delay, client.max_retry_after_seconds))
        self._read_capped(response, max_bytes or client.max_response_bytes)
        return response

    def _read_capped(self, response: httpx.Response, max_bytes: int) -> None:
        """Read the streamed body into `response`, refusing more than `max_bytes` or a body
        that is still arriving after `max_download_seconds`."""
        deadline = time.monotonic() + self._settings.client.max_download_seconds
        try:
            declared = int(response.headers.get("Content-Length", "0") or 0)
            if declared > max_bytes:
                raise ResponseTooLargeError(f"the response is larger than {max_bytes} bytes")
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > max_bytes:
                    raise ResponseTooLargeError(f"the response is larger than {max_bytes} bytes")
                if time.monotonic() > deadline:
                    raise ResponseTooLargeError("the response took too long to arrive")
                chunks.append(chunk)
        finally:
            response.close()
        response._content = b"".join(chunks)  # what `.content` / `.json()` read

    def get_json(
        self,
        url: str,
        params: Params | None = None,
        *,
        refresh: bool = False,
        store: bool = True,
        headers: Mapping[str, str] | None = None,
    ) -> CachedJson:
        """A GET whose JSON body is cached on disk; fresh cache hits make no request.
        `store=False`: never read or write the cache (personal data, e.g. owned games).
        `headers` are not part of the cache key."""
        if not store:
            return CachedJson(self.get(url, params, headers).json(), utcnow(), False)
        request_url = httpx.URL(url, params=params)
        return self._cached(
            self._redacted(request_url),
            lambda: self.get(url, params, headers).json(),
            refresh=refresh,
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
    store: bool = True,
    headers: Mapping[str, str] | None = None,
) -> Any:
    """`get_json` for SOURCE clients: failures become `SourceError` (a 404 becomes None when
    `missing_ok`; `refresh` skips the cache; `store=False` never caches). Messages never
    contain the URL, which may carry an API key, and the cause is not chained."""
    cached = fetch_cached(
        http,
        source,
        url,
        params,
        missing_ok=missing_ok,
        refresh=refresh,
        store=store,
        headers=headers,
    )
    return None if cached is None else cached.data


def fetch_cached(
    http: HttpClient,
    source: str,
    url: str,
    params: Params | None = None,
    *,
    missing_ok: bool = False,
    refresh: bool = False,
    store: bool = True,
    headers: Mapping[str, str] | None = None,
) -> CachedJson | None:
    """`fetch_json` that also says when the response was fetched (for SOURCES whose terms cap
    how long their data may be kept)."""
    # `from None` everywhere: an httpx error's message (and so a printed traceback) holds the
    # full request URL, API key included.
    try:
        return http.get_json(url, params, refresh=refresh, store=store, headers=headers)
    except httpx.HTTPStatusError as error:
        if missing_ok and error.response.status_code == 404:
            return None
        raise SourceError(source, f"HTTP {error.response.status_code}") from None
    except httpx.HTTPError as error:
        raise SourceError(source, type(error).__name__) from None
    except ValueError:
        raise SourceError(source, "response is not JSON") from None


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def create_http_client(
    data_dir: Path,
    *,
    transport: httpx.BaseTransport | None = None,
    clock: Clock = time.monotonic,
    sleep: Sleep = time.sleep,
) -> HttpClient:
    """The real client; image hosts' addresses are checked only on the real network (a
    mocked `transport` has none)."""
    return HttpClient(
        load_sources_settings(),
        data_dir / CACHE_DIR_NAME,
        transport=transport,
        clock=clock,
        sleep=sleep,
        resolve=resolve_addresses if transport is None else None,
    )
