"""QUICK-ADD: the entry at once, then enrichment and a cover in the background (no network)."""

import uuid
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.covers.pipeline import FetchResult, FetchStatus
from mediary.imports.review import list_review_items
from mediary.library import quick_add
from mediary.library.enums import DatePrecision, Medium, Status
from mediary.library.models import Entry, Work
from mediary.library.quick_add import Done, complete_entry
from mediary.library.service import NewWork, load_entry
from mediary.metadata.types import WorkCandidate

TODAY = date(2026, 12, 17)
YEAR = DatePrecision.YEAR


def hit(source: str, source_id: str, title: str, **fields: Any) -> WorkCandidate:
    ids = fields.pop("ids", {})
    return WorkCandidate(
        source=source,
        source_id=source_id,
        title=title,
        external_ids={source: source_id, **ids},
        **fields,
    )


class FakeSource:
    def __init__(self, name: str, hits: list[WorkCandidate]) -> None:
        self.name = name
        self.hits = hits
        self.searches: list[str] = []
        self.lookups: list[str] = []

    @property
    def disabled_reason(self) -> str | None:
        return None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        self.searches.append(query)
        return [c for c in self.hits if c.title == query][:limit]

    def details(self, source_id: str) -> WorkCandidate | None:
        self.lookups.append(source_id)
        return next((c for c in self.hits if c.source_id == source_id), None)


class FakePipeline:
    def __init__(self) -> None:
        self.fetched: list[uuid.UUID] = []

    def fetch(
        self, entry_id: uuid.UUID, url: str | None = None, *, new: bool = False
    ) -> FetchResult:
        self.fetched.append(entry_id)
        return FetchResult(entry_id, FetchStatus.FETCHED, "new cover from steam (header)")


STEAM = hit(
    "steam",
    "1145360",
    "Hades",
    release_date=date(2020, 9, 17),
    release_precision=DatePrecision.DAY,
    details={"kind": "game", "developers": ["Supergiant Games"]},
)
WIKIDATA = hit(
    "wikidata",
    "Q63206035",
    "Hades",
    polish_title="Hades (pl)",
    ids={"steam": "1145360", "hltb": "62941"},
)
HLTB = hit("hltb", "62941", "Hades", length_hours=22.5)


def add(db: Session, done: Done | None = None, **fields: Any) -> Entry:
    new = NewWork(medium=Medium.GAME, title="Hades", **fields)
    entry = quick_add.quick_add(db, new, done, TODAY)
    db.flush()
    db.expire_all()
    return load_entry(db, entry.id)


def test_backlog_quick_add(db: Session) -> None:
    entry = add(db, priority=2, external_ids={"steam": "1145360"})

    [session] = entry.sessions
    assert (session.status, entry.priority) == (Status.BACKLOG, 2)
    assert session.period is None
    assert {i.source: i.value for i in entry.work.external_ids} == {"steam": "1145360"}


def test_done_quick_add_is_finished_today_in_todays_period(db: Session) -> None:
    done = Done(status=Status.DROPPED, quality=3.5, enjoyment=2, note="Too hard for me.")
    entry = add(db, done)

    [session] = entry.sessions
    assert session.status is Status.DROPPED
    assert (session.finish_date, session.finish_precision) == (TODAY, DatePrecision.DAY)
    assert session.period is not None and session.period.name == "2026"
    assert (session.quality, session.enjoyment, session.unsplit) == (7, 4, False)
    assert session.note == "Too hard for me."


def test_a_done_entry_needs_a_done_status(db: Session) -> None:
    with pytest.raises(ValueError, match="finished or dropped"):
        add(db, Done(status=Status.IN_PROGRESS))


def _work(sessions: sessionmaker[Session], work_id: uuid.UUID) -> Work:
    with sessions() as db:
        work = db.get(Work, work_id, options=[selectinload(Work.external_ids)])
        assert work is not None
        db.expunge_all()
        return work


def _quick_add(sessions: sessionmaker[Session], **fields: Any) -> tuple[uuid.UUID, uuid.UUID]:
    with sessions.begin() as db:
        entry = quick_add.quick_add(
            db, NewWork(medium=Medium.GAME, title="Hades", **fields), None, TODAY
        )
        return entry.work_id, entry.id


