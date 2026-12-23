"""The guest listener's lifetime (design tree Q6f): a uvicorn server on its own thread, bound
to `127.0.0.1:[pick_party] guest_port`, started when a party is created and stopped when the
last party ends or expires. With no party nothing listens, so Tailscale Funnel's `:8443` has
no backend (it answers 502) and the internet reaches no Mediary code.
"""

import contextlib
import threading
from collections.abc import Callable

import uvicorn
from starlette.types import ASGIApp

from mediary.pick_party.store import PartyStore

LOOPBACK = "127.0.0.1"
START_TIMEOUT = 5.0
STOP_TIMEOUT = 5.0


class ListenerError(RuntimeError):
    """The guest listener could not start (e.g. the port is taken)."""


class GuestListener:
    def __init__(
        self,
        app_factory: Callable[[], ASGIApp],
        port: int,
        store: PartyStore,
        sweep_seconds: float,
    ) -> None:
        self.app_factory = app_factory
        self.port = port
        self.store = store
        self.sweep_seconds = sweep_seconds
        self._lock = threading.Lock()
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._sweeper: threading.Thread | None = None
        self._stop_sweeping = threading.Event()

    @property
    def running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def ensure_started(self) -> None:
        """Start the listener unless it runs; raises `ListenerError` when it can't bind."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            config = uvicorn.Config(
                self.app_factory(),
                host=LOOPBACK,
                port=self.port,
                lifespan="off",
                log_level="warning",
                access_log=False,
                server_header=False,
                proxy_headers=False,  # the guard reads X-Forwarded-For itself
            )
            server = uvicorn.Server(config)
            thread = threading.Thread(
                target=_serve, args=(server,), name="pick-party-guest", daemon=True
            )
            thread.start()
            started = threading.Event()
            for _ in range(int(START_TIMEOUT / 0.02)):
                if server.started or not thread.is_alive():
                    break
                started.wait(0.02)
            if not server.started:
                server.should_exit = True
                thread.join(STOP_TIMEOUT)
                raise ListenerError(
                    f"the PICK PARTY guest listener could not use port {self.port} "
                    "([pick_party] guest_port); is another program on it?"
                )
            self._server, self._thread = server, thread
            self._stop_sweeping.clear()
            self._sweeper = threading.Thread(
                target=self._sweep_loop, name="pick-party-sweep", daemon=True
            )
            self._sweeper.start()

    def stop(self) -> None:
        """Stop the listener (and the sweeper) if it runs."""
        with self._lock:
            server, thread, sweeper = self._server, self._thread, self._sweeper
            self._stop_sweeping.set()
            if server is not None:
                server.should_exit = True
            if thread is not None:
                thread.join(STOP_TIMEOUT)  # the port is closed before `running` turns false
            self._server = self._thread = self._sweeper = None
        if sweeper is not None and sweeper is not threading.current_thread():
            sweeper.join(STOP_TIMEOUT)

    def stop_if_idle(self) -> None:
        """Stop when no party is left (after an end, a finish or an expiry)."""
        if len(self.store) == 0:
            self.stop()

    def _sweep_loop(self) -> None:
        while not self._stop_sweeping.wait(self.sweep_seconds):
            self.store.sweep()
            if len(self.store) == 0:
                self.stop()
                return


def _serve(server: uvicorn.Server) -> None:
    """Run uvicorn; a failed bind ends in `SystemExit` inside uvicorn, which `ensure_started`
    already reports as `ListenerError`, so it is not raised again on this thread."""
    with contextlib.suppress(SystemExit):
        server.run()
