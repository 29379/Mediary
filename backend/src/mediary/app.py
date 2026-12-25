"""FastAPI app factory: API routers plus the built frontend when it exists."""

import mimetypes
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

from mediary import __version__
from mediary.api import (
    covers,
    dashboards,
    deleted_entries,
    entries,
    export,
    friends,
    hall_of_fame,
    health,
    import_review,
    imports,
    jobs,
    library,
    pick_party,
    platforms,
    quick_add,
    search,
    shopping,
    side_datasets,
    tierlists,
    views,
    wanted,
    works,
)
from mediary.config import Settings, load_settings
from mediary.db import create_db_engine, database_url, require_migrated, session_factory
from mediary.jobs import JobQueue
from mediary.pick_party.runtime import PickPartyRuntime
from mediary.security.guard import GuardPolicy, RequestGuard

# Windows may not know the PWA manifest type; browsers want it right.
mimetypes.add_type("application/manifest+json", ".webmanifest")


class SpaStaticFiles(StaticFiles):
    """The built frontend; unknown non-API paths without a file extension get `index.html`,
    so client-side routes (e.g. `/settings`) survive a page reload."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or path.startswith("api") or "." in path.rsplit("/", 1)[-1]:
                raise
            return await super().get_response("index.html", scope)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Open the database and start the job worker; undo both on shutdown."""
    settings: Settings = app.state.settings
    engine = create_db_engine(database_url(settings.data_dir))
    try:
        require_migrated(engine)
        app.state.engine = engine
        app.state.sessions = session_factory(engine)
        app.state.jobs = JobQueue(app.state.sessions)
        app.state.jobs.start()
        try:
            yield
        finally:
            app.state.pick_party.close()  # parties are forgotten; the guest listener stops
            app.state.jobs.stop()
    finally:
        engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="Mediary", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.refresh_claims = set()  # WORKS whose stale SOURCE data was queued for refresh
    app.state.pick_party = PickPartyRuntime.from_settings(settings)  # in memory only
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
    app.include_router(entries.want_line_router)
    app.include_router(platforms.router)
    app.include_router(wanted.router)
    app.include_router(shopping.router)
    app.include_router(entries.pin_router)
    app.include_router(deleted_entries.router)
    app.include_router(works.router)
    app.include_router(hall_of_fame.router)
    app.include_router(search.router)
    app.include_router(quick_add.router)
    app.include_router(dashboards.router)
    app.include_router(export.router)
    app.include_router(friends.router)
    app.include_router(side_datasets.router)
    app.include_router(tierlists.router)
    app.include_router(pick_party.router)
    # Mounted last so /api routes take precedence over the static frontend.
    if settings.frontend_dist.is_dir():
        app.mount("/", SpaStaticFiles(directory=settings.frontend_dist, html=True), name="frontend")
    # Outermost: host, tailnet identity and cross-site checks run before anything else.
    app.add_middleware(RequestGuard, policy=GuardPolicy.from_settings(settings))
    return app
