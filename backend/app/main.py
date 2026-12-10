"""Orchestrator FastAPI application (API + background loops)."""

import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncEngine

from app.api.errors import install_error_handlers
from app.api.router import api_router
from app.auth.jwks import JwksCache
from app.config import Settings, get_settings
from app.db.migrate import is_up_to_date
from app.db.session import make_engine, make_sessionmaker
from app.logs import configure_logging
from app.provisioning.ports import FakeProvisioner, ProjectProvisioner

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    engine: AsyncEngine | None = None,
    *,
    provisioner: ProjectProvisioner | None = None,
) -> FastAPI:
    # Settings() raises if the configuration is unsafe (e.g. ENV=prod with AUTH_MODE=dev),
    # so the process refuses to start.
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    if engine is None and settings.database_url is not None:
        engine = make_engine(settings.database_url.get_secret_value())

    app = FastAPI(
        title="agents-platform",
        version="0.1.0",
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
    )
    install_error_handlers(app)
    app.include_router(api_router)
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = make_sessionmaker(engine) if engine is not None else None
    # The real provisioner comes with T18; the fake marks projects ready immediately.
    app.state.provisioner = provisioner or FakeProvisioner()
    app.state.jwks = (
        JwksCache(settings.oidc_issuer)
        if settings.auth_mode == "oidc" and settings.oidc_issuer
        else None
    )

    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", tags=["health"])
    async def readyz() -> JSONResponse:
        if engine is None:
            return JSONResponse({"status": "no_database"}, status_code=503)
        try:
            up_to_date = await is_up_to_date(engine)
        except Exception:
            logger.warning("readiness check failed", exc_info=True)
            return JSONResponse({"status": "database_unreachable"}, status_code=503)
        if not up_to_date:
            return JSONResponse({"status": "migrations_pending"}, status_code=503)
        return JSONResponse({"status": "ready"})

    return app


app = create_app()
