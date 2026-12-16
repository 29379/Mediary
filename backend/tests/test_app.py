from fastapi.testclient import TestClient

from mediary.app import create_app
from mediary.config import Settings


def test_frontend_not_served_without_build(client: TestClient) -> None:
    assert client.get("/").status_code == 404


def test_frontend_served_when_built(settings: Settings) -> None:
    settings.frontend_dist.mkdir()
    (settings.frontend_dist / "index.html").write_text("<p>mediary</p>", encoding="utf-8")
    client = TestClient(create_app(settings))

    assert client.get("/").text == "<p>mediary</p>"
    assert client.get("/api/health").status_code == 200
