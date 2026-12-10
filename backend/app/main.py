"""Orchestrator FastAPI application (API + background loops)."""

from fastapi import FastAPI


def create_app() -> FastAPI:
    app = FastAPI(title="agents-platform", version="0.1.0")

    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
