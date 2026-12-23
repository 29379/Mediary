"""The enrichment run with fake SOURCES (no network)."""

import uuid
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mediary.cli import main
from mediary.config import Settings
from mediary.imports import enrichment
from mediary.imports.enrichment import NO_CANDIDATE, run_enrichment
from mediary.imports.review import (
    ImportReviewItem,
    ReviewAction,
    ReviewState,
    list_review_items,
    resolve,
)
from mediary.library.enums import DatePrecision, Medium
from mediary.library.models import Work, WorkExternalId
from mediary.library.rules import new_entry
from mediary.metadata.types import CoverCandidate, SourceError, WorkCandidate


class FakeSource:
    """Answers searches from a title → hits table; records every call."""

    def __init__(
        self,
        name: str,
        hits: dict[str, list[WorkCandidate]] | None = None,
        *,
        error: str = "",
        off: str = "",
    ) -> None:
        self.name = name
        self.hits = hits or {}
        self.error = error
        self.off = off
        self.searches: list[str] = []
        self.lookups: list[str] = []

    @property
    def disabled_reason(self) -> str | None:
        return self.off or None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        self.searches.append(query)
        if self.error:
            raise SourceError(self.name, self.error)
        return self.hits.get(query, [])[:limit]

    def details(self, source_id: str) -> WorkCandidate | None:
        self.lookups.append(source_id)
        every = (c for hits in self.hits.values() for c in hits)
        return next((c for c in every if c.source_id == source_id), None)


def candidate(
    source: str,
    source_id: str,
    title: str,
    released: date | None = None,
    precision: DatePrecision = DatePrecision.DAY,
    *,
    ids: dict[str, str] | None = None,
    polish: str | None = None,
    hours: float | None = None,
    details: dict[str, Any] | None = None,
) -> WorkCandidate:
    return WorkCandidate(
        source=source,
        source_id=source_id,
        title=title,
        polish_title=polish,
        release_date=released,
        release_precision=precision if released else DatePrecision.UNKNOWN,
        external_ids={source: source_id, **(ids or {})},
        length_hours=hours,
        covers=(CoverCandidate(f"https://img/{source}/{source_id}.jpg", source, "header"),),
        details=details or {},
    )


STEAM_OW = candidate(
    "steam",
    "753640",
    "Outer Wilds",
    date(2020, 6, 18),
    details={"kind": "game", "developers": ["Mobius Digital"], "genres": ["Adventure"]},
)
WIKIDATA_OW = candidate(
    "wikidata",
    "Q55614955",
    "Outer Wilds",
    date(2019, 5, 28),
    ids={"steam": "753640", "hltb": "57527", "igdb": "outer-wilds"},
    polish="Outer Wilds (pl)",
    details={"developers": ["Someone Else"], "publishers": ["Annapurna"]},
)
HLTB_OW = candidate("hltb", "57527", "Outer Wilds", date(2019, 1, 1), hours=17.1)


def add_work(
    sessions: sessionmaker[Session],
    title: str,
    year: int | None = None,
    *,
    ids: dict[str, str] | None = None,
    length: float | None = None,
) -> uuid.UUID:
    with sessions.begin() as db:
        work = Work(
            medium=Medium.GAME,
            original_title=title,
            release_date=date(year, 1, 1) if year else None,
            release_precision=DatePrecision.YEAR if year else DatePrecision.UNKNOWN,
            length=length,
        )
        work.external_ids = [WorkExternalId(source=s, value=v) for s, v in (ids or {}).items()]
        db.add(new_entry(work))
        db.flush()
        return work.id


def load(sessions: sessionmaker[Session], work_id: uuid.UUID) -> tuple[Work, dict[str, str]]:
    with sessions() as db:
        work = db.get_one(Work, work_id)
        ids = {external.source: external.value for external in work.external_ids}
        db.expunge(work)
        return work, ids


def test_matches_stores_ids_and_fills_gaps(sessions: sessionmaker[Session]) -> None:
    work_id = add_work(sessions, "Outer Wilds", 2019)
    steam = FakeSource("steam", {"Outer Wilds": [STEAM_OW]})
    wikidata = FakeSource("wikidata", {"Outer Wilds": [WIKIDATA_OW]})
    hltb = FakeSource("hltb", {"Outer Wilds": [HLTB_OW]})
    seen: list[float] = []

    report = run_enrichment(
        sessions, [steam, wikidata], hltb, progress=lambda share, _: seen.append(share)
    )

    work, ids = load(sessions, work_id)
    assert ids == {
        "steam": "753640",
        "wikidata": "Q55614955",
        "hltb": "57527",
        "igdb": "outer-wilds",
    }
    # The earliest year wins (Wikidata's day date in the sheet's 2019, not Steam's 2020).
    assert (work.release_date, work.release_precision) == (date(2019, 5, 28), DatePrecision.DAY)
    assert work.polish_title == "Outer Wilds (pl)"
    assert work.length == 17.1
    # Details: the first source in order wins per key; only the configured keys are copied.
    assert work.details == {
        "developers": ["Mobius Digital"],
        "publishers": ["Annapurna"],
        "genres": ["Adventure"],
    }
    # The length came by the HLTB id Wikidata gave, not by a search.
    assert (hltb.lookups, hltb.searches) == (["57527"], [])
    assert (report.read, report.updated) == (1, 1)
    assert report.counts["matched by title + year"] == 1
    assert report.counts["lengths filled"] == 1
    assert seen == [0.0, 1.0]


