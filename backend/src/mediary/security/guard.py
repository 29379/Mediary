"""The request guard (ADR-0007): one ASGI middleware in front of every route.

1. **Host allowlist** (DNS rebinding): only the loopback names and `[server] allowed_hosts`.
2. **Tailnet identity**: a request through an allowed tailnet name, or any request carrying
   `Tailscale-User-Login` (set by `tailscale serve`), must come from `[server] tailscale_login`.
3. **Cross-site writes**: an unsafe method is refused when `Sec-Fetch-Site` is `cross-site` or
   `Origin` is present and is not the request's own origin on an allowed host.
4. **Headers**: anti-framing and nosniff on every response, `no-store` on `/api` responses
   that set no caching of their own (cover and image routes keep `immutable`).

The checks are a pure function (`check_request`); the middleware only applies the verdict.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from mediary.config import Settings
from mediary.security.settings import load_security_settings

LOGIN_HEADER = "tailscale-user-login"
SECURITY_HEADERS: Mapping[str, str] = {
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
}
_DEFAULT_PORTS = {"http": 80, "https": 443}


@dataclass(frozen=True)
class GuardPolicy:
    loopback_hosts: frozenset[str]
    tailnet_hosts: frozenset[str]
    tailscale_login: str
    unsafe_methods: frozenset[str]

    @classmethod
    def from_settings(cls, settings: Settings) -> "GuardPolicy":
        request = load_security_settings().request
        return cls(
            loopback_hosts=frozenset(h.casefold() for h in request.loopback_hosts),
            tailnet_hosts=frozenset(
                h.casefold().rstrip(".") for h in settings.server.allowed_hosts
            ),
            tailscale_login=settings.server.tailscale_login.strip(),
            unsafe_methods=frozenset(m.upper() for m in request.unsafe_methods),
        )

    @property
    def allowed_hosts(self) -> frozenset[str]:
        return self.loopback_hosts | self.tailnet_hosts


@dataclass(frozen=True)
class Refusal:
    status: int
    message: str


def split_host(value: str) -> tuple[str, int | None]:
    """`host[:port]` (IPv6 in brackets) as a lower-case name and an optional port."""
    value = value.strip().casefold()
    if value.startswith("["):
        name, _, rest = value[1:].partition("]")
        port_text = rest.removeprefix(":")
    else:
        name, _, port_text = value.partition(":")
    try:
        port = int(port_text) if port_text else None
    except ValueError:
        return "", None
    return name.rstrip("."), port


def _same_origin(origin: str, host: str, port: int | None) -> bool:
    parts = urlsplit(origin)
    try:
        origin_port = parts.port
    except ValueError:
        return False
    if parts.scheme not in _DEFAULT_PORTS or parts.hostname is None:
        return False
    origin_port = origin_port or _DEFAULT_PORTS[parts.scheme]
    expected = {port} if port is not None else set(_DEFAULT_PORTS.values())
    return parts.hostname.casefold() == host and origin_port in expected


def check_request(policy: GuardPolicy, method: str, headers: Headers) -> Refusal | None:
    """None when the request may go on, else why not."""
    host, port = split_host(headers.get("host", ""))
    if host not in policy.allowed_hosts:
        return Refusal(400, "unknown host: add it to [server] allowed_hosts to use it")
    login = headers.get(LOGIN_HEADER)
    if host in policy.tailnet_hosts or login is not None:
        if not policy.tailscale_login:
            return Refusal(403, "tailnet access needs [server] tailscale_login in the config")
        if (login or "").strip().casefold() != policy.tailscale_login.casefold():
            return Refusal(403, "this Tailscale user may not use Mediary")
    if method.upper() in policy.unsafe_methods:
        if headers.get("sec-fetch-site", "").casefold() == "cross-site":
            return Refusal(403, "cross-site requests may not change anything")
        origin = headers.get("origin")
        if origin is not None and not _same_origin(origin, host, port):
            return Refusal(403, "cross-site requests may not change anything")
    return None


def response_headers(path: str, headers: MutableHeaders) -> None:
    """Add the security headers to a response about to be sent."""
    for name, value in SECURITY_HEADERS.items():
        headers.setdefault(name, value)
    if path.startswith("/api") and "cache-control" not in headers:
        headers["Cache-Control"] = "no-store"


class RequestGuard:
    def __init__(self, app: ASGIApp, policy: GuardPolicy) -> None:
        self.app = app
        self.policy = policy

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        path: str = scope.get("path", "")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                response_headers(path, MutableHeaders(scope=message))
            await send(message)

        refusal = check_request(self.policy, scope.get("method", "GET"), Headers(scope=scope))
        if refusal is not None:
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            response = PlainTextResponse(refusal.message, status_code=refusal.status)
            await response(scope, receive, send_with_headers)
            return
        await self.app(scope, receive, send_with_headers)


class ListenError(ValueError):
    """The configured listening address is refused."""


LAN_WARNING = (
    "WARNING: Mediary listens on {host}, outside this PC. Everything, Private notes included, "
    "travels the network unencrypted and without a login. Use Tailscale instead (README §4)."
)


def check_listen_host(settings: Settings) -> str | None:
    """None for a loopback `[server] host`; a warning to print when `allow_lan` permits
    another one. Raises `ListenError` when it doesn't."""
    host = settings.server.host.strip().casefold().strip("[]")
    if host in load_security_settings().request.loopback_hosts:
        return None
    if not settings.server.allow_lan:
        raise ListenError(
            f"[server] host = {settings.server.host!r} would expose Mediary to the network; "
            "use 127.0.0.1 (the phone goes through Tailscale), or set [server] allow_lan = true"
        )
    return LAN_WARNING.format(host=settings.server.host)
