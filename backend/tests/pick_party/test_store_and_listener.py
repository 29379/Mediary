"""The in-memory store (TTL, cap, restart) and the real guest listener's lifetime."""

import socket
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mediary.app import create_app
from mediary.config import Settings
from mediary.library.enums import Medium
from mediary.pick_party.cards import Card
from mediary.pick_party.runtime import PickPartyRuntime
from mediary.pick_party.store import PartyLimitError, PartyStore
from tests.api.test_entries import add_game
from tests.conftest import BASE_URL

CARD = Card("0123456789ab", "A", None, None, None, "hours", (), None, b"")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_parties_expire_their_lifetime_after_the_start_whatever_happens() -> None:
    # K.37 (beta round): 15 minutes from the start, activity doesn't extend it.
    clock = Clock()
    store = PartyStore(lifetime_seconds=60, max_parties=2, clock=clock)
    party = store.create(Medium.GAME, (CARD,))
    clock.now += 50
    assert store.by_token(party.token) is party
    assert store.seconds_left(party) == 10
    assert store.live() == [party]
    clock.now += 11
    assert store.get(party.id) is None
    assert store.live() == []
    assert store.by_token(party.token) is None
    assert len(store) == 0


def test_the_store_caps_parties_and_tokens_are_128_bit() -> None:
    store = PartyStore(lifetime_seconds=60, max_parties=2)
    first = store.create(Medium.GAME, (CARD,))
    second = store.create(Medium.GAME, (CARD,))
    with pytest.raises(PartyLimitError):
        store.create(Medium.GAME, (CARD,))
    assert first.token != second.token and len(first.token) == 22  # 16 bytes, base64url
    assert store.by_token("A" * 22) is None
    store.remove(first.id)
    store.create(Medium.GAME, (CARD,))


def test_a_restart_forgets_every_party(settings: Settings) -> None:
    first = create_app(settings)
    runtime: PickPartyRuntime = first.state.pick_party
    runtime.store.create(Medium.GAME, (CARD,))
    second = create_app(settings)
    assert len(second.state.pick_party.store) == 0


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


def listening(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def test_the_guest_listener_runs_only_while_a_party_exists(
    settings: Settings, sessions: Any
) -> None:
    port = free_port()
    config = settings.pick_party.model_copy(update={"guest_port": port})
    settings = settings.model_copy(update={"pick_party": config})
    with TestClient(create_app(settings), base_url=BASE_URL) as client:
        runtime: PickPartyRuntime = client.app.state.pick_party  # type: ignore[attr-defined]
        entry = add_game(client, "Listener Game")
        assert not listening(port)
        body = {"medium": "game", "entry_ids": [entry["id"]]}
        first = client.post("/api/pick-party", json=body).json()
        second = client.post("/api/pick-party", json=body).json()
        assert listening(port)
        assert client.delete(f"/api/pick-party/{first['party_id']}").status_code == 204
        assert listening(port)  # another party still runs
        assert client.delete(f"/api/pick-party/{second['party_id']}").status_code == 204
        assert not runtime.listener.running
        assert not listening(port)
        # An expired party stops it at the next sweep.
        client.post("/api/pick-party", json=body)
        assert listening(port)
        runtime.store.clock = lambda: 10**12
        runtime.listener.sweep_seconds = 0.01
        runtime.listener.stop()
        runtime.listener.ensure_started()
        for _ in range(200):
            if not runtime.listener.running:
                break
            time.sleep(0.02)
        assert not runtime.listener.running
        assert not listening(port)
        # A party still open at shutdown is forgotten and the listener stops with the app.
        runtime.store.clock = time.monotonic
        client.post("/api/pick-party", json=body)
        assert listening(port)
    assert not listening(port)
    assert len(runtime.store) == 0


def test_a_taken_port_is_reported(settings: Settings, sessions: Any) -> None:
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        config = settings.pick_party.model_copy(update={"guest_port": port})
        settings = settings.model_copy(update={"pick_party": config})
        with TestClient(create_app(settings), base_url=BASE_URL) as client:
            entry = add_game(client, "Busy Game")
            response = client.post(
                "/api/pick-party", json={"medium": "game", "entry_ids": [entry["id"]]}
            )
            assert response.status_code == 503
            assert "guest_port" in response.json()["detail"]
            assert len(client.app.state.pick_party.store) == 0  # type: ignore[attr-defined]
