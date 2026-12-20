import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from mediary.jobs import Job, JobContext, JobQueue, JobStatus, store


@pytest.fixture
def queue(sessions: sessionmaker[Session]) -> Iterator[JobQueue]:
    jobs = JobQueue(sessions)
    jobs.start()
    yield jobs
    jobs.stop()


def _job(sessions: sessionmaker[Session], job_id: uuid.UUID) -> Job:
    with sessions() as db:
        job = store.get_job(db, job_id)
        assert job is not None
        return job


def test_job_runs_reports_progress_and_succeeds(
    queue: JobQueue, sessions: sessionmaker[Session]
) -> None:
    seen: dict[str, Any] = {}

    def handler(context: JobContext) -> dict[str, Any]:
        seen["status"] = _job(context.sessions, context.job_id).status
        context.report(0.5, "halfway")
        seen["progress"] = _job(context.sessions, context.job_id).progress
        return {"created": 3}

    job_id = queue.submit("test", handler)
    queue.wait_idle()

    job = _job(sessions, job_id)
    assert seen == {"status": JobStatus.RUNNING, "progress": 0.5}
    assert job.kind == "test"
    assert job.status is JobStatus.SUCCEEDED
    assert job.progress == 1.0
    assert job.message == "halfway"
    assert job.result == {"created": 3}


def test_a_raising_handler_fails_the_job(queue: JobQueue, sessions: sessionmaker[Session]) -> None:
    def handler(_: JobContext) -> None:
        raise ValueError("bad row 7")

    job_id = queue.submit("test", handler)
    queue.wait_idle()

    job = _job(sessions, job_id)
    assert job.status is JobStatus.FAILED
    assert job.message == "bad row 7"


def test_jobs_run_in_submission_order(queue: JobQueue) -> None:
    order: list[int] = []
    for number in range(3):
        queue.submit("test", lambda _, n=number: order.append(n))
    queue.wait_idle()

    assert order == [0, 1, 2]


def test_progress_is_clamped(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        job_id = store.create_job(db, "test").id
        store.set_progress(db, job_id, 1.7, None)

    assert _job(sessions, job_id).progress == 1.0


def test_restart_fails_interrupted_jobs(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        queued = store.create_job(db, "test").id
        running = store.create_job(db, "test").id
        store.set_running(db, running)
        done = store.create_job(db, "test").id
        store.set_succeeded(db, done, None)

    jobs = JobQueue(sessions)
    jobs.start()
    jobs.stop()

    for job_id in (queued, running):
        job = _job(sessions, job_id)
        assert (job.status, job.message) == (JobStatus.FAILED, store.INTERRUPTED_MESSAGE)
    assert _job(sessions, done).status is JobStatus.SUCCEEDED


def test_list_jobs_active_only(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        active = store.create_job(db, "test").id
        finished = store.create_job(db, "test").id
        store.set_failed(db, finished, "x")

    with sessions() as db:
        assert [job.id for job in store.list_jobs(db, active_only=True)] == [active]
        assert {job.id for job in store.list_jobs(db, active_only=False)} == {active, finished}


def test_stop_cancels_the_running_job_at_its_next_report(sessions: sessionmaker[Session]) -> None:
    """S15 note: stopping the server during a long enrichment job used to wait for all of it."""
    import threading
    import time

    jobs = JobQueue(sessions)
    jobs.start()
    started = threading.Event()

    def endless(context: JobContext) -> None:
        started.set()
        while True:  # a long job: one progress report per item
            context.report(0.1, "working")
            time.sleep(0.01)

    job_id = jobs.submit("enrichment", endless)
    assert started.wait(5)
    began = time.monotonic()
    jobs.stop(timeout=5)
    assert time.monotonic() - began < 5

    job = _job(sessions, job_id)
    assert job.status is JobStatus.FAILED
    assert "shutdown" in (job.message or "")


def test_stop_marks_a_job_stuck_in_one_step_failed(sessions: sessionmaker[Session]) -> None:
    """K.15: a job blocked in one slow request is failed at shutdown, not left "running"."""
    import threading

    jobs = JobQueue(sessions)
    jobs.start()
    started, release = threading.Event(), threading.Event()

    def stuck(context: JobContext) -> None:
        started.set()
        release.wait(5)  # one slow request that never reports progress

    job_id = jobs.submit("enrichment", stuck)
    assert started.wait(5)
    worker = jobs._thread
    jobs.stop(timeout=0.1)

    job = _job(sessions, job_id)
    assert job.status is JobStatus.FAILED
    assert "stuck" in (job.message or "")
    release.set()  # let the thread end before the test database goes away
    assert worker is not None
    worker.join(5)
