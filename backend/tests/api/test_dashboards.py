"""GET /api/dashboards/widgets/{kind} and /api/dashboards/year-in-review/{period}."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from tests.dashboards.library_seed import COVER_KEY, Seeded, seed_library


@pytest.fixture
def seeded(sessions: sessionmaker[Session]) -> Seeded:
    with sessions.begin() as db:
        return seed_library(db)


def _widget(client: TestClient, kind: str, **params: Any) -> dict[str, Any]:
    response = client.get(f"/api/dashboards/widgets/{kind}", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    assert body["kind"] == kind
    return body


def test_counts_both_modes(app_client: TestClient, seeded: Seeded) -> None:
    played = _widget(app_client, "counts")
    assert (played["medium"], played["period_mode"], played["period"]) == ("game", "played", None)
    assert [(r["label"], r["total"]) for r in played["rows"]] == [
        ("Childhood", 1),
        ("2025", 4),
        ("2026", 2),
    ]
    assert played["backlog"] == 1  # Backlog apart: it has no PERIOD (stage 30)
    assert played["rows"][1]["counts"] == {
        "backlog": 0,
        "in_progress": 0,
        "paused": 0,
        "finished": 3,
        "dropped": 1,
    }
    release = _widget(app_client, "counts", period_mode="release", period="2019")
    assert release["period"] == "2019"
    assert [r["key"] for r in release["rows"]] == ["2019"]
    assert release["backlog"] is None


def test_period_by_id_or_name(app_client: TestClient, seeded: Seeded) -> None:
    by_id = _widget(app_client, "counts", period=str(seeded.periods["2026"]))
    by_name = _widget(app_client, "counts", period="2026")
    assert by_id == by_name
    assert by_name["period"] == "2026"


def test_distributions_and_scatter(app_client: TestClient, seeded: Seeded) -> None:
    dist = _widget(app_client, "distributions")
    assert [b["stars"] for b in dist["buckets"]] == [x / 2 for x in range(1, 11)]
    assert (dist["rated"], dist["unsplit"]) == (7, 1)
    plot = _widget(app_client, "scatter", period="2025")
    assert sorted(p["title"] for p in plot["points"]) == ["Alpha", "Foxtrot", "Golf"]
    assert plot["excluded_unsplit"] == 1
    alpha = next(p for p in plot["points"] if p["title"] == "Alpha")
    assert alpha["entry_id"] == str(seeded.entries["Alpha"])
    assert (alpha["quality"], alpha["enjoyment"], alpha["tier"]) == (5.0, 5.0, "all_time")
    assert alpha["cover"]["thumb"] == f"/api/covers/files/thumb/{COVER_KEY}.webp"


def test_hall_of_fame_and_top_by_year(app_client: TestClient, seeded: Seeded) -> None:
    hof = _widget(app_client, "hall-of-fame", period="Childhood")
    assert [i["title"] for i in hof["all_time"]] == ["Alpha"]
    assert [(i["title"], i["tier"], i["period_name"]) for i in hof["favourites"]] == [
        ("Bravo", "period", "Childhood")
    ]
    top = _widget(app_client, "top-by-year", n=2)
    assert top["n"] == 2
    assert [(y["year"], [i["title"] for i in y["items"]]) for y in top["years"]] == [
        (2019, ["Alpha", "Bravo"])
    ]
    assert _widget(app_client, "top-by-year")["n"] == 5  # the configured default
    assert _widget(app_client, "top-by-year")["quality_share"] == 0.5  # dashboards.toml
    assert _widget(app_client, "top-by-year", quality_share=0.2)["quality_share"] == 0.2
    assert _widget(app_client, "top-by-year", n=1000)["n"] == 50  # capped


def test_bad_requests(app_client: TestClient, seeded: Seeded) -> None:
    url = "/api/dashboards/widgets"
    assert app_client.get(f"{url}/pie").status_code == 422
    assert app_client.get(f"{url}/counts", params={"period": "1990s"}).status_code == 404
    bad_year = app_client.get(f"{url}/counts", params={"period_mode": "release", "period": "x"})
    assert bad_year.status_code == 422
    assert app_client.get(f"{url}/top-by-year", params={"n": 0}).status_code == 422
    for share in ("1.5", "-0.1"):
        bad = app_client.get(f"{url}/top-by-year", params={"quality_share": share})
        assert bad.status_code == 422
    assert app_client.get("/api/dashboards/year-in-review/1990s").status_code == 404


def test_year_in_review(app_client: TestClient, seeded: Seeded) -> None:
    response = app_client.get("/api/dashboards/year-in-review/2025")
    assert response.status_code == 200, response.text
    review = response.json()
    assert review["period"]["id"] == str(seeded.periods["2025"])
    assert review["period"]["start_date"] == "2025-01-01"
    assert review["counts"]["finished"] == 3
    assert [i["title"] for i in review["finished"]] == ["Charlie", "Alpha", "Foxtrot"]
    assert review["hours"] == {"total": 55.0, "sessions": 3, "unknown": 1}
    assert [i["title"] for i in review["favourites"]] == ["Alpha"]
    assert [i["title"] for i in review["best"]] == ["Alpha", "Charlie", "Foxtrot"]
    assert [i["title"] for i in review["worst"]] == ["Golf"]
    assert [(i["title"], i["quality"], i["enjoyment"]) for i in review["gaps"]] == [
        ("Foxtrot", 2.0, 4.5)
    ]
    by_id = app_client.get(f"/api/dashboards/year-in-review/{seeded.periods['2025']}").json()
    assert by_id == review


def test_hall_of_fame_groups_carry_used_and_cap(app_client: TestClient, seeded: Seeded) -> None:
    """Stage 45: each PERIOD group says ❤️ used / cap and the played entries that set the cap;
    the 🏆 entries shown in a group use no slot."""
    hof = _widget(app_client, "hall-of-fame")
    groups = {g["period_name"]: g for g in hof["favourites_by_period"]}
    childhood = groups["Childhood"]
    assert [i["title"] for i in childhood["items"]][-1] == "Bravo"
    assert (childhood["used"], childhood["n"], childhood["cap"]) == (1, 1, 1)
    assert childhood["over_cap"] is False
