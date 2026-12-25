"""The cover routes, with the job worker running and no network."""

import io
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from mediary.api import covers as covers_api
from mediary.config import Settings
from mediary.covers.pipeline import CoverPipeline
from mediary.covers.storage import CoverStore
from mediary.library.enums import Medium
from mediary.library.models import Work, WorkExternalId
from mediary.library.rules import new_entry
from mediary.metadata.http import HttpClient, load_sources_settings
from mediary.metadata.types import CoverCandidate, WorkCandidate

IMAGE_URL = "https://shared.akamai.steamstatic.com/header.png"  # an allowlisted Steam CDN
PNG = {"Content-Type": "image/png"}


def png(colour: str, size: tuple[int, int]) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


class SteamStub:
    name = "steam"
    disabled_reason = None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        return []

    def details(self, source_id: str) -> WorkCandidate:
        cover = CoverCandidate(IMAGE_URL, "steam", "header", 460, 215)
        return WorkCandidate("steam", source_id, "Celeste", covers=(cover,))


@pytest.fixture
def entry_id(sessions: sessionmaker[Session]) -> uuid.UUID:
    with sessions.begin() as db:
        work = Work(medium=Medium.GAME, original_title="Celeste")
        work.external_ids.append(WorkExternalId(source="steam", value="504230"))
        entry = new_entry(work)
        db.add(entry)
        db.flush()
        return entry.id


