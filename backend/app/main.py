"""Orchestrator FastAPI application (API + background loops)."""

from fastapi import FastAPI

from app.config import Settings, get_settings
from app.logs import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    # Settings() raises if the configuration is unsafe (e.g. ENV=prod with AUTH_MODE=dev),
    # so the process refuses to start.
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(title="agents-platform", version="0.1.0")
    app.state.settings = settings

    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