def test_complete_entry_fetches_the_details_of_known_ids_then_a_cover(
    sessions: sessionmaker[Session],
) -> None:
    work_id, entry_id = _quick_add(sessions, external_ids={"wikidata": "Q63206035"})
    steam, wikidata = FakeSource("steam", [STEAM]), FakeSource("wikidata", [WIKIDATA])
    hltb, pipeline = FakeSource("hltb", [HLTB]), FakePipeline()
    progress: list[str] = []

    result = complete_entry(
        sessions,
        [steam, wikidata],
        hltb,
        pipeline,  # type: ignore[arg-type]
        work_id,
        entry_id,
        lambda _, message: progress.append(message),
    )

    # Wikidata's details carry the Steam ID, so Steam is looked up too; no searches at all.
    assert (wikidata.lookups, steam.lookups, hltb.lookups) == (
        ["Q63206035"],
        ["1145360"],
        ["62941"],
    )
    assert steam.searches == wikidata.searches == hltb.searches == []
    work = _work(sessions, work_id)
    assert {i.source: i.value for i in work.external_ids} == {
        "wikidata": "Q63206035",
        "steam": "1145360",
        "hltb": "62941",
    }
    assert (work.polish_title, work.release_date, work.length) == (
        "Hades (pl)",
        date(2020, 9, 17),
        22.5,
    )
    assert work.details["developers"] == ["Supergiant Games"]
    assert result["enrichment"]["counts"]["details fetched by id"] == 1
    assert result["cover"]["status"] == "fetched"
    assert pipeline.fetched == [entry_id]
    assert progress == ["metadata", "cover"]


def test_complete_entry_searches_a_manual_entry(sessions: sessionmaker[Session]) -> None:
    """Typed by hand (no IDs): searched like in a full run; without a year it is unsure."""
    steam = FakeSource("steam", [STEAM])
    dated = _quick_add(sessions, release_date=date(2020, 1, 1), release_precision=YEAR)
    complete_entry(sessions, [steam], None, FakePipeline(), *dated)  # type: ignore[arg-type]
    assert {i.source for i in _work(sessions, dated[0]).external_ids} == {"steam"}

    undated = _quick_add(sessions, allow_same_title=True)  # a second Hades, confirmed
    result = complete_entry(sessions, [steam], None, FakePipeline(), *undated)  # type: ignore[arg-type]

    assert steam.searches == ["Hades", "Hades"]
    assert result["enrichment"]["counts"] == {"sent to review": 1}
    with sessions() as db:
        [item] = list_review_items(db)
        assert item.source_key == str(undated[0])


# --- API ---------------------------------------------------------------------------------


def fake_completion(*_: Any, **__: Any) -> dict[str, Any]:
    return {"enrichment": {"updated": 1}, "cover": {"status": "fetched"}}


@pytest.fixture
def api(app_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(quick_add, "run_complete_entry", fake_completion)
    return app_client


def test_api_quick_add_creates_the_entry_and_starts_the_job(api: TestClient) -> None:
    body = {
        "medium": "game",
        "title": "Hades",
        "polish_title": "",
        "release_date": "2020-09-17",
        "external_ids": {"steam": "1145360"},
        "done": {"status": "finished", "quality": 4.5, "enjoyment": 5, "note": "Loved it."},
    }
    response = api.post("/api/quick-add", json=body)

    assert response.status_code == 201, response.text
    out = response.json()
    entry = out["entry"]
    assert (entry["status"], entry["quality"], entry["enjoyment"]) == ("finished", 4.5, 5)
    assert entry["work"]["polish_title"] is None
    assert entry["sessions"][0]["period_name"] == str(date.today().year)
    api.app.state.jobs.wait_idle()
    job = api.get(f"/api/jobs/{out['job_id']}").json()
    assert (job["kind"], job["status"]) == ("quick-add", "succeeded")
    assert job["result"]["cover"] == {"status": "fetched"}


def test_api_quick_add_refuses_a_taken_id_and_bad_input(api: TestClient) -> None:
    game = {"medium": "game", "title": "Hades", "external_ids": {"steam": "1145360"}}
    first = api.post("/api/quick-add", json={**game, "priority": 3}).json()

    taken = api.post("/api/quick-add", json=game)
    assert taken.status_code == 409
    assert taken.json()["detail"]["entry_id"] == first["entry"]["id"]

    playing = {**game, "external_ids": {}, "done": {"status": "in_progress"}}
    assert api.post("/api/quick-add", json=playing).status_code == 422
    comic = {"medium": "comic", "title": "Dark"}  # not a MEDIUM
    assert api.post("/api/quick-add", json=comic).status_code == 422
    groups = api.get("/api/library", params={"medium": "game"}).json()["groups"]
    assert sum(len(group["items"]) for group in groups) == 1
