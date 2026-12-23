"""The SHOPPING LIST importer (stage 32): the `shoping spree` layout, offers per row, the
"not sold there" price, linking to hardware / ENTRIES, re-runs, the CLI and the API job."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from mediary.cli import main
from mediary.config import Settings
from mediary.imports.spreadsheet.reader import SheetRow
from mediary.imports.spreadsheet.shopping import (
    load_shopping_spec,
    parse_sheet,
    run_shopping_import,
)
from mediary.library.enums import HardwareState, Medium, PlatformKind
from mediary.library.models import Platform, WantLine, Work
from mediary.library.rules import new_entry
from mediary.library.seed import seed_platforms
from mediary.shopping.models import PriceOffer, Shop, ShoppingItem
from mediary.shopping.service import list_shopping
from tests.conftest import REAL_SPREADSHEET
from tests.imports.spreadsheet.conftest import write_xlsx

SHEET = [
    ["MAX - CEX", "MAX - NET", "DELTA CEX", "DELTA NET", "Total - CEX", "Total - NET"],
    [800, 400, -115, 40, 915, 360],
    [],
    [None, "Co", "Za ile - CEX", "Za ile - NET", "Tak czy nie - CEX", "Tak czy nie - NET"],
    [None, "PS2 FAT", 500, 500, True, False],
    [None, "Pokemon Soulsilver", 1000, 200, False, True],
    [None, "Pokemon Soulsilver", 1000, 300, False, False],
    [None, "Okami", 170, 170, False, False],
    [None, "HDD SATA", None, None, False, False],
    [None, None, None, None, False, False],
]


def book(tmp_path: Path, rows: list[list[Any]] = SHEET) -> Path:
    return write_xlsx(tmp_path / "shop.xlsx", {"2026": [["Title"]], "shoping spree": rows})


def test_parse_reads_budgets_items_and_skips_the_not_sold_price() -> None:
    rows = [SheetRow(n, {chr(65 + i): v for i, v in enumerate(r) if v is not None})
            for n, r in enumerate(SHEET, start=1) if r]  # fmt: skip
    sheet = parse_sheet(rows, load_shopping_spec())
    assert sheet.budgets == {"CEX": 80000, "NET": 40000}
    assert [(i.name, i.occurrence) for i in sheet.items] == [
        ("PS2 FAT", 1), ("Pokemon Soulsilver", 1), ("Pokemon Soulsilver", 2), ("Okami", 1),
        ("HDD SATA", 1),
    ]  # fmt: skip
    soulsilver = sheet.items[1]
    assert [(o.shop, o.price, o.buy) for o in soulsilver.offers] == [("NET", 20000, True)]
    assert sheet.items[-1].offers == ()
    assert sheet.warnings == []


def _seed(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        seed_platforms(db)
        db.add(
            Platform(
                name="PS2 FAT", kind=PlatformKind.HARDWARE, hardware_state=HardwareState.WANTED
            )
        )
        db.add(new_entry(Work(medium=Medium.GAME, original_title="Ōkami")))


def test_import_links_items_and_reruns_once(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    _seed(sessions)
    path = book(tmp_path)

    dry = run_shopping_import(sessions, path, dry_run=True)
    assert (dry.read, dry.created) == (5, 6)
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(PriceOffer)) == 0

    first = run_shopping_import(sessions, path, dry_run=False)
    assert (first.read, first.created, first.updated, first.skipped) == (5, 6, 0, 0)
    assert first.counts["items created"] == 4
    assert first.counts["items linked to hardware"] == 1
    assert first.counts["items linked to want lines"] == 1
    assert first.counts["want lines created"] == 1
    second = run_shopping_import(sessions, path, dry_run=False)
    assert (second.created, second.updated, second.skipped) == (0, 0, 6)
    assert "items created" not in second.counts

    with sessions() as db:
        listing = list_shopping(db)
        states = {view.shop.name: view.state for view in listing.shops}
        assert (states["CEX"].budget, states["CEX"].spent, states["CEX"].remaining) == (
            80000, 50000, 30000,
        )  # fmt: skip
        assert states["NET"].remaining == 40000 - 20000
        items = {view.label: view for view in listing.items}
        assert len(items["Pokemon Soulsilver"].offers) == 2
        assert items["Ōkami"].platform_name == "Any platform"  # a new "Either" want line
        assert items["PS2 FAT"].item.platform is not None
        assert items["HDD SATA"].item.want_line is None and items["HDD SATA"].offers == []
        assert db.scalar(select(func.count()).select_from(WantLine)) == 1


def test_rerun_updates_changed_prices_and_keeps_the_users_link(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    _seed(sessions)
    run_shopping_import(sessions, book(tmp_path), dry_run=False)
    with sessions.begin() as db:
        okami = db.scalars(select(ShoppingItem).where(ShoppingItem.name == "Okami")).one()
        okami.want_line = None  # the user unlinked it
        db.scalars(select(Shop).where(Shop.name == "NET")).one().budget = 1
    changed = [list(row) for row in SHEET]
    changed[1][1] = 450
    changed[4][3] = 480
    report = run_shopping_import(sessions, book(tmp_path, changed), dry_run=False)
    assert (report.created, report.updated) == (0, 1)
    assert report.counts["shop budgets updated"] == 1
    with sessions() as db:
        okami = db.scalars(select(ShoppingItem).where(ShoppingItem.name == "Okami")).one()
        assert okami.want_line is None


def test_api_job_and_cli(
    app_client: TestClient,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = book(tmp_path)
    started = app_client.post("/api/imports/shopping", json={"path": str(path), "dry_run": True})
    assert started.status_code == 202
    app_client.app.state.jobs.wait_idle()
    job = app_client.get(f"/api/jobs/{started.json()['job_id']}").json()
    assert (job["status"], job["kind"], job["result"]["created"]) == (
        "succeeded",
        "import:shopping",
        6,
    )
    outside = app_client.post("/api/imports/shopping", json={"path": "C:/elsewhere/x.xlsx"})
    assert outside.status_code == 422

    monkeypatch.setenv("MEDIARY_DATA_DIR", str(settings.data_dir))
    main(["import", "shopping", str(path), "--dry-run"])
    assert capsys.readouterr().out.startswith("dry run: shopping: read 5, created 6")


@pytest.mark.realdata
def test_real_sheet_imports_offers_once(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        seed_platforms(db)
    first = run_shopping_import(sessions, REAL_SPREADSHEET, dry_run=False)
    assert first.read == 28
    assert first.warnings == []
    assert first.created > 0
    second = run_shopping_import(sessions, REAL_SPREADSHEET, dry_run=False)
    assert (second.created, second.updated, second.skipped) == (0, 0, first.created)
    with sessions() as db:
        states = {view.shop.name: view.state for view in list_shopping(db).shops}
        # The sheet's own totals: CEX 800 - 915 bought, NET 400 - 360 bought.
        assert (states["CEX"].remaining, states["NET"].remaining) == (-11500, 4000)
        soulsilver = db.scalars(
            select(ShoppingItem).where(ShoppingItem.name == "Pokemon Soulsilver")
        ).one()
        assert sorted(o.price for o in soulsilver.offers) == [20000, 30000, 34000]
