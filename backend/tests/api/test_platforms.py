"""PLATFORM routes (stage 31): CRUD with kinds, stores' DRM-free flag, hardware state, and the
delete rule (a PLATFORM in use is refused with 409)."""

from typing import Any

from fastapi.testclient import TestClient


def add_platform(client: TestClient, name: str, **fields: Any) -> dict[str, Any]:
    response = client.post("/api/platforms", json={"name": name, **fields})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def add_game(client: TestClient, title: str) -> dict[str, Any]:
    response = client.post("/api/entries", json={"medium": "game", "title": title})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def test_create_kinds_and_their_rules(app_client: TestClient) -> None:
    gog = add_platform(
        app_client, "GOG", kind="store", media=["game"], drm_free=True, format="physical"
    )
    assert gog["kind"] == "store"
    assert gog["drm_free"] is True
    assert gog["format"] == "digital"  # a store always implies digital
    assert gog["hardware_state"] is None

    pad = add_platform(app_client, "DualSense", kind="hardware", drm_free=True)
    assert pad["hardware_state"] == "owned"  # the default state of hardware
    assert pad["drm_free"] is False  # only stores are DRM-free

    ps5 = add_platform(
        app_client, " PS5 ", media=["game", "game"], hardware_state="wanted", format="physical"
    )
    assert ps5["name"] == "PS5"
    assert ps5["media"] == ["game"]
    assert ps5["hardware_state"] is None  # only hardware has a state
    assert ps5["copies"] == ps5["sessions"] == ps5["want_lines"] == 0

    either = add_platform(app_client, "Either", kind="any", format="physical")
    assert either["format"] is None  # "Either" implies no format
    # A platform or format must imply one (23/12/2026: no physical / digital switch).
    assert app_client.post("/api/platforms", json={"name": "Wii U"}).status_code == 422

    names = [p["name"] for p in app_client.get("/api/platforms").json()]
    assert names == ["DualSense", "Either", "GOG", "PS5"]


def test_names_are_unique_ignoring_case(app_client: TestClient) -> None:
    add_platform(app_client, "Steam", kind="store")
    taken = app_client.post("/api/platforms", json={"name": "steam", "format": "digital"})
    assert taken.status_code == 409
    other = add_platform(app_client, "GOG", format="digital")
    renamed = app_client.patch(f"/api/platforms/{other['id']}", json={"name": "STEAM"})
    assert renamed.status_code == 409
    blank = app_client.post("/api/platforms", json={"name": "  ", "format": "digital"})
    assert blank.status_code == 422


def test_update_switches_kind_and_applies_an_implied_format(app_client: TestClient) -> None:
    pc = add_platform(app_client, "Steam Deck", media=["game"], format="physical")
    game = add_game(app_client, "Hades")
    app_client.post(f"/api/entries/{game['id']}/copies", json={"platform_id": pc["id"]})
    app_client.post(f"/api/entries/{game['id']}/want-lines", json={"platform_id": pc["id"]})

    patched = app_client.patch(f"/api/platforms/{pc['id']}", json={"format": "digital"}).json()
    assert patched["format"] == "digital"
    entry = app_client.get(f"/api/entries/{game['id']}").json()
    assert [c["format"] for c in entry["copies"]] == ["digital"]
    assert [(w["platform_name"], w["format"]) for w in entry["want_lines"]] == [
        ("Steam Deck", "digital")
    ]
    # A platform always implies a format, and one with copies can't become "Either".
    cleared = app_client.patch(f"/api/platforms/{pc['id']}", json={"format": None})
    assert cleared.status_code == 422
    either = app_client.patch(f"/api/platforms/{pc['id']}", json={"kind": "any"})
    assert either.status_code == 422

    store = app_client.patch(
        f"/api/platforms/{pc['id']}", json={"kind": "store", "drm_free": True}
    ).json()
    assert (store["kind"], store["drm_free"]) == ("store", True)
    hardware = app_client.patch(f"/api/platforms/{pc['id']}", json={"kind": "hardware"}).json()
    assert (hardware["drm_free"], hardware["hardware_state"]) == (False, "owned")
    wanted = app_client.patch(
        f"/api/platforms/{pc['id']}", json={"hardware_state": "wanted"}
    ).json()
    assert wanted["hardware_state"] == "wanted"
    back = app_client.patch(
        f"/api/platforms/{pc['id']}", json={"kind": "platform", "format": "physical"}
    ).json()
    assert (back["format"], back["hardware_state"]) == ("physical", None)


def test_hardware_is_never_an_entry_platform(app_client: TestClient) -> None:
    pad = add_platform(app_client, "DualSense", kind="hardware")
    game = add_game(app_client, "Hades")
    for path in ("copies", "want-lines"):
        response = app_client.post(
            f"/api/entries/{game['id']}/{path}", json={"platform_id": pad["id"]}
        )
        assert response.status_code == 422, path
        assert "hardware" in response.json()["detail"]
    session_id = game["sessions"][0]["id"]
    response = app_client.patch(f"/api/sessions/{session_id}", json={"platform_id": pad["id"]})
    assert response.status_code == 422


def test_delete_rule_refuses_a_platform_in_use(app_client: TestClient) -> None:
    """The recorded rule (stage 31): a PLATFORM used by a COPY, SESSION or want line is not
    deleted (409 with the counts); an unused one is."""
    used = add_platform(app_client, "PS5", media=["game"], format="physical")
    unused = add_platform(app_client, "Wii U", media=["game"], format="physical")
    game = add_game(app_client, "Hades")
    app_client.post(f"/api/entries/{game['id']}/want-lines", json={"platform_id": used["id"]})
    app_client.patch(f"/api/sessions/{game['sessions'][0]['id']}", json={"platform_id": used["id"]})

    refused = app_client.delete(f"/api/platforms/{used['id']}")
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert (detail["copies"], detail["sessions"], detail["want_lines"]) == (0, 1, 1)
    listed = {p["name"]: p for p in app_client.get("/api/platforms").json()}
    assert (listed["PS5"]["sessions"], listed["PS5"]["want_lines"]) == (1, 1)

    assert app_client.delete(f"/api/platforms/{unused['id']}").status_code == 204
    assert app_client.delete(f"/api/platforms/{unused['id']}").status_code == 404
    assert [p["name"] for p in app_client.get("/api/platforms").json()] == ["PS5"]
