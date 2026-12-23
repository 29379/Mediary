"""The PICK PARTY guest app (ADR-0013, design tree Q6m): a second, minimal ASGI app served on
`127.0.0.1:[pick_party] guest_port` and published by Tailscale Funnel. It is the only code
reachable from the internet, so it knows nothing but `/p/{token}/...` over the in-memory store:
no database, no main API, no covers folder, no notes.

Everything from the guest is hostile input:
- a 128-bit token per party, compared in constant time; dead once the party is gone;
- the first device that loads the party's state claims the guest seat (an HttpOnly cookie);
  any other device gets 403 "party full" until the owner releases the seat;
- per-client and global token-bucket rate limits (429), a small body cap (413);
- votes and tiers validated against the party's cards and phase;
- the Host header must be the `public_url`'s host (loopback names when it is empty);
- no CORS, `Cache-Control: no-store`, a strict CSP and the main app's security headers.
"""

import json
import re
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
)
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from mediary.pick_party import service
from mediary.pick_party.rules import Tier, Vote
from mediary.pick_party.settings import GuestLimits, load_pick_party_settings
from mediary.pick_party.store import Party, PartyStore, Side, same_secret
from mediary.security.guard import SECURITY_HEADERS, split_host
from mediary.security.settings import load_security_settings

