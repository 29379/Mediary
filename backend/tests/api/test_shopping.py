"""SHOPPING LIST API (stage 32): shops and budgets, the item-target rule (A3), offers, the
PLATFORM delete rule and want-line deletion, and a fixed query count."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from mediary.shopping.service import list_shopping


def ok(response: Any, code: int = 200) -> Any:
    assert response.status_code == code, response.text
    return response.json()


def add_platform(client: TestClient, name: str, **fields: Any) -> str:
    body = {"name": name, **fields}
    return str(ok(client.post("/api/platforms", json=body), 201)["id"])


def add_entry(client: TestClient, title: str) -> str:
    body = {"medium": "game", "title": title}
    return str(ok(client.post("/api/entries", json=body), 201)["id"])


def want_line(client: TestClient, entry_id: str, platform_id: str) -> str:
    entry = ok(
        client.post(f"/api/entries/{entry_id}/want-lines", json={"platform_id": platform_id}),
        201,
    )
    return str(entry["want_lines"][0]["id"])


def shop(listing: Any, name: str) -> Any:
    return next(s for s in listing["shops"] if s["name"] == name)


def item(listing: Any, label: str) -> Any:
    return next(i for i in listing["items"] if i["label"] == label)


def test_budget_remaining_follows_the_buy_marks(app_client: TestClient) -> None:
    ok(app_client.post("/api/shopping/shops", json={"name": "CEX", "budget": 80000}), 201)
    listing = ok(app_client.post("/api/shopping/items", json={"name": "PS2 memory card"}), 201)
    cex, card = shop(listing, "CEX"), item(listing, "PS2 memory card")
    offers = f"/api/shopping/items/{card['id']}/offers"
    ok(app_client.post(offers, json={"shop_id": cex["id"], "price": 30000, "buy": True}), 201)
    listing = ok(app_client.post(offers, json={"shop_id": cex["id"], "price": 20000}), 201)

    cex = shop(listing, "CEX")
    assert (cex["budget"], cex["spent"], cex["remaining"]) == (80000, 30000, 50000)
    cheaper = next(o for o in item(listing, "PS2 memory card")["offers"] if o["price"] == 20000)
    listing = ok(app_client.patch(f"/api/shopping/offers/{cheaper['id']}", json={"buy": True}))
    assert shop(listing, "CEX")["remaining"] == 30000
    listing = ok(app_client.patch(f"/api/shopping/shops/{cex['id']}", json={"budget": None}))
    assert shop(listing, "CEX")["remaining"] is None
    # Deleting the shop drops its offers; the item stays.
    listing = ok(app_client.delete(f"/api/shopping/shops/{cex['id']}"))
    assert listing["shops"] == [] and item(listing, "PS2 memory card")["offers"] == []


def test_shop_names_are_unique_and_amounts_whole(app_client: TestClient) -> None:
    ok(app_client.post("/api/shopping/shops", json={"name": "NET"}), 201)
    assert app_client.post("/api/shopping/shops", json={"name": "net"}).status_code == 409
    bad = app_client.post("/api/shopping/shops", json={"name": "X", "budget": -1})
    assert bad.status_code == 422
    assert (
        app_client.post("/api/shopping/shops", json={"name": "Y", "budget": 1.5}).status_code == 422
    )


def test_an_item_points_at_a_want_line_or_hardware_never_both(app_client: TestClient) -> None:
    ps2 = add_platform(app_client, "PS2", format="physical")
    console = add_platform(app_client, "PS2 FAT", kind="hardware", hardware_state="wanted")
    line = want_line(app_client, add_entry(app_client, "Okami"), ps2)

    both = {"want_line_id": line, "platform_id": console}
    assert app_client.post("/api/shopping/items", json=both).status_code == 422
    listing = ok(app_client.post("/api/shopping/items", json={"want_line_id": line}), 201)
    okami = item(listing, "Okami")
    assert (okami["platform_name"], okami["medium"]) == ("PS2", "game")
    listing = ok(app_client.post("/api/shopping/items", json={"platform_id": console}), 201)
    assert item(listing, "PS2 FAT")["platform_id"] == console
    # Adding a target to an item that has the other one breaks the rule too.
    patch = app_client.patch(f"/api/shopping/items/{okami['id']}", json={"platform_id": console})
    assert patch.status_code == 422
    # One item per want line / hardware; no non-hardware PLATFORM; a bare item needs a name.
    assert app_client.post("/api/shopping/items", json={"want_line_id": line}).status_code == 409
    assert app_client.post("/api/shopping/items", json={"platform_id": ps2}).status_code == 422
    assert app_client.post("/api/shopping/items", json={}).status_code == 422


def test_platform_and_want_line_deletion(app_client: TestClient) -> None:
    ps2 = add_platform(app_client, "PS2", format="physical")
    console = add_platform(app_client, "PS2 Slim", kind="hardware")
    entry = add_entry(app_client, "Okami")
    line = want_line(app_client, entry, ps2)
    ok(app_client.post("/api/shopping/items", json={"want_line_id": line}), 201)
    ok(app_client.post("/api/shopping/items", json={"platform_id": console}), 201)

    # Hardware on the list can't be deleted or stop being hardware.
    refused = app_client.delete(f"/api/platforms/{console}")
    assert refused.status_code == 409
    assert refused.json()["detail"]["shopping_items"] == 1
    kind = app_client.patch(
        f"/api/platforms/{console}", json={"kind": "format", "format": "physical"}
    )
    assert kind.status_code == 422
    # Deleting the want line keeps the item by name, unlinked.
    ok(app_client.delete(f"/api/want-lines/{line}"))
    okami = item(ok(app_client.get("/api/shopping")), "Okami")
    assert (okami["want_line_id"], okami["entry_id"]) == (None, None)


def test_listing_query_count_does_not_grow(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    ps2 = add_platform(app_client, "PS2", format="physical")
    cex = ok(app_client.post("/api/shopping/shops", json={"name": "CEX"}), 201)["shops"][0]["id"]

    def add(title: str) -> None:
        line = want_line(app_client, add_entry(app_client, title), ps2)
        listing = ok(app_client.post("/api/shopping/items", json={"want_line_id": line}), 201)
        offers = f"/api/shopping/items/{item(listing, title)['id']}/offers"
        ok(app_client.post(offers, json={"shop_id": cex, "price": 100}), 201)

    def count() -> int:
        statements: list[str] = []
        with sessions() as db:
            engine = db.get_bind()

            def record(*args: Any) -> None:
                statements.append(str(args[2]))

            event.listen(engine, "before_cursor_execute", record)
            try:
                list_shopping(db)
            finally:
                event.remove(engine, "before_cursor_execute", record)
        return len(statements)

    add("Okami")
    small = count()
    for title in ("Tekken 5", "FF X", "God of War"):
        add(title)
    assert count() == small