def test_an_id_from_one_source_accepts_a_renamed_hit(sessions: sessionmaker[Session]) -> None:
    work_id = add_work(sessions, "Outer Wilds", 2019)
    renamed = candidate("steam", "753640", "OUTER WILDS: Archaeologist Edition", date(2020, 6, 18))
    steam = FakeSource("steam", {"Outer Wilds": [renamed]})
    wikidata = FakeSource("wikidata", {"Outer Wilds": [WIKIDATA_OW]})

    report = run_enrichment(sessions, [steam, wikidata])

    _, ids = load(sessions, work_id)
    assert ids["steam"] == "753640"
    assert report.counts["matched by title + year"] == 1
    assert report.counts["linked by id"] == 1
    assert list_review(sessions) == []


def test_unsure_match_goes_to_review_and_the_pick_is_applied_next_run(
    sessions: sessionmaker[Session],
) -> None:
    work_id = add_work(sessions, "Pokemon Heartgold & Soulsilver (II)", 2010)
    hits = [
        candidate("wikidata", "Q1", "Pokémon HeartGold", date(2009, 9, 12)),
        candidate("wikidata", "Q2", "Pokémon SoulSilver", date(2009, 9, 12)),
    ]
    steam = FakeSource("steam")
    wikidata = FakeSource("wikidata", {"Pokemon Heartgold & Soulsilver (II)": hits})

    first = run_enrichment(sessions, [steam, wikidata])

    assert first.counts["sent to review"] == 1
    [item] = list_review(sessions)
    assert (item.importer, item.source_key, item.title) == (
        "enrichment",
        str(work_id),
        "Pokemon Heartgold & Soulsilver (II)",
    )
    picked = [c["source_id"] for c in item.candidates]
    assert sorted(picked) == ["Q1", "Q2"]
    assert item.candidates[picked.index("Q1")]["cover_url"] == "https://img/wikidata/Q1.jpg"
    assert item.payload == {"work_id": str(work_id), "title": item.title, "year": 2010}

    with sessions.begin() as db:
        resolve(db.get_one(ImportReviewItem, item.id), ReviewAction.PICK, picked.index("Q2"))
    second = run_enrichment(sessions, [steam, wikidata])

    _, ids = load(sessions, work_id)
    assert ids == {"wikidata": "Q2"}
    assert second.counts["matched from review"] == 1
    assert wikidata.lookups == ["Q2"]
    # Matched now, so a third run has nothing to do.
    assert run_enrichment(sessions, [steam, wikidata]).read == 0


def test_kept_unmatched_is_left_alone(sessions: sessionmaker[Session]) -> None:
    add_work(sessions, "Bread & Fred", 2023)
    source = FakeSource("steam", {"Bread & Fred": [candidate("steam", "9", "Bread and Butter")]})
    run_enrichment(sessions, [source])
    with sessions.begin() as db:
        [item] = list_review_items(db)
        resolve(item, ReviewAction.KEEP_UNMATCHED, None)

    report = run_enrichment(sessions, [source])

    assert report.counts == {"kept unmatched": 1}
    assert source.searches == ["Bread & Fred"]


def test_nothing_found_goes_to_review_for_a_manual_search(
    sessions: sessionmaker[Session],
) -> None:
    """S6.2 (round 2): a typo'd title must be fixable from Import review."""
    work_id = add_work(sessions, "Super Mario Oddyssey", 2017)
    wikidata = FakeSource("wikidata")

    report = run_enrichment(sessions, [FakeSource("steam"), wikidata])

    assert [(row.title, row.reason) for row in report.unmatched] == [
        ("Super Mario Oddyssey", NO_CANDIDATE)
    ]
    assert report.counts["sent to review"] == 1
    [item] = list_review(sessions)
    assert (item.source_key, item.candidates) == (str(work_id), [])

    # A pick from the manual search is applied on the next run.
    wikidata.hits["Super Mario Odyssey"] = [
        candidate("wikidata", "Q7", "Super Mario Odyssey", date(2017, 10, 27))
    ]
    with sessions.begin() as db:
        resolve(
            db.get_one(ImportReviewItem, item.id),
            ReviewAction.PICK,
            candidate={"source": "wikidata", "source_id": "Q7", "title": "Super Mario Odyssey"},
        )
    second = run_enrichment(sessions, [FakeSource("steam"), wikidata])

    assert second.counts["matched from review"] == 1
    assert load(sessions, work_id)[1] == {"wikidata": "Q7"}