GUEST_PAGE = "guest.html"
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{22}$")
ASSET_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
GUEST_HEADERS: Mapping[str, str] = {
    **SECURITY_HEADERS,
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self'; script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; connect-src 'self'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}
NOT_BUILT = (
    "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>Pick party</title></head>"
    "<body><p>The guest page is not built yet (npm run build).</p></body></html>"
)

ItemId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{12}$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PartyVoteIn(_Strict):
    item_id: ItemId
    vote: Vote | None  # None takes the vote back (undo)


class PartyTiersIn(_Strict):
    tiers: dict[ItemId, Tier] = Field(max_length=200)
    done: bool = False


# --- rate limits -------------------------------------------------------------------------


class TokenBuckets:
    """Token buckets per key (a burst of `burst`, refilled at `rate` per second); the least
    recently seen key is forgotten past `max_keys`."""

    def __init__(
        self,
        rate: float,
        burst: int,
        max_keys: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.rate, self.burst, self.max_keys, self.clock = rate, burst, max_keys, clock
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()
        self._lock = threading.Lock()

    def take(self, key: str) -> bool:
        with self._lock:
            now = self.clock()
            tokens, stamp = self._buckets.pop(key, (float(self.burst), now))
            tokens = min(float(self.burst), tokens + (now - stamp) * self.rate)
            allowed = tokens >= 1
            self._buckets[key] = (tokens - 1 if allowed else tokens, now)
            while len(self._buckets) > self.max_keys:
                self._buckets.popitem(last=False)
            return allowed


def client_key(scope: Scope) -> str:
    """The client's address: the last `X-Forwarded-For` hop (the one Funnel's proxy added,
    which a client can't forge), else the socket's peer."""
    forwarded = Headers(scope=scope).get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[-1].strip()[:64] or "?"
    client = scope.get("client")
    return str(client[0]) if client else "?"


def guest_hosts(public_url: str) -> frozenset[str]:
    """The Host names the guest listener answers: the public URL's, else the loopback names."""
    host = urlsplit(public_url).hostname if public_url else None
    if host:
        return frozenset({host.casefold().rstrip(".")})
    return frozenset(h.casefold() for h in load_security_settings().request.loopback_hosts)


class GuestGuard:
    """Host check, rate limits, the body cap and the response headers, before any route."""

    def __init__(
        self,
        app: ASGIApp,
        hosts: frozenset[str],
        limits: GuestLimits,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self.hosts = hosts
        self.max_body = limits.max_body_bytes
        self.per_client = TokenBuckets(
            limits.client_rate, limits.client_burst, limits.max_clients, clock
        )
        self.overall = TokenBuckets(limits.global_rate, limits.global_burst, 1, clock)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in GUEST_HEADERS.items():
                    headers[name] = value
            await send(message)

        refusal = self._refusal(scope)
        if refusal is not None:
            await refusal(scope, receive, send_with_headers)
            return
        await self.app(scope, _capped(receive, self.max_body), send_with_headers)

    def _refusal(self, scope: Scope) -> Response | None:
        headers = Headers(scope=scope)
        host, _ = split_host(headers.get("host", ""))
        if host not in self.hosts:
            return PlainTextResponse("unknown host", status_code=400)
        if not self.overall.take("all") or not self.per_client.take(client_key(scope)):
            return PlainTextResponse("too many requests", 429, headers={"Retry-After": "2"})
        length = headers.get("content-length")
        if length is not None and (not length.isdigit() or int(length) > self.max_body):
            return PlainTextResponse("request too large", status_code=413)
        return None


class BodyTooLargeError(Exception):
    pass


def _capped(receive: Receive, cap: int) -> Receive:
    """`receive` that stops a body past `cap` bytes (also without a Content-Length)."""
    seen = 0

    async def wrapped() -> Message:
        nonlocal seen
        message = await receive()
        if message["type"] == "http.request":
            seen += len(message.get("body", b""))
            if seen > cap:
                raise BodyTooLargeError
        return message

    return wrapped


# --- routes ------------------------------------------------------------------------------


class GuestRoutes:
    def __init__(self, store: PartyStore, page_dir: Path, limits: GuestLimits, secure: bool):
        self.store = store
        self.page_dir = page_dir
        self.cookie = limits.seat_cookie
        self.secure = secure

    def _party(self, request: Request) -> Party | None:
        token = str(request.path_params["token"])
        return self.store.by_token(token) if TOKEN_PATTERN.fullmatch(token) else None

    def _seated(self, request: Request, party: Party) -> bool:
        given = request.cookies.get(self.cookie, "")
        return party.seat is not None and bool(given) and same_secret(given, party.seat)

    async def page(self, request: Request) -> Response:
        if self._party(request) is None:
            return _gone()
        page = self.page_dir / GUEST_PAGE
        if not page.is_file():
            return HTMLResponse(NOT_BUILT)
        return FileResponse(page, media_type="text/html")

    async def asset(self, request: Request) -> Response:
        name = str(request.path_params["name"])
        if self._party(request) is None:
            return _gone()
        folder = self.page_dir / "assets"
        path = folder / name
        if not ASSET_PATTERN.fullmatch(name) or not path.is_file():
            return PlainTextResponse("not found", status_code=404)
        return FileResponse(path)

    async def state(self, request: Request) -> Response:
        """The guest's state. The first device to ask claims the seat."""
        with self.store.lock:
            party = self._party(request)
            if party is None:
                return _gone()
            claimed: str | None = None
            if party.seat is None:
                claimed = party.seat = secrets.token_urlsafe(16)
            elif not self._seated(request, party):
                return _full()
            body = service.state(party, Side.GUEST, _image_url(party.token))
        response = JSONResponse(body.model_dump(mode="json"))
        if claimed is not None:
            response.set_cookie(
                self.cookie,
                claimed,
                path=f"/p/{party.token}/",
                httponly=True,
                secure=self.secure,
                samesite="strict",
            )
        return response

    async def card(self, request: Request) -> Response:
        with self.store.lock:
            party = self._party(request)
            if party is None:
                return _gone()
            if not self._seated(request, party):
                return _full()
            card = party.card(str(request.path_params["item_id"]))
            if card is None:
                return PlainTextResponse("not found", status_code=404)
            return Response(card.image, media_type="image/webp")

    async def vote(self, request: Request) -> Response:
        parsed = await _parse(request, PartyVoteIn)
        if isinstance(parsed, Response):
            return parsed
        return self._act(
            request, lambda p: service.vote(p, Side.GUEST, parsed.item_id, parsed.vote)
        )

    async def tiers(self, request: Request) -> Response:
        parsed = await _parse(request, PartyTiersIn)
        if isinstance(parsed, Response):
            return parsed
        return self._act(
            request, lambda p: service.place_tiers(p, Side.GUEST, parsed.tiers, parsed.done)
        )

    def _act(self, request: Request, action: Callable[[Party], None]) -> Response:
        with self.store.lock:
            party = self._party(request)
            if party is None:
                return _gone()
            if not self._seated(request, party):
                return _full()
            try:
                action(party)
            except service.PartyConflictError as error:
                return PlainTextResponse(str(error), status_code=409)
            except service.PartyInputError as error:
                return PlainTextResponse(str(error), status_code=422)
            body = service.state(party, Side.GUEST, _image_url(party.token))
        return JSONResponse(body.model_dump(mode="json"))

    async def result_png(self, request: Request) -> Response:
        def draw() -> Response:
            with self.store.lock:
                party = self._party(request)
                if party is None:
                    return _gone()
                if not self._seated(request, party):
                    return _full()
                try:
                    data = service.result_png(party)
                except service.PartyConflictError as error:
                    return PlainTextResponse(str(error), status_code=409)
            return Response(
                data,
                media_type="image/png",
                headers={"Content-Disposition": 'attachment; filename="pick-party.png"'},
            )

        return await run_in_threadpool(draw)


def _image_url(token: str) -> Callable[[str], str]:
    return lambda item_id: f"/p/{token}/cards/{item_id}"


def _gone() -> Response:
    return PlainTextResponse("This party has ended.", status_code=404)


def _full() -> Response:
    return PlainTextResponse("party full: someone else has joined this party", status_code=403)


async def _parse[T: BaseModel](request: Request, model: type[T]) -> T | Response:
    try:
        raw = await request.body()
    except BodyTooLargeError:
        return PlainTextResponse("request too large", status_code=413)
    try:
        return model.model_validate(json.loads(raw))
    except (ValueError, ValidationError):
        return PlainTextResponse("invalid request", status_code=422)


def create_guest_app(
    store: PartyStore,
    public_url: str,
    page_dir: Path,
    limits: GuestLimits | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> ASGIApp:
    """The guest listener's app: only `/p/{token}/...` routes, behind `GuestGuard`."""
    limits = limits or load_pick_party_settings().guest
    secure = urlsplit(public_url).scheme == "https"
    routes = GuestRoutes(store, page_dir, limits, secure)
    app = Starlette(
        routes=[
            Route("/p/{token}/", routes.page, methods=["GET"]),
            Route("/p/{token}/assets/{name}", routes.asset, methods=["GET"]),
            Route("/p/{token}/state", routes.state, methods=["GET"]),
            Route("/p/{token}/cards/{item_id}", routes.card, methods=["GET"]),
            Route("/p/{token}/vote", routes.vote, methods=["POST"]),
            Route("/p/{token}/tiers", routes.tiers, methods=["POST"]),
            Route("/p/{token}/result.png", routes.result_png, methods=["GET"]),
        ]
    )
    return GuestGuard(app, guest_hosts(public_url), limits, clock)
