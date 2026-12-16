"""FastAPI app factory: API routers plus the built frontend when it exists."""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from mediary import __version__
from mediary.api import health
from mediary.config import Settings, load_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="Mediary", version=__version__)
    app.state.settings = settings
    app.include_router(health.router)
    # Mounted last so /api routes take precedence over the static frontend.
    if settings.frontend_dist.is_dir():
        app.mount("/", StaticFiles(directory=settings.frontend_dist, html=True), name="frontend")
    return app
