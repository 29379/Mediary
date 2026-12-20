"""The request guard (ADR-0007): host allowlist, tailnet identity, cross-site writes, headers."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import Headers

from mediary.app import create_app
from mediary.config import Settings
from mediary.db import DB_FILE_NAME
from mediary.export.backups import backups_dir
from mediary.security.guard import (
    GuardPolicy,
    ListenError,
    check_listen_host,
    check_request,
    split_host,
)

TAILNET = "mypc.tail1234.ts.net"
LOGIN = "owner@github"


@pytest.fixture
def tailnet_settings(settings: Settings) -> Settings:
    server = settings.server.model_copy(
        update={"allowed_hosts": (TAILNET,), "tailscale_login": LOGIN}
    )
    return settings.model_copy(update={"server": server})


@pytest.fixture
def guarded(tailnet_settings: Settings) -> TestClient:
    return TestClient(create_app(tailnet_settings), base_url="http://127.0.0.1:8765")


def _database(settings: Settings) -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / DB_FILE_NAME).touch()


def test_a_foreign_host_gets_400(guarded: TestClient) -> None:
    refused = guarded.get("/api/health", headers={"Host": "evil.example"})
    rebound = guarded.get("/api/health", headers={"Host": "evil.example:8765"})

    assert (refused.status_code, rebound.status_code) == (400, 400)
    assert "allowed_hosts" in refused.text


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765", "LOCALHOST", "[::1]:8765"])
def test_loopback_names_work(guarded: TestClient, host: str) -> None:
    assert guarded.get("/api/health", headers={"Host": host}).status_code == 200


def test_the_tailnet_name_needs_the_owners_login(guarded: TestClient) -> None:
    def get(login: str | None) -> int:
        headers = {"Host": TAILNET}
        if login is not None:
            headers["Tailscale-User-Login"] = login
        return guarded.get("/api/health", headers=headers).status_code

    assert get(None) == 403
    assert get("stranger@example.com") == 403
    assert get(LOGIN) == 200
    assert get(LOGIN.upper()) == 200


def test_a_forwarded_login_is_checked_on_any_host(guarded: TestClient) -> None:
    other = {"Host": "127.0.0.1:8765", "Tailscale-User-Login": "stranger@example.com"}

    assert guarded.get("/api/health", headers=other).status_code == 403


def test_without_a_configured_login_the_tailnet_is_refused_by_name(settings: Settings) -> None:
    server = settings.server.model_copy(update={"allowed_hosts": (TAILNET,)})
    client = TestClient(create_app(settings.model_copy(update={"server": server})))

    response = client.get("/api/health", headers={"Host": TAILNET, "Tailscale-User-Login": LOGIN})

    assert response.status_code == 403
    assert "tailscale_login" in response.text


def test_a_cross_site_backup_is_refused_and_writes_nothing(
    guarded: TestClient, tailnet_settings: Settings
) -> None:
    _database(tailnet_settings)
    origin = guarded.post("/api/backups", headers={"Origin": "https://evil.example"})
    fetch = guarded.post("/api/backups", headers={"Sec-Fetch-Site": "cross-site"})
    other_port = guarded.post("/api/backups", headers={"Origin": "http://127.0.0.1:9999"})
    null = guarded.post("/api/backups", headers={"Origin": "null"})

    assert [r.status_code for r in (origin, fetch, other_port, null)] == [403] * 4
    assert not backups_dir(tailnet_settings.data_dir).exists()


def test_a_same_origin_backup_works(guarded: TestClient, tailnet_settings: Settings) -> None:
    _database(tailnet_settings)
    browser = guarded.post(
        "/api/backups",
        headers={"Origin": "http://127.0.0.1:8765", "Sec-Fetch-Site": "same-origin"},
    )
    phone = guarded.post(
        "/api/backups",
        headers={"Host": TAILNET, "Tailscale-User-Login": LOGIN, "Origin": f"https://{TAILNET}"},
    )
    no_origin = guarded.post("/api/backups")  # curl, scripts

    assert [r.status_code for r in (browser, phone, no_origin)] == [200, 200, 200]


def test_reads_from_another_site_are_not_refused(guarded: TestClient) -> None:
    # Cross-origin JS can't read the answer (no CORS); a GET changes nothing.
    response = guarded.get("/api/health", headers={"Sec-Fetch-Site": "cross-site"})

    assert response.status_code == 200


def test_security_headers_on_every_response(guarded: TestClient) -> None:
    api = guarded.get("/api/health")
    refused = guarded.get("/api/health", headers={"Host": "evil.example"})
    title_tile = guarded.get("/api/covers/title-tile", params={"title": "X"})

    for response in (api, refused, title_tile):
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["content-security-policy"] == "frame-ancestors 'none'"
        assert response.headers["x-content-type-options"] == "nosniff"
    assert api.headers["cache-control"] == "no-store"
    assert "no-store" not in title_tile.headers["cache-control"]  # images keep their caching


def test_the_frontend_is_guarded_too(tailnet_settings: Settings, tmp_path: Path) -> None:
    tailnet_settings.frontend_dist.mkdir()
    (tailnet_settings.frontend_dist / "index.html").write_text("<p>app</p>", encoding="utf-8")
    client = TestClient(create_app(tailnet_settings), base_url="http://localhost:8765")

    page = client.get("/")
    assert (page.status_code, page.headers["x-frame-options"]) == (200, "DENY")
    assert "cache-control" not in page.headers or page.headers["cache-control"] != "no-store"
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("127.0.0.1:8765", ("127.0.0.1", 8765)),
        ("LocalHost", ("localhost", None)),
        ("[::1]:8765", ("::1", 8765)),
        (f"{TAILNET}.", (TAILNET, None)),
        ("host:nope", ("", None)),
        ("", ("", None)),
    ],
)
def test_split_host(value: str, expected: tuple[str, int | None]) -> None:
    assert split_host(value) == expected


def test_check_request_alone(tailnet_settings: Settings) -> None:
    policy = GuardPolicy.from_settings(tailnet_settings)

    def check(method: str, **headers: str) -> int | None:
        refusal = check_request(policy, method, Headers(headers))
        return None if refusal is None else refusal.status

    assert check("GET", host="127.0.0.1:8765") is None
    assert check("GET", host="evil.example") == 400
    assert check("DELETE", host="localhost:5173", origin="http://localhost:5173") is None
    assert check("PATCH", host="localhost:8765", origin="http://localhost:5173") == 403
    assert check("PUT", host=TAILNET, origin=f"https://{TAILNET}") == 403  # no login
    assert check("OPTIONS", host="127.0.0.1", **{"sec-fetch-site": "cross-site"}) is None


def test_a_lan_host_is_refused_unless_allowed(settings: Settings) -> None:
    def with_server(**values: object) -> Settings:
        return settings.model_copy(update={"server": settings.server.model_copy(update=values)})

    assert check_listen_host(settings) is None
    assert check_listen_host(with_server(host="localhost")) is None
    with pytest.raises(ListenError, match="allow_lan"):
        check_listen_host(with_server(host="0.0.0.0"))
    warning = check_listen_host(with_server(host="0.0.0.0", allow_lan=True))
    assert warning is not None
    assert "unencrypted" in warning
