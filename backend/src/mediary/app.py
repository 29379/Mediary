"""FastAPI app factory: API routers plus the built frontend when it exists."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from mediary import __version__
from mediary.api import (
    covers,
    entries,
    hall_of_fame,
    health,
    import_review,
    imports,
    jobs,
    library,
    views,
)
from mediary.config import Settings, load_settings
from mediary.db import create_db_engine, database_url, require_migrated, session_factory
from mediary.jobs import JobQueue


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Open the database and start the job worker; undo both on shutdown."""
    settings: Settings = app.state.settings
    engine = create_db_engine(database_url(settings.data_dir))
    try:
        require_migrated(engine)
        app.state.sessions = session_factory(engine)
        app.state.jobs = JobQueue(app.state.sessions)
        app.state.jobs.start()
        try:
            yield
        finally:
            app.state.jobs.stop()
    finally:
        engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="Mediary", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.include_router(health.router)
    app.include_router(jobs.router)
    app.include_router(import_review.router)
    app.include_router(imports.router)
    app.include_router(covers.entry_router)
    app.include_router(covers.router)
    app.include_router(views.policy_router)
    app.include_router(views.router)
    app.include_router(library.router)
    app.include_router(entries.router)
    app.include_router(entries.session_router)
    app.include_router(entries.copy_router)
    app.include_router(entries.pin_router)
    app.include_router(hall_of_fame.router)
    # Mounted last so /api routes take precedence over the static frontend.
    if settings.frontend_dist.is_dir():
        app.mount("/", StaticFiles(directory=settings.frontend_dist, html=True), name="frontend")
    return app
