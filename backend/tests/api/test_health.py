from fastapi.testclient import TestClient

from mediary import __version__


def test_health_returns_version(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}