def test_a_failing_source_without_a_match_is_retried_later(
    sessions: sessionmaker[Session],
) -> None:
    work_id = add_work(sessions, "Celeste", 2018)
    near = {"Celeste": [candidate("wikidata", "Q9", "Celeste Classic", date(2015, 1, 1))]}

    report = run_enrichment(
        sessions, [FakeSource("steam", error="HTTP 503"), FakeSource("wikidata", near)]
    )

    assert report.skipped == 1
    assert any("steam: HTTP 503" in warning for warning in report.warnings)
    assert list_review(sessions) == []
    assert load(sessions, work_id)[1] == {}


def test_a_failing_source_does_not_block_a_match(sessions: sessionmaker[Session]) -> None:
    work_id = add_work(sessions, "Outer Wilds", 2019)
    report = run_enrichment(
        sessions,
        [
            FakeSource("steam", error="HTTP 503"),
            FakeSource("wikidata", {"Outer Wilds": [WIKIDATA_OW]}),
        ],
    )
    assert report.updated == 1
    assert load(sessions, work_id)[1]["wikidata"] == "Q55614955"


def test_an_id_owned_by_another_work_is_a_possible_duplicate(
    sessions: sessionmaker[Session],
) -> None:
    add_work(sessions, "Outer Wilds", 2019, ids={"steam": "753640"})
    copy_id = add_work(sessions, "Outer Wilds (copy)", 2019)
    steam = FakeSource("steam", {"Outer Wilds (copy)": [STEAM_OW]})

    report = run_enrichment(sessions, [steam])

    assert report.counts["possible duplicates"] == 1
    assert "shares steam:753640" in report.warnings[0]
    assert load(sessions, copy_id)[1] == {}


def test_disabled_sources_and_matched_works_are_skipped(sessions: sessionmaker[Session]) -> None:
    add_work(sessions, "Outer Wilds", 2019, ids={"steam": "753640"})
    add_work(sessions, "Tunic", 2022, ids={"hltb": "1"})  # HLTB alone doesn't count as matched
    rawg = FakeSource("rawg", off="no RAWG key")
    steam = FakeSource("steam")

    report = run_enrichment(sessions, [steam, rawg])

    assert report.read == 1
    assert steam.searches == ["Tunic"]
    assert rawg.searches == []
    assert "rawg skipped: no RAWG key" in report.warnings


def test_hltb_length_by_search_only_on_an_exact_match(sessions: sessionmaker[Session]) -> None:
    exact = add_work(sessions, "Celeste", 2018)
    known = add_work(sessions, "Tunic", 2022, length=12.0)
    hltb = FakeSource(
        "hltb",
        {
            "Celeste": [candidate("hltb", "1", "Celeste", date(2018, 1, 1), hours=8.5)],
            "Tunic": [candidate("hltb", "2", "Tunic", date(2022, 1, 1), hours=99.0)],
        },
    )

    run_enrichment(sessions, [FakeSource("steam")], hltb)

    assert load(sessions, exact)[0].length == 8.5
    assert load(sessions, known)[0].length == 12.0
    assert hltb.searches == ["Celeste"]


def list_review(sessions: sessionmaker[Session]) -> list[ImportReviewItem]:
    with sessions() as db:
        items = list(
            db.scalars(select(ImportReviewItem).where(ImportReviewItem.state == ReviewState.OPEN))
        )
        db.expunge_all()
        return items


# --- entry points ------------------------------------------------------------------------


def fake_game_enrichment(*_: Any, **kwargs: Any) -> Any:
    progress = kwargs.get("progress")
    if progress is not None:
        progress(0.5, "Celeste")
    report = enrichment.ImportReport(importer="enrichment", read=1, updated=1)
    report.add_unmatched("x", "P.T.", "no candidate from any source")
    return report


def test_cli_enrich_prints_the_report(
    settings: Settings,
    sessions: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("MEDIARY_DATA_DIR", str(settings.data_dir))
    monkeypatch.setattr(enrichment, "run_game_enrichment", fake_game_enrichment)

    main(["enrich", "game", "--limit", "3", "--verbose"])

    out = capsys.readouterr().out
    assert "[ 50%] Celeste" in out
    assert "enrichment: read 1, created 0, updated 1" in out
    assert "unmatched: P.T. (no candidate from any source)" in out


def test_api_runs_enrichment_as_a_job(
    app_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(enrichment, "run_game_enrichment", fake_game_enrichment)

    response = app_client.post("/api/imports/enrichment", json={"limit": 5})
    assert response.status_code == 202
    app_client.app.state.jobs.wait_idle()

    job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert (job["kind"], job["status"]) == ("import:enrichment", "succeeded")
    assert job["result"]["updated"] == 1
    assert job["message"] == "Celeste"


def test_real_game_sources_run_without_network(
    sessions: sessionmaker[Session], settings: Settings
) -> None:
    """With no unmatched works the real clients are built but never asked anything."""
    report = enrichment.run_game_enrichment(sessions, settings)
    assert report.read == 0
    assert "rawg skipped" in report.warnings[0]
