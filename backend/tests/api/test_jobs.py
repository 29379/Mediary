import uuid
from typing import Any

from fastapi.testclient import TestClient

from mediary.jobs import JobContext, JobQueue


def test_job_status_and_active_list(app_client: TestClient) -> None:
    jobs: JobQueue = app_client.app.state.jobs  # type: ignore[attr-defined]

    def handler(context: JobContext) -> dict[str, Any]:
        context.report(0.3, "working")
        return {"read": 2}

    job_id = jobs.submit("import:test", handler)
    jobs.wait_idle()

    response = app_client.get(f"/api/jobs/{job_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["progress"] == 1.0
    assert body["result"] == {"read": 2}
    assert app_client.get("/api/jobs", params={"active": 1}).json() == []
    assert [job["id"] for job in app_client.get("/api/jobs").json()] == [str(job_id)]


def test_unknown_job_is_404(app_client: TestClient) -> None:
    assert app_client.get(f"/api/jobs/{uuid.uuid4()}").status_code == 404
