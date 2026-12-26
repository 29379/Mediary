"""PICK PARTY fixtures: a fake SOURCE fetch, a fake guest listener, a guest client."""

import io
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from mediary.library.enums import Medium
from mediary.pick_party.cards import FetchedWork, Fetcher
from mediary.pick_party.guest import create_guest_app
from mediary.pick_party.runtime import PickPartyRuntime
from tests.conftest import BASE_URL


def png_bytes(size: tuple[int, int] = (300, 200), colour: str = "#336699") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


class FakeListener:
    """Records starts and stops instead of binding a port."""

    def __init__(self, runtime: PickPartyRuntime) -> None:
        self.runtime = runtime
        self.running = False
        self.starts = 0

    def ensure_started(self) -> None:
        if not self.running:
            self.starts += 1
        self.running = True

    def stop(self) -> None:
        self.running = False

    def stop_if_idle(self) -> None:
        if len(self.runtime.store) == 0:
            self.stop()


class FakeFetch:
    def __init__(self) -> None:
        self.calls: list[tuple[Medium, str, dict[str, str]]] = []

    def __call__(self, medium: Medium, title: str, ids: Mapping[str, str]) -> FetchedWork:
        self.calls.append((medium, title, dict(ids)))
        return FetchedWork(("Puzzle", "Adventure"), f"About {title}.", 12.0, png_bytes())


@pytest.fixture
def fetch() -> FakeFetch:
    return FakeFetch()


@pytest.fixture
def party_client(
    app_client: TestClient, fetch: FakeFetch, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    """The main app with a fake listener and fetch; no job really fetches anything."""
    runtime: PickPartyRuntime = app_client.app.state.pick_party  # type: ignore[attr-defined]

    @contextmanager
    def fetcher(*_: Any) -> Iterator[Fetcher]:
        yield fetch

    runtime.fetcher = fetcher
    runtime.listener = FakeListener(runtime)  # type: ignore[assignment]
    monkeypatch.setattr(
        "mediary.api.pick_party.run_complete_entry",
        lambda *_, **__: {"enrichment": {}, "cover": None},
    )
    return app_client


@pytest.fixture
def guest(party_client: TestClient, tmp_path: Path) -> TestClient:
    runtime: PickPartyRuntime = party_client.app.state.pick_party  # type: ignore[attr-defined]
    return TestClient(create_guest_app(runtime.store, "", tmp_path / "guest"), base_url=BASE_URL)
