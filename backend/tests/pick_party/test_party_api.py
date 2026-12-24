"""A whole PICK PARTY through the owner API and the guest app, plus the guest's refusals."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from mediary.library.enums import Status
from mediary.library.models import Entry, Work
from mediary.pick_party.guest import create_guest_app
from mediary.pick_party.runtime import PickPartyRuntime
from mediary.pick_party.settings import load_pick_party_settings
from tests.api.test_entries import add_game
from tests.conftest import BASE_URL
from tests.pick_party.conftest import FakeFetch

SECRET = "SECRET NOTE TEXT nobody may see"
OTHER_TITLE = "Other Library Title"
PNG = b"\x89PNG\r\n\x1a\n"


def runtime_of(client: TestClient) -> PickPartyRuntime:
    runtime: PickPartyRuntime = client.app.state.pick_party  # type: ignore[attr-defined]
    return runtime


def token_of(state: dict[str, Any]) -> str:
    return str(state["guest_url"]).rstrip("/").rsplit("/", 1)[-1]


def counts(sessions: sessionmaker[Session]) -> tuple[int, int]:
    with sessions() as db:
        works = db.scalar(select(func.count()).select_from(Work)) or 0
        entries = db.scalar(select(func.count()).select_from(Entry)) or 0
        return works, entries


@pytest.fixture
def library(party_client: TestClient) -> dict[str, str]:
    """Two games for the party (one with a private note) and one that stays out of it."""
    alpha = add_game(party_client, "Alpha Game")
    beta = add_game(party_client, "Beta Game", priority=2)
    other = add_game(party_client, OTHER_TITLE)
    session_id = alpha["sessions"][0]["id"]
    response = party_client.patch(f"/api/sessions/{session_id}", json={"note": SECRET})
    assert response.status_code == 200, response.text
    return {"alpha": alpha["id"], "beta": beta["id"], "other": other["id"]}


def create(client: TestClient, library: dict[str, str], **extra: Any) -> dict[str, Any]:
    body = {
        "medium": "game",
        "entry_ids": [library["alpha"], library["beta"]],
        "new_works": [
            {"title": "Brand New One", "external_ids": {"steam": "111"}, "choice": "one_time"},
            {
                "title": "Brand New Two",
                "release_date": "2021-05-01",
                "external_ids": {"steam": "222"},
                "choice": "add_to_backlog",
                "priority": 3,
            },
        ],
        **extra,
    }
    response = client.post("/api/pick-party", json=body)
    assert response.status_code == 201, response.text
    state: dict[str, Any] = response.json()
    return state


def ids_by_title(state: dict[str, Any]) -> dict[str, str]:
    return {card["title"]: card["id"] for card in state["cards"]}


def test_a_whole_party_ends_in_a_joint_tier_list(
    party_client: TestClient,
    guest: TestClient,
    library: dict[str, str],
    sessions: sessionmaker[Session],
) -> None:
    owner = party_client
    state = create(owner, library)
    party = f"/api/pick-party/{state['party_id']}"
    token = token_of(state)
    g = f"/p/{token}"
    assert runtime_of(owner).listener.running
    ids = ids_by_title(state)
    assert list(ids) == ["Alpha Game", "Beta Game", "Brand New One", "Brand New Two"]
    new_card = next(c for c in state["cards"] if c["title"] == "Brand New One")
    assert new_card["genres"] == ["Puzzle", "Adventure"]
    assert new_card["description"] == "About Brand New One."
    assert new_card["length"] == 12.0
    guest_responses: list[str] = []

    def guest_get(path: str) -> Any:
        response = guest.get(f"{g}/{path}")
        assert response.status_code == 200, response.text
        guest_responses.append(response.text if path != "result.png" else "")
        return response

    page = guest_get("")
    assert "guest page is not built" in page.text
    assert guest_get("state").json()["phase"] == "swipe"

    # SWIPE: the owner votes yes on everything; the guest says no to the one-time work.
    for card_id in ids.values():
        owner.post(f"{party}/vote", json={"item_id": card_id, "vote": "yes"})
    seen = guest_get("state").json()
    assert seen["my_votes"] == {}  # the owner's votes never reach the guest
    assert seen["other"]["swiped"] == 4 and seen["me"]["swiped"] == 0
    for title, vote in [("Alpha Game", "yes"), ("Beta Game", "yes"), ("Brand New One", "no")]:
        response = guest.post(f"{g}/vote", json={"item_id": ids[title], "vote": vote})
        assert response.status_code == 200, response.text
        guest_responses.append(response.text)
    # undo the last card, then vote it again
    guest.post(f"{g}/vote", json={"item_id": ids["Brand New One"], "vote": None})
    assert guest_get("state").json()["me"]["swiped"] == 2
    guest.post(f"{g}/vote", json={"item_id": ids["Brand New One"], "vote": "no"})
    last = guest.post(f"{g}/vote", json={"item_id": ids["Brand New Two"], "vote": "yes"})
    after_swipe = last.json()
    # 3 of 4 are 2xYES (more than a third): only those go on.
    assert after_swipe["phase"] == "tiers"
    assert after_swipe["survivors"] == [ids["Alpha Game"], ids["Beta Game"], ids["Brand New Two"]]

    # TIERS: hidden from each other until both are done.
    owner_tiers = {ids["Alpha Game"]: "S", ids["Beta Game"]: "B", ids["Brand New Two"]: "A"}
    guest_tiers = {ids["Alpha Game"]: "B", ids["Beta Game"]: "A", ids["Brand New Two"]: "A"}
    response = owner.post(f"{party}/tiers", json={"tiers": owner_tiers, "done": True})
    assert response.status_code == 200, response.text
    seen = guest_get("state").json()
    assert seen["my_tiers"] == {} and seen["other"]["tiers_done"] is True
    assert seen["result"] is None
    response = guest.post(f"{g}/tiers", json={"tiers": guest_tiers, "done": True})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["phase"] == "result"
    rows = {row["tier"]: row["items"] for row in result["result"]}
    # Alpha S+B = 4 -> A; Beta B+A = 3.5, 2xYES -> A; Two A+A -> A. In A: mean 4 first, title.
    assert rows["A"] == [ids["Alpha Game"], ids["Brand New Two"], ids["Beta Game"]]
    assert rows["S"] == [] and rows["B"] == []
    assert owner.get(party).json()["result"] == result["result"]

    # PNG for both sides.
    assert owner.get(f"{party}/result.png").content.startswith(PNG)
    assert guest_get("result.png").content.startswith(PNG)
    for card_id in ids.values():
        assert guest_get(f"cards/{card_id}").headers["content-type"] == "image/webp"

    # Nothing private or unrelated ever reached the guest.
    everything = "\n".join(guest_responses)
    assert SECRET not in everything
    assert OTHER_TITLE not in everything
    for entry_id in library.values():
        assert entry_id not in everything
    assert "Brand New Two" in everything  # (the scan does see the card text)

    # Finish: only the add_to_backlog work is written; the invite dies.
    before = counts(sessions)
    response = owner.post(f"{party}/finish")
    assert response.status_code == 200, response.text
    finished = response.json()
    assert [a["title"] for a in finished["added"]] == ["Brand New Two"]
    assert finished["skipped"] == []
    assert counts(sessions) == (before[0] + 1, before[1] + 1)
    with sessions() as db:
        work = db.scalars(select(Work).where(Work.original_title == "Brand New Two")).one()
        entry = db.scalars(select(Entry).where(Entry.work_id == work.id)).one()
        assert entry.priority == 3
        assert [s.status for s in entry.sessions] == [Status.BACKLOG]
        assert (
            db.scalars(select(Work).where(Work.original_title == "Brand New One")).first() is None
        )
    assert guest.get(f"{g}/state").status_code == 404
    assert owner.get(party).status_code == 404
    assert not runtime_of(owner).listener.running


def test_end_party_and_expiry_add_nothing(
    party_client: TestClient,
    guest: TestClient,
    library: dict[str, str],
    sessions: sessionmaker[Session],
) -> None:
    before = counts(sessions)
    state = create(party_client, library)
    assert party_client.delete(f"/api/pick-party/{state['party_id']}").status_code == 204
    assert guest.get(f"/p/{token_of(state)}/state").status_code == 404
    assert not runtime_of(party_client).listener.running

    state = create(party_client, library)
    store = runtime_of(party_client).store
    now = store.clock()
    store.clock = lambda: now + store.lifetime_seconds + 1
    assert party_client.post(f"/api/pick-party/{state['party_id']}/finish").status_code == 404
    assert guest.get(f"/p/{token_of(state)}/").status_code == 404
    assert counts(sessions) == before


def test_no_match_then_a_new_set_with_the_same_guest(
    party_client: TestClient,
    fetch: FakeFetch,
    guest: TestClient,
    library: dict[str, str],
    sessions: sessionmaker[Session],
) -> None:
    state = create(party_client, library)
    party, g = f"/api/pick-party/{state['party_id']}", f"/p/{token_of(state)}"
    assert guest.get(f"{g}/state").status_code == 200
    assert party_client.post(f"{party}/restart").status_code == 409  # not after a no-match yet
    for card in state["cards"]:
        party_client.post(f"{party}/vote", json={"item_id": card["id"], "vote": "no"})
        guest.post(f"{g}/vote", json={"item_id": card["id"], "vote": "no"})
    assert party_client.get(party).json()["phase"] == "no_match"

    # Back to the setup with the ticks kept, minus one entry; the new works keep their cards.
    fetched = len(fetch.calls)
    setup = {
        "entry_ids": [library["beta"]],
        "new_works": [
            {
                "title": w["title"],
                "external_ids": w["external_ids"],
                "choice": w["choice"],
                "priority": w["priority"],
            }
            for w in state["new_works"]
        ],
    }
    response = party_client.post(f"{party}/restart", json=setup)
    assert response.status_code == 200, response.text
    again = response.json()
    assert again["phase"] == "swipe" and again["round"] == 2
    assert again["guest_url"] == state["guest_url"]
    assert [c["title"] for c in again["cards"]] == ["Beta Game", "Brand New One", "Brand New Two"]
    assert guest.get(f"{g}/state").json()["round"] == 2  # same seat, same token
    assert len(fetch.calls) == fetched  # the new works' cards were reused, not fetched again

    # 2xNO again, then the owner closes the no-match: add_to_backlog works are still added.
    for card in again["cards"]:
        party_client.post(f"{party}/vote", json={"item_id": card["id"], "vote": "no"})
        guest.post(f"{g}/vote", json={"item_id": card["id"], "vote": "no"})
    finished = party_client.post(f"{party}/finish").json()
    assert [a["title"] for a in finished["added"]] == ["Brand New Two"]


def test_one_survivor_wins_without_tiers(
    party_client: TestClient, guest: TestClient, library: dict[str, str]
) -> None:
    state = create(party_client, library)
    party, g = f"/api/pick-party/{state['party_id']}", f"/p/{token_of(state)}"
    guest.get(f"{g}/state")
    ids = ids_by_title(state)
    for title, card_id in ids.items():
        yes = "yes" if title == "Beta Game" else "no"
        party_client.post(f"{party}/vote", json={"item_id": card_id, "vote": yes})
        guest.post(f"{g}/vote", json={"item_id": card_id, "vote": yes})
    state = party_client.get(party).json()
    assert state["phase"] == "result"
    assert state["result"][0] == {"tier": "S", "items": [ids["Beta Game"]]}
    assert guest.get(f"{g}/result.png").content.startswith(PNG)


def test_setup_is_validated(party_client: TestClient, library: dict[str, str]) -> None:
    base = {"medium": "game", "entry_ids": [library["alpha"]]}
    no_priority = {"title": "X", "external_ids": {"steam": "5"}, "choice": "add_to_backlog"}
    assert (
        party_client.post("/api/pick-party", json={**base, "new_works": [no_priority]}).status_code
        == 422
    )
    film = {"medium": "film", "entry_ids": [library["alpha"]]}
    assert party_client.post("/api/pick-party", json=film).status_code == 422
    empty = {"medium": "game"}
    assert party_client.post("/api/pick-party", json=empty).status_code == 422
    unknown = {"medium": "game", "entry_ids": [str(uuid.uuid4())]}
    assert party_client.post("/api/pick-party", json=unknown).status_code == 422
    for _ in range(load_pick_party_settings().party.max_parties):
        assert party_client.post("/api/pick-party", json=base).status_code == 201
    assert party_client.post("/api/pick-party", json=base).status_code == 409


def test_candidates_are_backlog_and_paused_released_pinned_first(
    party_client: TestClient,
) -> None:
    low = add_game(party_client, "Low Priority", priority=9)
    high = add_game(party_client, "High Priority", priority=1)
    pinned = add_game(party_client, "Pinned", priority=10)
    paused = add_game(party_client, "Paused One", priority=5)
    done = add_game(party_client, "Finished One", priority=1)
    add_game(party_client, "Unreleased", release_date="2099-01-01", priority=1)
    for entry, status in [(paused, "paused"), (done, "finished")]:
        session_id = entry["sessions"][0]["id"]
        party_client.patch(f"/api/sessions/{session_id}", json={"status": status})
    party_client.put("/api/pins/order", json={"entry_ids": [pinned["id"]]})
    response = party_client.get("/api/pick-party/candidates", params={"medium": "game"})
    assert response.status_code == 200, response.text
    titles = [c["title"] for c in response.json()]
    assert titles == ["Pinned", "High Priority", "Paused One", "Low Priority"]
    assert {c["entry_id"] for c in response.json()} >= {low["id"], high["id"]}


# --- the guest's refusals ----------------------------------------------------------------


@pytest.fixture
def party(party_client: TestClient, guest: TestClient, library: dict[str, str]) -> dict[str, Any]:
    state = create(party_client, library)
    assert guest.get(f"/p/{token_of(state)}/state").status_code == 200  # the guest's seat
    return state


def test_wrong_tokens_and_a_second_device_are_refused(
    party_client: TestClient, guest: TestClient, party: dict[str, Any]
) -> None:
    token = token_of(party)
    assert guest.get("/p/AAAAAAAAAAAAAAAAAAAAAA/state").status_code == 404
    assert guest.get("/p/short/state").status_code == 404
    second = TestClient(guest.app, base_url=BASE_URL)
    assert second.get(f"/p/{token}/state").status_code == 403
    item = party["cards"][0]["id"]
    assert second.post(f"/p/{token}/vote", json={"item_id": item, "vote": "yes"}).status_code == 403
    assert second.get(f"/p/{token}/cards/{item}").status_code == 403
    # The owner frees the seat: the next device takes it, the old one is out.
    party_client.post(f"/api/pick-party/{party['party_id']}/release-seat")
    assert second.get(f"/p/{token}/state").status_code == 200
    assert guest.get(f"/p/{token}/state").status_code == 403


def test_bad_votes_and_tiers_are_refused(
    party_client: TestClient, guest: TestClient, party: dict[str, Any]
) -> None:
    g = f"/p/{token_of(party)}"
    assert guest.post(f"{g}/vote", json={"item_id": "0" * 12, "vote": "yes"}).status_code == 422
    assert guest.post(f"{g}/vote", json={"item_id": "../etc", "vote": "yes"}).status_code == 422
    assert guest.post(f"{g}/vote", json={"item_id": "0" * 12, "vote": "maybe"}).status_code == 422
    assert guest.post(f"{g}/vote", content=b"not json").status_code == 422
    item = party["cards"][0]["id"]
    assert guest.post(f"{g}/tiers", json={"tiers": {item: "S"}}).status_code == 409  # phase
    for card in party["cards"]:
        party_client.post(
            f"/api/pick-party/{party['party_id']}/vote", json={"item_id": card["id"], "vote": "yes"}
        )
        guest.post(f"{g}/vote", json={"item_id": card["id"], "vote": "yes"})
    assert guest.post(f"{g}/vote", json={"item_id": item, "vote": "no"}).status_code == 409
    assert guest.post(f"{g}/tiers", json={"tiers": {item: "F"}}).status_code == 422
    assert guest.post(f"{g}/tiers", json={"tiers": {item: "S"}, "done": True}).status_code == 422
    assert guest.post(f"{g}/tiers", json={"tiers": {"0" * 12: "S"}}).status_code == 422


def test_oversized_bodies_bursts_and_foreign_hosts_are_refused(
    party_client: TestClient, guest: TestClient, party: dict[str, Any], tmp_path: Any
) -> None:
    g = f"/p/{token_of(party)}"
    big = b'{"item_id": "' + b"a" * 10_000 + b'", "vote": "yes"}'
    assert guest.post(f"{g}/vote", content=big).status_code == 413

    def chunks() -> Any:
        for _ in range(10):
            yield b"x" * 1000

    assert guest.post(f"{g}/vote", content=chunks()).status_code == 413
    foreign = TestClient(guest.app, base_url="http://evil.example")
    assert foreign.get(f"{g}/").status_code == 400
    limits = load_pick_party_settings().guest.model_copy(
        update={"client_burst": 5, "client_rate": 0.001}
    )
    store = runtime_of(party_client).store
    tight = TestClient(create_guest_app(store, "", tmp_path, limits), base_url=BASE_URL)
    statuses = [tight.get(f"{g}/").status_code for _ in range(8)]
    assert statuses[:5] == [200] * 5 and statuses[5:] == [429] * 3


def test_the_guest_app_knows_only_p_routes_and_sends_strict_headers(
    guest: TestClient, party: dict[str, Any]
) -> None:
    app = guest.app.app  # type: ignore[attr-defined]  (inside GuestGuard)
    paths = [route.path for route in app.routes]
    assert paths and all(path.startswith("/p/{token}/") for path in paths)
    for outside in ["/", "/api/library", "/api/pick-party/candidates", "/covers/x", "/docs"]:
        assert guest.get(outside).status_code == 404
    response = guest.get(f"/p/{token_of(party)}/state", headers={"Origin": "https://evil.example"})
    assert response.headers["cache-control"] == "no-store"
    assert "access-control-allow-origin" not in response.headers
    assert response.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in response.headers["content-security-policy"]


def test_a_public_url_sets_the_host_and_a_secure_cookie(
    party_client: TestClient, library: dict[str, str], tmp_path: Any
) -> None:
    state = create(party_client, library)
    store = runtime_of(party_client).store
    public = "https://mypc.tail1234.ts.net:8443"
    app = create_guest_app(store, public, tmp_path)
    local = TestClient(app, base_url=BASE_URL)
    assert local.get(f"/p/{token_of(state)}/state").status_code == 400
    remote = TestClient(app, base_url=public)
    response = remote.get(f"/p/{token_of(state)}/state")
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=strict" in cookie


def test_the_invite_qr_code_is_an_svg_of_the_guest_url(
    party_client: TestClient, library: dict[str, str]
) -> None:
    state = create(party_client, library)
    response = party_client.get(f"/api/pick-party/{state['party_id']}/qr.svg")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.text.lstrip().startswith("<svg")
    assert party_client.get(f"/api/pick-party/{uuid.uuid4()}/qr.svg").status_code == 404


def test_the_built_guest_page_and_its_assets_are_served(
    party_client: TestClient, library: dict[str, str], tmp_path: Any
) -> None:
    state = create(party_client, library)
    page_dir = tmp_path / "built"
    (page_dir / "assets").mkdir(parents=True)
    (page_dir / "guest.html").write_text("<html>guest page</html>", encoding="utf-8")
    (page_dir / "assets" / "guest-abc.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
    guest = TestClient(
        create_guest_app(runtime_of(party_client).store, "", page_dir), base_url=BASE_URL
    )
    g = f"/p/{token_of(state)}"
    assert guest.get(f"{g}/").text == "<html>guest page</html>"
    assert guest.get(f"{g}/assets/guest-abc.js").status_code == 200
    assert guest.get(f"{g}/assets/..%2F..%2Fsecret.txt").status_code == 404
    assert guest.get(f"{g}/assets/missing.js").status_code == 404
    assert guest.get(f"/p/{'A' * 22}/assets/guest-abc.js").status_code == 404
    # The page doesn't take the seat (a link preview can't); the first state request does.
    assert runtime_of(party_client).store.get(uuid.UUID(state["party_id"])).seat is None  # type: ignore[union-attr]


def test_live_parties_are_listed_for_resuming_after_a_reload(
    party_client: TestClient, library: dict[str, str]
) -> None:
    # K.37 (beta round): a reload of the owner page used to lose the party for good.
    assert party_client.get("/api/pick-party").json() == []
    state = create(party_client, library)

    [live] = party_client.get("/api/pick-party").json()

    assert (live["party_id"], live["medium"], live["phase"]) == (state["party_id"], "game", "swipe")
    assert 0 < live["seconds_left"] <= 15 * 60
    assert 0 < state["seconds_left"] <= 15 * 60