@pytest.fixture
def fake_pipeline(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    image = png("red", (460, 215))

    def answer(request: httpx.Request) -> httpx.Response:
        return (
            httpx.Response(200, content=image)
            if str(request.url) == IMAGE_URL
            else httpx.Response(404)
        )

    @contextmanager
    def open_fake(sessions: sessionmaker[Session], _: Settings) -> Iterator[CoverPipeline]:
        with HttpClient(
            load_sources_settings(),
            settings.data_dir / "cache",
            transport=httpx.MockTransport(answer),
            sleep=lambda _: None,
        ) as http:
            yield CoverPipeline(
                sessions,
                CoverStore.for_data_dir(settings.data_dir),
                http,
                {Medium.GAME: [SteamStub()]},
            )

    monkeypatch.setattr(covers_api, "open_pipeline", open_fake)


def run_job(client: TestClient, response: httpx.Response) -> dict[str, Any]:
    assert response.status_code == 202, response.text
    client.app.state.jobs.wait_idle()  # type: ignore[attr-defined]
    job: dict[str, Any] = client.get(f"/api/jobs/{response.json()['job_id']}").json()
    return job


@pytest.mark.usefixtures("fake_pipeline")
def test_fetch_candidates_and_exhaustion(app_client: TestClient, entry_id: uuid.UUID) -> None:
    base = f"/api/entries/{entry_id}/cover"

    first = run_job(app_client, app_client.post(f"{base}/fetch"))
    candidates = app_client.get(f"{base}/candidates").json()
    second = run_job(app_client, app_client.post(f"{base}/fetch"))

    assert first["status"] == "succeeded"
    assert first["kind"] == "cover:fetch"
    assert first["result"]["status"] == "fetched"
    assert candidates == {
        "candidates": [
            {
                "url": IMAGE_URL,
                "source": "steam",
                "kind": "header",
                "width": 460,
                "height": 215,
                "tried": True,
                "rejected": False,
            }
        ],
        "warnings": [],
    }
    assert second["result"]["status"] == "exhausted"
    assert "unchanged" in second["result"]["message"]


@pytest.mark.usefixtures("fake_pipeline")
def test_bulk_refetch_and_choose(app_client: TestClient, entry_id: uuid.UUID) -> None:
    bulk = run_job(
        app_client,
        app_client.post("/api/covers/bulk-refetch", json={"entry_ids": [str(entry_id)]}),
    )
    assert bulk["result"]["fetched"] == 1
    assert bulk["result"]["entries"][0]["status"] == "fetched"

    upload = run_job(
        app_client,
        app_client.post(
            f"/api/entries/{entry_id}/cover/upload", content=png("blue", (800, 600)), headers=PNG
        ),
    )
    chosen = run_job(
        app_client,
        app_client.post(f"/api/entries/{entry_id}/cover/choose", json={"url": IMAGE_URL}),
    )
    bad = app_client.post(f"/api/entries/{entry_id}/cover/choose", json={})

    assert upload["status"] == chosen["status"] == "succeeded"
    assert chosen["result"]["message"] == "earlier cover chosen"
    assert bad.status_code == 422


def test_upload_files_recrop_reject_and_to_check(
    app_client: TestClient, entry_id: uuid.UUID
) -> None:
    base = f"/api/entries/{entry_id}/cover"
    job = run_job(
        app_client, app_client.post(f"{base}/upload", content=png("red", (1600, 600)), headers=PNG)
    )
    cover_id = job["result"]["cover_id"]

    (to_check,) = app_client.get("/api/covers/to-check").json()
    cover = to_check["cover"]
    assert (to_check["title"], cover["id"], cover["current"]) == ("Celeste", cover_id, True)
    thumb = app_client.get(cover["files"]["thumb"])
    assert thumb.status_code == 200
    assert thumb.headers["content-type"] == "image/webp"
    assert Image.open(io.BytesIO(thumb.content)).size == (120, 90)
    assert app_client.get(cover["original"]).content == png("red", (1600, 600))

    assert app_client.post(f"{base}/recrop", json={"box": [0, 0, 600, 600]}).status_code == 422
    # Round 4 (K.3): a zoomed-out box may reach past the image, within 3x, but must overlap it.
    for box in ([1700, 0, 2500, 600], [0, -1800, 3200, 600]):
        assert app_client.post(f"{base}/recrop", json={"box": box}).status_code == 422
    padded = app_client.post(f"{base}/recrop", json={"box": [-200, -450, 1800, 1050]})
    assert run_job(app_client, padded)["result"]["cover_id"] == cover_id
    recrop = run_job(app_client, app_client.post(f"{base}/recrop", json={"box": [0, 0, 800, 600]}))
    assert recrop["result"]["cover_id"] == cover_id
    assert app_client.get("/api/covers/to-check").json() == []

    accepted = app_client.post(f"{base}/accept", json={}).json()
    assert (accepted["method"], accepted["crop_box"]) == ("manual", [0, 0, 800, 600])
    rejected = app_client.post(f"{base}/reject", json={"cover_id": cover_id}).json()
    assert [(c["rejected"], c["current"]) for c in rejected] == [(True, False)]
    assert app_client.post(f"{base}/accept", json={}).status_code == 404


def test_use_title_tile_clears_the_current_cover_without_rejecting(
    app_client: TestClient, entry_id: uuid.UUID
) -> None:
    base = f"/api/entries/{entry_id}/cover"
    run_job(
        app_client, app_client.post(f"{base}/upload", content=png("red", (800, 600)), headers=PNG)
    )

    cleared = app_client.post(f"{base}/clear").json()

    assert [(c["current"], c["rejected"], c["to_check"]) for c in cleared] == [
        (False, False, False)
    ]
    assert app_client.post(f"/api/entries/{uuid.uuid4()}/cover/clear").status_code == 404


def test_unknown_entries_files_and_bodies(app_client: TestClient) -> None:
    missing = f"/api/entries/{uuid.uuid4()}/cover"
    assert app_client.post(f"{missing}/fetch").status_code == 404
    assert app_client.post(f"{missing}/upload", content=b"x", headers=PNG).status_code == 404
    assert app_client.post(f"{missing}/reject", json={}).status_code == 404
    assert app_client.post(f"{missing}/upload", content=b"", headers=PNG).status_code == 422
    # Not an image type (415), or declared larger than the cap before any byte is read (413).
    assert app_client.post(f"{missing}/upload", content=b"x").status_code == 415
    huge = {**PNG, "Content-Length": str(10**9)}
    assert app_client.post(f"{missing}/upload", content=b"x", headers=huge).status_code == 413
    assert app_client.get(f"/api/covers/files/full/{'a' * 64}.webp").status_code == 404
    assert app_client.get("/api/covers/files/full/..%2Fsecret.webp").status_code == 404
    assert app_client.get("/api/covers/files/huge/x.webp").status_code == 422
    assert app_client.get(f"/api/covers/{uuid.uuid4()}/original").status_code == 404


def test_failed_upload_job_reports_why(app_client: TestClient, entry_id: uuid.UUID) -> None:
    job = run_job(
        app_client,
        app_client.post(f"/api/entries/{entry_id}/cover/upload", content=b"nope", headers=PNG),
    )
    assert job["status"] == "failed"
    assert job["message"].startswith("not a readable image")


def test_title_tile(client: TestClient) -> None:
    response = client.get("/api/covers/title-tile", params={"title": "Zażółć", "year": 2020})
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert Image.open(io.BytesIO(response.content)).size == (120, 90)
    album = client.get(
        "/api/covers/title-tile", params={"title": "X", "medium": "album", "kind": "tile"}
    )
    assert Image.open(io.BytesIO(album.content)).size == (240, 240)
    assert client.get("/api/covers/title-tile").status_code == 422
