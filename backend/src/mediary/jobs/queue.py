"""The in-process job queue: one worker thread runs submitted handlers in order."""

import logging
import queue
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from mediary.jobs import store

logger = logging.getLogger(__name__)

# How long a shutdown waits for the running job to reach its next progress report.
STOP_TIMEOUT_SECONDS = 10.0
CANCELLED_MESSAGE = "cancelled by a server shutdown"
STUCK_MESSAGE = f"{CANCELLED_MESSAGE} (it was stuck in one step)"


class JobCancelledError(Exception):
    """Raised inside a handler at its next progress report once the server is shutting down."""


@dataclass(frozen=True)
class JobContext:
    """What a running handler gets: its job id, DB sessions and a progress reporter."""

    job_id: uuid.UUID
    sessions: sessionmaker[Session]
    stopping: threading.Event = field(default_factory=threading.Event)

    def report(self, progress: float, message: str | None = None) -> None:
        """Record progress; raises JobCancelledError when the server is stopping."""
        if self.stopping.is_set():
            raise JobCancelledError(CANCELLED_MESSAGE)
        with self.sessions.begin() as db:
            store.set_progress(db, self.job_id, progress, message)


# A handler returns the job's result (JSON-serialisable) or None. Raising fails the job.
type JobHandler = Callable[[JobContext], dict[str, Any] | None]


class JobQueue:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions
        # None tells the worker to stop.
        self._queue: queue.Queue[tuple[uuid.UUID, JobHandler] | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self._current: uuid.UUID | None = None  # the running job, if any

    def start(self) -> None:
        """Fail the jobs a previous process left behind, then start the worker."""
        with self._sessions.begin() as db:
            interrupted = store.fail_interrupted(db)
        if interrupted:
            logger.warning("%d job(s) were interrupted by a restart", interrupted)
        self._stopping.clear()
        self._thread = threading.Thread(target=self._work, name="mediary-jobs", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = STOP_TIMEOUT_SECONDS) -> None:
        """Cancel the running job at its next progress report (it is marked failed), then end
        the worker. Waits at most `timeout` seconds; a job stuck in one long step (a slow
        request) is marked failed at once and left to the daemon thread, which records its real
        outcome if it still finishes before the process ends (K.15). Queued jobs stay queued."""
        if self._thread is None:
            return
        self._stopping.set()
        self._queue.put(None)
        self._thread.join(timeout)
        stuck = self._current
        if self._thread.is_alive() and stuck is not None:
            logger.warning("job %s did not stop within %.0f s; marked failed", stuck, timeout)
            with self._sessions.begin() as db:
                store.set_failed(db, stuck, STUCK_MESSAGE)
        self._thread = None

    def submit(self, kind: str, handler: JobHandler) -> uuid.UUID:
        with self._sessions.begin() as db:
            job_id = store.create_job(db, kind).id
        self._queue.put((job_id, handler))
        return job_id

    def wait_idle(self) -> None:
        """Block until every submitted job has finished (tests, CLI)."""
        self._queue.join()

    def _work(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if item is None:
                    return
                self._run(*item)
            finally:
                self._queue.task_done()

    def _run(self, job_id: uuid.UUID, handler: JobHandler) -> None:
        self._current = job_id
        try:
            self._run_job(job_id, handler)
        finally:
            self._current = None

    def _run_job(self, job_id: uuid.UUID, handler: JobHandler) -> None:
        with self._sessions.begin() as db:
            store.set_running(db, job_id)
        try:
            result = handler(JobContext(job_id, self._sessions, self._stopping))
        except JobCancelledError as error:
            logger.warning("job %s %s", job_id, error)
            with self._sessions.begin() as db:
                store.set_failed(db, job_id, str(error))
            return
        except Exception as error:
            logger.exception("job %s failed", job_id)
            with self._sessions.begin() as db:
                store.set_failed(db, job_id, str(error) or type(error).__name__)
            return
        with self._sessions.begin() as db:
            store.set_succeeded(db, job_id, result)
