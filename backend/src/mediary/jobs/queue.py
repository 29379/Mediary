"""The in-process job queue: one worker thread runs submitted handlers in order."""

import logging
import queue
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from mediary.jobs import store

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class JobContext:
    """What a running handler gets: its job id, DB sessions and a progress reporter."""

    job_id: uuid.UUID
    sessions: sessionmaker[Session]

    def report(self, progress: float, message: str | None = None) -> None:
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

    def start(self) -> None:
        """Fail the jobs a previous process left behind, then start the worker."""
        with self._sessions.begin() as db:
            interrupted = store.fail_interrupted(db)
        if interrupted:
            logger.warning("%d job(s) were interrupted by a restart", interrupted)
        self._thread = threading.Thread(target=self._work, name="mediary-jobs", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Let the current job finish, then end the worker. Queued jobs stay queued."""
        if self._thread is None:
            return
        self._queue.put(None)
        self._thread.join()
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
        with self._sessions.begin() as db:
            store.set_running(db, job_id)
        try:
            result = handler(JobContext(job_id, self._sessions))
        except Exception as error:
            logger.exception("job %s failed", job_id)
            with self._sessions.begin() as db:
                store.set_failed(db, job_id, str(error) or type(error).__name__)
            return
        with self._sessions.begin() as db:
            store.set_succeeded(db, job_id, result)
